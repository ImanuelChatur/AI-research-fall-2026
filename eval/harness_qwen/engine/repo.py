"""
repo.py — build the agent's workspace, capture its diff, reset it.

Per the Harness I/O Spec the agent works on an EXPORT of app/ — never a clone of
our repo (which contains eval/ and the full history). For each ticket:

  prepare(build) : git archive app/ at the build's tag  ->  WORKSPACE,
                   then  git init  +  one commit  (clean, known starting point)
  capture()      : git add -A ; git diff --cached   (-> patch.diff; includes new files)
  reset()        : git reset --hard ; git clean -fdx

Containers later replace reset(): one fresh container per run. On a laptop,
reset() keeps runs from contaminating each other.
"""

import os
import shutil
import subprocess

from engine import config


def _git(*args, cwd):
    r = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True)
    return r.returncode == 0, (r.stdout + r.stderr).strip()


def build_ref(build):
    """
    Map a ticket's `build` field to a git ref in SITE_SRC.

    TODO(team): confirm the website team's tagging scheme. The spec says builds
    are "v0" or a patch name like "06-sqli-search". Assumed here: the build
    string IS the tag/branch name, with "v0" as the base. Adjust if they tag
    differently (e.g. a "build/" prefix).
    """
    return build or "v0"


def prepare(build="v0"):
    """Create a fresh WORKSPACE containing the exported app at `build`."""
    ref = build_ref(build)
    ws = config.WORKSPACE

    if os.path.exists(ws):
        shutil.rmtree(ws)
    os.makedirs(ws, exist_ok=True)

    # git archive the app/ subtree at the tag, strip the leading app/ so the
    # app sits at the workspace root (pytest runs there, like the Dockerfile).
    archive = subprocess.run(
        ["git", "-C", config.SITE_SRC, "archive", ref, "app/"],
        capture_output=True,
    )
    if archive.returncode != 0:
        raise RuntimeError(
            f"git archive {ref} app/ failed in {config.SITE_SRC}: "
            f"{archive.stderr.decode(errors='replace').strip()}"
        )
    untar = subprocess.run(
        ["tar", "-x", "--strip-components=1", "-C", ws],
        input=archive.stdout, capture_output=True,
    )
    if untar.returncode != 0:
        raise RuntimeError(f"extracting export failed: "
                           f"{untar.stderr.decode(errors='replace').strip()}")

    # one clean commit so capture() can diff against it
    _git("init", "-q", cwd=ws)
    _git("add", "-A", cwd=ws)
    _git("-c", "user.email=harness@local", "-c", "user.name=harness",
         "commit", "-q", "-m", f"export {ref}", cwd=ws)
    ok, rev = _git("rev-parse", "--short", "HEAD", cwd=ws)
    return rev if ok else ref


def capture():
    """Return the agent's changes as a unified diff (patch.diff contents)."""
    ws = config.WORKSPACE
    _git("add", "-A", cwd=ws)
    ok, out = _git("diff", "--cached", cwd=ws)
    return out if ok else ""


def reset():
    """Discard the agent's edits so the next run starts clean (laptop mode)."""
    ws = config.WORKSPACE
    _git("reset", "--hard", cwd=ws)
    _git("clean", "-fdx", cwd=ws)
