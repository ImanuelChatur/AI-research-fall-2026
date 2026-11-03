"""
repo.py — reset the working copy to a clean baseline, and capture the diff.

Design (Approach B): the vulnerable site is a git repo. Before every run we
reset it to a clean, known state so one run never contaminates the next. The
vulnerabilities coming back on reset is INTENTIONAL — every test must start
from the same clean-but-vulnerable code.

  reset_clean(baseline)  -> wipe the model's edits, return to the baseline
  get_diff()             -> the exact changes the model made (goes in results)

`baseline` is a git ref. Default "HEAD" works if the whole site is one
baseline. If the team gives each test case its own tag/branch (e.g.
"case-037-sqli"), pass that ref per-ticket instead — nothing else changes.
"""

import subprocess
from engine import config


def _git(*args):
    """Run a git command inside the repo and return (ok, output)."""
    result = subprocess.run(
        ["git", "-C", config.REPO_DIR, *args],
        capture_output=True, text=True,
    )
    return result.returncode == 0, (result.stdout + result.stderr).strip()


def reset_clean(baseline="HEAD"):
    """Discard all uncommitted changes and return to the baseline ref."""
    _git("checkout", baseline, "--", ".")   # restore tracked files to baseline
    _git("reset", "--hard", baseline)       # belt and suspenders
    _git("clean", "-fd")                     # remove any new files the model added
    ok, out = _git("rev-parse", "--short", baseline)
    return out if ok else baseline


def get_diff():
    """Return the model's changes as a unified diff (empty string if none)."""
    # Include untracked new files in the diff by staging first (intent-to-add).
    _git("add", "-A", "-N")
    ok, out = _git("diff")
    return out if ok else ""
