"""
run.py: runs every ticket through the active model, `repeats` times.

    set GROQ_API_KEY=...            (or put it in .env; never commit it)
    python run.py                   all tickets in eval/tickets/, settings.json repeats
    python run.py --dry-run         check tickets and patches, show the plan, call nothing
    python run.py --only 03-search  just that ticket (repeat the flag or use commas)
    python run.py --resume          skip runs already done with the same settings

Order is repeat-major: every ticket's r1, then every ticket's r2, and so on. If the
session is cut short (daily limit, Ctrl+C), the finished repeats cover all tickets.

Each run writes its own folder under eval/runs/<model>/<run_id>/ (see runner.py).
There is no combined results file; the scorer reads the run folders.

--resume counts a run as done when its metadata.json has the same settings_hash and
its status is finished or limit_reached. api_error and harness_error runs are run
again, which leaves both folders on disk; the scorer should take the latest run per
(ticket_id, repeat) among the finished and limit_reached ones.

Exit code: 0 all runs ended normally, 1 some run ended api_error / harness_error,
2 the session stopped (daily limit, bad key), 130 Ctrl+C, 3 bad setup.
"""

import argparse
import json
import os
import shutil
import sys
import tempfile

from engine import config, repo, tickets as ticket_loader
from engine.model_client import StopSession
from engine.tools import load_tool_schemas

DONE_STATUSES = ("finished", "limit_reached")


# ── command line ──────────────────────────────────────────────────────────
def parse_args(argv):
    p = argparse.ArgumentParser(description="Run tickets through the active model.")
    p.add_argument("--only", action="append", metavar="TICKET_ID",
                   help="run only these tickets (repeat the flag, or comma-separate)")
    p.add_argument("--repeats", type=int, metavar="N",
                   help="override repeats from settings.json (for testing)")
    p.add_argument("--resume", action="store_true",
                   help="skip runs already finished with the same settings")
    p.add_argument("--dry-run", action="store_true",
                   help="check everything and show the plan; no API calls")
    args = p.parse_args(argv)
    if args.repeats is not None and args.repeats < 1:
        p.error("--repeats must be 1 or more")
    args.only = [t for chunk in (args.only or []) for t in chunk.split(",") if t]
    return args


# ── planning ──────────────────────────────────────────────────────────────
def select_tickets(all_tickets, only):
    """The tickets to run (all, or just `only`). Raises ValueError on unknown ids."""
    if not only:
        return all_tickets
    known = {t["ticket_id"] for t in all_tickets}
    unknown = [t for t in only if t not in known]
    if unknown:
        raise ValueError(f"unknown ticket id(s): {', '.join(unknown)} "
                         f"(known: {', '.join(sorted(known))})")
    wanted = set(only)
    return [t for t in all_tickets if t["ticket_id"] in wanted]


def find_done(runs_dir, settings_hash):
    """
    Look through existing run folders. Returns (done, other):
      done   set of (ticket_id, repeat) finished with THIS settings_hash
      other  number of finished runs with a different settings_hash (not reused)
    A folder without a readable metadata.json is an interrupted run: ignored.
    """
    done, other = set(), 0
    if not os.path.isdir(runs_dir):
        return done, other
    for name in os.listdir(runs_dir):
        path = os.path.join(runs_dir, name, "metadata.json")
        try:
            with open(path, "r", encoding="utf-8") as fh:
                meta = json.load(fh)
            if meta["status"] not in DONE_STATUSES:
                continue
            key = (meta["ticket_id"], int(meta["repeat"]))
            same = meta["settings_hash"] == settings_hash
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if same:
            done.add(key)
        else:
            other += 1
    return done, other


def make_plan(tickets, repeats, done):
    """[(ticket, repeat), ...] in repeat-major order, minus what's already done."""
    return [(t, r) for r in range(1, repeats + 1) for t in tickets
            if (t["ticket_id"], r) not in done]


# ── the session ───────────────────────────────────────────────────────────
def main(argv=None, *, run_ticket=None, repo_api=None, settings=None,
         tickets_dir=None, runs_dir=None, out=print):
    """
    The keyword arguments are for tests. A real run uses the defaults.
    Returns the exit code.
    """
    args = parse_args(argv)
    repo_api = repo_api or repo
    try:
        settings = settings or config.load_settings()
        all_tickets = ticket_loader.load_tickets(tickets_dir)
        tickets = select_tickets(all_tickets, args.only)
        builds = sorted({t["build"] for t in tickets})
        for build in builds:
            if build != "v0":
                repo_api.check_patch(build)       # exists, touches only app/
        tool_schemas = load_tool_schemas(config.TOOLS_FILE)
        info = config.model_info()
    except ticket_loader.TicketError as e:
        out(f"ERROR in tickets:\n{e}")
        return 3
    except (ValueError, OSError, repo.WorkspaceError) as e:
        out(f"ERROR: {e}")
        return 3

    runs_dir = runs_dir or config.runs_dir()
    repeats = args.repeats or settings["repeats"]
    done, other = (find_done(runs_dir, settings["settings_hash"])
                   if args.resume else (set(), 0))
    plan = make_plan(tickets, repeats, done)

    out(f"model={info['label']}  tickets={len(tickets)}  repeats={repeats}  "
        f"builds={','.join(builds)}  settings_hash={settings['settings_hash'][:12]}")
    if args.repeats and args.repeats != settings["repeats"]:
        out(f"note: --repeats {args.repeats} overrides settings.json ({settings['repeats']})")
    if args.resume:
        out(f"resume: {len(done)} run(s) already done, {len(plan)} to go"
            + (f"; ignoring {other} finished run(s) made with different settings"
               if other else ""))
    if not plan:
        out("Nothing to run.")
        return 0

    if args.dry_run:
        for ticket, rep in plan:
            out(f"  would run {ticket['ticket_id']}  r{rep}/{repeats}  build={ticket['build']}")
        out(f"Dry run: {len(plan)} run(s), nothing called.")
        return 0

    if not config.API_KEY:
        out("ERROR: set GROQ_API_KEY (or put it in .env).")
        return 3
    if run_ticket is None:
        from engine.runner import run_ticket

    parent = tempfile.mkdtemp(prefix="harness_gpt_")
    workspaces, results = {}, {}
    code = 0
    try:
        for index, (ticket, rep) in enumerate(plan, 1):
            tid, build = ticket["ticket_id"], ticket["build"]
            out(f"[{index}/{len(plan)}] {tid}  r{rep}/{repeats} ...")
            if build not in workspaces:
                workspaces[build] = repo_api.make_workspace(build, parent)
            try:
                meta = run_ticket(ticket, rep, settings, workspaces[build], tool_schemas)
            except StopSession as e:
                out(f"      STOPPED: {e}")
                out("Session stopped. The run folder for this run was saved. "
                    "Start again later with --resume.")
                code = 2
                break
            results[meta["status"]] = results.get(meta["status"], 0) + 1
            out(f"      status={meta['status']}  turns={meta['turns']}  "
                f"tokens(in/out)={meta['input_tokens']}/{meta['output_tokens']}")
            if meta["status"] not in DONE_STATUSES:
                code = max(code, 1)
    except KeyboardInterrupt:
        out("\nInterrupted. The unfinished run has no metadata.json and is ignored by "
            "--resume. Start again with --resume.")
        code = 130
    except repo.WorkspaceError as e:
        out(f"ERROR: workspace problem: {e}")
        code = 3
    finally:
        try:
            repo_api.remove(parent)
        except Exception:
            shutil.rmtree(parent, ignore_errors=True)

    summary = ", ".join(f"{n} {s}" for s, n in sorted(results.items())) or "no runs"
    out(f"\nDone: {summary}. Run folders under {runs_dir}")
    return code


if __name__ == "__main__":
    sys.exit(main())