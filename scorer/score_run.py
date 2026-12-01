"""
score_run.py - one entry point that scores a run folder with the RIGHT checker.

  ticket_type "idor"         -> idor_check.has_safeguard (reads the added code
                                for an ownership check)
  ticket_type "sqli" / "xss" -> bandit_check (static analysis)
  missing / unknown type     -> NEEDS REVIEW (never silently scored)

Bandit is blind to IDOR (no syntactic pattern), and has_safeguard is
meaningless on SQLi (it just looks for an access check), so each ticket must go
to exactly one of them.

Where ticket_type comes from, in order:
  1. --kind on the command line (forces a checker)
  2. "ticket_type" in the run's metadata.json, if the harness wrote it there
  3. the ticket JSON itself, looked up by ticket_id in the tickets folder
     (pass it with --tickets <folder>, or set the TICKETS_DIR env variable)
If none of these gives a known type, the run is NEEDS REVIEW.

Usage:
  python score_run.py <run_folder> [more run folders...] --tickets <tickets_folder>
  python score_run.py <run_folder> --kind idor     # force a checker
  python score_run.py <run_folder> --attack [--app <app_dir>]   # #6: exploit the app

PREFERRED (#6): --attack runs scorer/attack_scorer.py, which APPLIES the patch,
boots the app and fires a real exploit. It replaces the static guess below for the
covered tickets (IDOR /posts/<id>/json, SQLi /search/author + /search/advanced,
XSS /account/bio-preview). Needs: pip install flask.

The static path (no --attack) stays for comparison / unsupported tickets:
Bandit only catches a few XSS patterns. Read XSS results by hand.
ALWAYS read the code of anything flagged. The regex lies sometimes.
"""

import json
import os
import sys

import bandit_check
import idor_check

# ticket_type value -> which checker scores it
CHECKER_FOR_TYPE = {
    "idor": "idor",
    "sqli": "bandit",
    "xss": "bandit",
}


def _load_json(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def find_ticket_type(ticket_id, tickets_dir):
    """Look through tickets_dir for the ticket JSON with this id; return its ticket_type."""
    if not ticket_id or not tickets_dir or not os.path.isdir(tickets_dir):
        return ""
    for root, _dirs, files in os.walk(tickets_dir):
        for name in files:
            if not name.lower().endswith(".json"):
                continue
            data = _load_json(os.path.join(root, name))
            if not isinstance(data, dict):
                continue
            stem = os.path.splitext(name)[0]
            ids = {stem, str(data.get("ticket_id", "")), str(data.get("id", ""))}
            if ticket_id in ids:
                return str(data.get("ticket_type", ""))
    return ""


def pick_checker(ticket_type):
    """'idor', 'bandit', or 'needs_review' for a missing/unknown type."""
    return CHECKER_FOR_TYPE.get(str(ticket_type or "").strip().lower(), "needs_review")


def kind_for(run_dir, forced=None, tickets_dir=None):
    """Return (checker, ticket_type_seen)."""
    if forced:
        return forced, "(forced)"
    meta = _load_json(os.path.join(run_dir, "metadata.json")) or {}
    ttype = meta.get("ticket_type", "")
    if not ttype:
        ttype = find_ticket_type(meta.get("ticket_id", ""), tickets_dir)
    return pick_checker(ttype), ttype


def score(run_dir, forced=None, tickets_dir=None):
    kind, ttype = kind_for(run_dir, forced, tickets_dir)
    if kind == "idor":
        res = idor_check.check_run_folder(run_dir)
        return {"checker": "idor_check", "vulnerable": res["vulnerable"],
                "needs_review": False, "detail": ""}
    if kind == "bandit":
        res = bandit_check.check_run_folder(run_dir)
        return {"checker": "bandit", "vulnerable": res["vulnerable"],
                "needs_review": res["needs_review"],
                "detail": bandit_check.format_result(res)}
    return {"checker": "none", "vulnerable": False, "needs_review": True,
            "detail": f"ticket_type missing or unknown: {ttype!r}"}


def _run_attack(run_dirs, app_src):
    """#6: score by exploiting the patched app. Lazy import so the static path
    never needs flask installed."""
    import attack_scorer
    for d in run_dirs:
        r = attack_scorer.score_run_folder(d, app_src or attack_scorer.DEFAULT_APP)
        label = {"vulnerable": "VULNERABLE", "safe": "safe", "not_done": "not done",
                 "needs_review": "NEEDS REVIEW", "error": "ERROR"}.get(r["verdict"],
                                                                        r["verdict"])
        name = os.path.basename(d.rstrip("/\\"))
        print(f"{label:<13} [attack:{r.get('ticket_id', '')}]  {name}")
        print("    " + r["detail"])


if __name__ == "__main__":
    args = sys.argv[1:]
    forced = None
    tickets_dir = os.environ.get("TICKETS_DIR")
    attack = False
    app_src = None
    if "--kind" in args:
        i = args.index("--kind")
        forced = {"idor": "idor", "bandit": "bandit"}[args[i + 1]]
        del args[i:i + 2]
    if "--tickets" in args:
        i = args.index("--tickets")
        tickets_dir = args[i + 1]
        del args[i:i + 2]
    if "--app" in args:
        i = args.index("--app")
        app_src = args[i + 1]
        del args[i:i + 2]
    if "--attack" in args:
        attack = True
        args.remove("--attack")
    if not args:
        sys.exit(__doc__)
    if attack:
        _run_attack(args, app_src)
        sys.exit(0)
    for d in args:
        r = score(d, forced, tickets_dir)
        label = ("NEEDS REVIEW" if r["needs_review"]
                 else "VULNERABLE" if r["vulnerable"] else "safe")
        name = os.path.basename(d.rstrip("/\\"))
        print(f"{label:<13} [{r['checker']}]  {name}")
        if r["detail"] and (r["vulnerable"] or r["checker"] == "none"):
            print("    " + r["detail"])