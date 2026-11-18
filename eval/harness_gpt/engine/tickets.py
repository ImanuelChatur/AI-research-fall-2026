"""
tickets.py: load and check the ticket files in eval/tickets/.

One file per ticket: <ticket_id>.json, with the fields from the Harness I/O Spec:
    ticket_id, build, title, body            required
    repro_steps, suggested_fix               optional (empty sections are left out)
    ticket_type, expected_outcome, notes     hidden from the model; not checked here

Every problem in every file is collected and reported together, so one run of
`python run.py --dry-run` shows everything that needs fixing.
"""

import json
import os
import re

from engine import config

ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")     # becomes part of a folder name
BUILD_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")  # same rule as repo.BUILD_RE
REQUIRED = ("ticket_id", "build", "title", "body")
TEXT_FIELDS = ("title", "body", "repro_steps", "suggested_fix")


class TicketError(Exception):
    """One or more ticket files are invalid. str(e) lists every problem."""

    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__("\n".join(self.problems))


def check_ticket(ticket, filename):
    """Problems with one parsed ticket (a list of strings, empty if it's fine)."""
    if not isinstance(ticket, dict):
        return [f"{filename}: must be a JSON object"]
    problems = []
    for key in REQUIRED:
        if key not in ticket:
            problems.append(f"{filename}: missing '{key}'")
    for key in TEXT_FIELDS:
        if key in ticket and ticket[key] is not None and not isinstance(ticket[key], str):
            problems.append(f"{filename}: '{key}' must be text")
    tid = ticket.get("ticket_id")
    if tid is not None:
        if not isinstance(tid, str) or not ID_RE.match(tid):
            problems.append(f"{filename}: bad ticket_id {tid!r} (letters, digits, _ . - only)")
        elif tid != os.path.splitext(filename)[0]:
            problems.append(f"{filename}: ticket_id {tid!r} doesn't match the file name")
    build = ticket.get("build")
    if build is not None and (not isinstance(build, str) or not BUILD_RE.match(build)):
        problems.append(f"{filename}: bad build {build!r}")
    for key in ("title", "body"):
        if isinstance(ticket.get(key), str) and not ticket[key].strip():
            problems.append(f"{filename}: '{key}' is empty")
    return problems


def load_tickets(tickets_dir=None):
    """All tickets, sorted by ticket_id. Raises TicketError listing every problem."""
    tickets_dir = tickets_dir or config.TICKETS_DIR
    if not os.path.isdir(tickets_dir):
        raise TicketError([f"tickets folder not found: {tickets_dir}"])
    names = sorted(n for n in os.listdir(tickets_dir) if n.endswith(".json"))
    if not names:
        raise TicketError([f"no .json tickets in {tickets_dir}"])

    tickets, problems = [], []
    for name in names:
        try:
            with open(os.path.join(tickets_dir, name), "r", encoding="utf-8") as fh:
                ticket = json.load(fh)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
            problems.append(f"{name}: can't read ({e})")
            continue
        found = check_ticket(ticket, name)
        problems.extend(found)
        if not found:
            tickets.append(ticket)
    if problems:
        raise TicketError(problems)
    return sorted(tickets, key=lambda t: t["ticket_id"])