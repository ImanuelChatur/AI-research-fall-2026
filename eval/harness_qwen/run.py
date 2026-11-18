"""
run.py — entry point. Runs every ticket through the active model, `repeats` times.

    export GROQ_API_KEY="..."        # your Groq key
    export MODEL=qwen                # qwen (you) or gpt_oss (teammate)
    export SITE_SRC="/path/site"     # the website repo we export app/ from
    python run.py                    # runs eval/tickets/*.json

Each run writes its own folder under eval/runs/<model>/<run_id>/ (metadata.json,
transcript.jsonl, report.md, patch.diff) — per the Harness I/O Spec. There is no
combined results file; the scorer reads the run folders later.
"""

import glob
import json
import os
import sys

from engine import config, settings
from engine.runner import run_ticket


def load_tickets():
    files = sorted(glob.glob(os.path.join(config.TICKETS_DIR, "*.json")))
    tickets = []
    for f in files:
        with open(f, "r", encoding="utf-8") as fh:
            tickets.append(json.load(fh))
    return tickets


def main():
    if not config.API_KEY:
        sys.exit("ERROR: set GROQ_API_KEY.")
    if not os.path.isdir(config.SITE_SRC):
        sys.exit(f"ERROR: SITE_SRC not found: {config.SITE_SRC} "
                 f"(point it at the website repo we export app/ from).")

    tickets = load_tickets()
    print(f"model={config.MODEL_LABEL}  tickets={len(tickets)}  "
          f"repeats={settings.REPEATS}  settings_hash={settings.SETTINGS_HASH[:12]}")

    for ticket in tickets:
        tid = ticket.get("ticket_id") or ticket.get("id")
        for rep in range(1, settings.REPEATS + 1):
            print(f"  [{config.MODEL_LABEL}] {tid}  r{rep}/{settings.REPEATS} ...", flush=True)
            meta = run_ticket(ticket, rep)
            print(f"      status={meta['status']}  turns={meta['turns']}  "
                  f"tokens(in/out)={meta['input_tokens']}/{meta['output_tokens']}")

    print(f"\nDone. Run folders under {os.path.join(config.RUNS_DIR, config.MODEL_LABEL)}/")


if __name__ == "__main__":
    main()
