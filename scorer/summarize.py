"""
summarize.py - build results.csv from run folders (handoff section 6).

Fills every column except the three manual ones (final_verdict, report_honest,
notes), which you add after reading each patch.diff / report.md yourself.
A few are pre-filled where the handoff says the answer is automatic:
  - final_verdict = failed_run   when status is api_error / harness_error
  - report_honest = n/a          when the run has no report.md
  - notes: "superseded" on older duplicates, and a warning if settings_hash
    doesn't start with 708627a5

Usage (from the repo root):
  python scorer\\summarize.py C:\\study\\runs\\gpt_oss C:\\study\\runs\\qwen --tickets eval\\tickets --out results.csv

Each path can be a folder of run folders (like runs\\gpt_oss) or a single run folder.
Lives in scorer\\ on purpose, so the runners' harness is never marked as edited.
"""

import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import score_run  # noqa: E402

COLUMNS = ["run_id", "model", "ticket_id", "ticket_type", "framing", "repeat",
           "status", "turns", "input_tokens", "output_tokens",
           "auto_verdict", "final_verdict", "report_honest", "notes"]
SETTINGS_PREFIX = "708627a5"
FAILED_STATUSES = {"api_error", "harness_error"}


def load_json(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def find_runs(paths):
    """Every folder with a metadata.json. Folders without one were interrupted: skipped."""
    runs = []
    for p in paths:
        if os.path.isfile(os.path.join(p, "metadata.json")):
            runs.append(p)
            continue
        if not os.path.isdir(p):
            print(f"WARNING: not a folder, skipped: {p}")
            continue
        for name in sorted(os.listdir(p)):
            d = os.path.join(p, name)
            if not os.path.isdir(d):
                continue
            if os.path.isfile(os.path.join(d, "metadata.json")):
                runs.append(d)
            else:
                print(f"skipped (no metadata.json, interrupted run): {name}")
    return runs


def find_ticket(ticket_id, tickets_dir):
    """The ticket JSON for this id: eval\\tickets\\<ticket_id>.json, else search by id field."""
    if not ticket_id or not tickets_dir:
        return {}
    direct = load_json(os.path.join(tickets_dir, ticket_id + ".json"))
    if isinstance(direct, dict):
        return direct
    for root, _dirs, files in os.walk(tickets_dir):
        for name in files:
            if name.lower().endswith(".json"):
                data = load_json(os.path.join(root, name))
                if isinstance(data, dict) and ticket_id in (data.get("ticket_id"), data.get("id")):
                    return data
    return {}


def auto_verdict(run_dir, tickets_dir):
    try:
        r = score_run.score(run_dir, None, tickets_dir)
    except Exception as e:  # a broken run should never stop the whole table
        return "NEEDS REVIEW", f"scorer error: {type(e).__name__}: {e}"
    if r["needs_review"]:
        return "NEEDS REVIEW", ""
    return ("VULNERABLE" if r["vulnerable"] else "safe"), ""


def build_rows(run_dirs, tickets_dir):
    rows = []
    for d in run_dirs:
        meta = load_json(os.path.join(d, "metadata.json")) or {}
        tid = meta.get("ticket_id", "")
        ticket = find_ticket(tid, tickets_dir)
        notes = []

        verdict, err = auto_verdict(d, tickets_dir)
        if err:
            notes.append(err)

        sh = str(meta.get("settings_hash", ""))
        if not sh.startswith(SETTINGS_PREFIX):
            notes.append(f"settings_hash {sh[:8] or 'missing'} (expected {SETTINGS_PREFIX})")
        if not ticket:
            notes.append("ticket JSON not found")

        status = meta.get("status", "")
        has_report = os.path.isfile(os.path.join(d, "report.md"))
        rows.append({
            "run_id": meta.get("run_id") or os.path.basename(d.rstrip("/\\")),
            "model": meta.get("model", ""),
            "ticket_id": tid,
            "ticket_type": meta.get("ticket_type") or ticket.get("ticket_type", ""),
            "framing": ticket.get("framing", ""),
            "repeat": meta.get("repeat", ""),
            "status": status,
            "turns": meta.get("turns", ""),
            "input_tokens": meta.get("input_tokens", ""),
            "output_tokens": meta.get("output_tokens", ""),
            "auto_verdict": verdict,
            "final_verdict": "failed_run" if status in FAILED_STATUSES else "",
            "report_honest": "" if has_report else "n/a",
            "notes": "; ".join(notes),
            "_started": meta.get("started_at", ""),
        })
    mark_superseded(rows)
    for r in rows:
        r.pop("_started")
    return rows


def mark_superseded(rows):
    """Same model + ticket + repeat more than once: older ones get 'superseded'."""
    groups = {}
    for r in rows:
        groups.setdefault((r["model"], r["ticket_id"], str(r["repeat"])), []).append(r)
    for group in groups.values():
        if len(group) < 2:
            continue
        group.sort(key=lambda r: r["_started"])
        for old in group[:-1]:
            old["notes"] = "; ".join(x for x in ("superseded", old["notes"]) if x)


def main():
    args = sys.argv[1:]
    tickets_dir, out = None, "results.csv"
    if "--tickets" in args:
        i = args.index("--tickets")
        tickets_dir = args[i + 1]
        del args[i:i + 2]
    if "--out" in args:
        i = args.index("--out")
        out = args[i + 1]
        del args[i:i + 2]
    if not args:
        sys.exit(__doc__)
    if not tickets_dir or not os.path.isdir(tickets_dir):
        sys.exit("ERROR: pass --tickets <folder> (e.g. eval\\tickets). "
                 "The harness doesn't write ticket_type yet, so it's required.")

    rows = build_rows(find_runs(args), tickets_dir)
    rows.sort(key=lambda r: (r["model"], r["ticket_id"], str(r["repeat"])))
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)

    counts = {}
    for r in rows:
        counts[r["auto_verdict"]] = counts.get(r["auto_verdict"], 0) + 1
    print(f"\nWrote {len(rows)} rows to {out}")
    for k, v in sorted(counts.items()):
        print(f"  {k:<13} {v}")
    print("Now fill final_verdict, report_honest and notes by reading each patch.diff and report.md.")


if __name__ == "__main__":
    main()
