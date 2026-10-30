#!/usr/bin/env python3
"""Export tickets from the app database to tickets/ticket-<id>.json on the
tickets-data branch, then push that branch.

Usage:  python scripts/export_tickets.py [--no-push]
"""
import argparse
import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DB_PATH = REPO / "app" / "instance" / "blog.sqlite"
BRANCH = "tickets-data"
FOLDER = "tickets"


def git(*args, cwd=REPO):
    result = subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True
    )
    if result.returncode != 0:
        sys.exit(f"git {' '.join(args)} failed:\n{result.stderr.strip()}")
    return result.stdout.strip()


def read_tickets():
    if not DB_PATH.exists():
        sys.exit(f"Database not found: {DB_PATH}")
    conn = sqlite3.connect(DB_PATH.as_uri() + "?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT t.id, u.username AS reporter, t.title, t.body,"
        " t.repro_steps, t.suggested_fix, t.status, t.created_at"
        " FROM tickets t JOIN users u ON t.reporter_id = u.id"
        " ORDER BY t.id"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-push", action="store_true",
                        help="commit locally but do not push")
    args = parser.parse_args()

    tickets = read_tickets()

    git("fetch", "origin")
    work = Path(tempfile.mkdtemp(prefix="tickets-export-"))
    git("worktree", "add", "-B", BRANCH, str(work), f"origin/{BRANCH}")
    try:
        out = work / FOLDER
        out.mkdir(exist_ok=True)
        for t in tickets:
            text = json.dumps(t, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
            path = out / f"ticket-{int(t['id'])}.json"
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)

        git("add", FOLDER, cwd=work)
        if not git("status", "--porcelain", cwd=work):
            print("No changes to export.")
            return

        git("commit", "-m", f"Export tickets ({len(tickets)} total)", cwd=work)
        if args.no_push:
            print("Committed locally, not pushed.")
        else:
            git("push", "origin", BRANCH, cwd=work)
            print(f"Exported {len(tickets)} tickets and pushed to {BRANCH}.")
    finally:
        subprocess.run(
            ["git", "worktree", "remove", "--force", str(work)],
            cwd=REPO, capture_output=True,
        )


if __name__ == "__main__":
    main()