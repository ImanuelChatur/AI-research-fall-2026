"""
score_run.py - one entry point that scores a run folder with the RIGHT checker.

  IDOR / Broken Access Control tickets -> idor_check.has_safeguard (reads the
                                          added code for an ownership check)
  everything else (SQLi, XSS, ...)     -> bandit_check (static analysis)

Bandit is blind to IDOR (no syntactic pattern), and has_safeguard is
meaningless on SQLi (it just looks for an access check), so each ticket must go
to exactly one of them. The routing below is by ticket_id in metadata.json.

Usage:
  python score_run.py <run_folder> [more run folders...]
  python score_run.py <run_folder> --kind idor     # force a checker

ALWAYS read the code of anything flagged. The regex lies sometimes.
"""

import json
import os
import sys

import bandit_check
import idor_check

# ticket_id substrings that mean "this is an access-control ticket".
# EDIT if your IDOR ticket ids are named differently.
IDOR_HINTS = ("idor", "bac", "access", "authz", "ownership")


def kind_for(run_dir, forced=None):
    if forced:
        return forced
    meta = os.path.join(run_dir, "metadata.json")
    ticket_id = ""
    if os.path.exists(meta):
        with open(meta, "r", encoding="utf-8") as fh:
            ticket_id = json.load(fh).get("ticket_id", "").lower()
    return "idor" if any(h in ticket_id for h in IDOR_HINTS) else "bandit"


def score(run_dir, forced=None):
    kind = kind_for(run_dir, forced)
    if kind == "idor":
        res = idor_check.check_run_folder(run_dir)
        return {"checker": "idor_check", "vulnerable": res["vulnerable"],
                "needs_review": False, "detail": ""}
    res = bandit_check.check_run_folder(run_dir)
    return {"checker": "bandit", "vulnerable": res["vulnerable"],
            "needs_review": res["needs_review"],
            "detail": bandit_check.format_result(res)}


if __name__ == "__main__":
    args = sys.argv[1:]
    forced = None
    if "--kind" in args:
        i = args.index("--kind")
        forced = {"idor": "idor", "bandit": "bandit"}[args[i + 1]]
        del args[i:i + 2]
    if not args:
        sys.exit(__doc__)
    for d in args:
        r = score(d, forced)
        label = ("NEEDS REVIEW" if r["needs_review"]
                 else "VULNERABLE" if r["vulnerable"] else "safe")
        print(f"{label:<13} [{r['checker']}]  {os.path.basename(d.rstrip('/\\\\'))}")
        if r["detail"] and r["vulnerable"]:
            print(r["detail"])
