"""
run.py — entry point. Runs every ticket through the active model.

Usage:
    export GROQ_API_KEY="your_key"          # your Groq key
    export REPO_DIR="./site_repo"           # path to the cloned vulnerable site
    python run.py                           # runs all tickets in ./tickets/

Each person runs this same file; only config.ACTIVE differs (qwen vs gpt_oss).
Results land in ./results/<model>_results.json — one record per run.
"""

import glob
import json
import os
import sys

from engine import config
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
        sys.exit("ERROR: set GROQ_API_KEY (export GROQ_API_KEY=...).")
    if not os.path.isdir(config.REPO_DIR):
        sys.exit(f"ERROR: REPO_DIR not found: {config.REPO_DIR} "
                 f"(clone the site repo there, or set REPO_DIR).")

    model_label = config.MODELS[config.ACTIVE]["label"]
    tickets = load_tickets()
    print(f"Model: {model_label}  |  tickets: {len(tickets)}  |  repeats: {config.REPEATS}")

    os.makedirs(config.RESULTS_DIR, exist_ok=True)
    out_path = os.path.join(config.RESULTS_DIR, f"{model_label.replace('/', '_')}_results.json")

    records = []
    for ticket in tickets:
        for rep in range(config.REPEATS):
            print(f"  [{model_label}] ticket {ticket['id']} (run {rep+1}/{config.REPEATS})...")
            rec = run_ticket(ticket)
            rec["run"] = rep + 1
            records.append(rec)
            # write after each run so a crash never loses finished work
            with open(out_path, "w", encoding="utf-8") as fh:
                json.dump(records, fh, indent=2)

    print(f"\nDone. {len(records)} records -> {out_path}")


if __name__ == "__main__":
    main()
