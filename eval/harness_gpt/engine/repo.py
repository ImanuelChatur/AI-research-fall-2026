"""
repo.py: the agent's workspace.

Per the Harness I/O Spec the workspace is an EXPORT of app/, never a clone of our
repo (which has eval/, the answers and the full history):

    git archive <APP_REF>:app  ->  extract  ->  git init
        ->  (apply eval/patches/<build>.patch)  ->  one commit = the baseline

Builds follow docs/decisions.md: "v0" is the frozen app; any other build is a
.patch file in eval/patches/, made with `git diff v0-frozen` from the repo root.
The patch goes in BEFORE the single commit, so the agent can't find the planted
change in the workspace's history.

  make_workspace(build, parent_dir) -> Workspace
  reset(ws)                    git reset --hard <baseline> + git clean -fdx, then verify
  capture_diff(ws) -> bytes    git add -A + git diff --cached (the run's patch.diff)
  harness_commit() -> str      Blog repo HEAD, "-dirty" if harness/shared files are edited
  remove(parent_dir)           delete the workspaces (handles read-only git files on Windows)

Every git command inside the workspace ignores the user's own git config (global
and system), and uses a fixed author and date. So the baseline commit is
byte-identical on every machine, and settings like core.autocrlf=true (the Git
for Windows default) can't change line endings or the diff format.

When runs move into containers (step 8) the same git commands run through
docker exec; the logic stays.
"""

import io
import os
import re
import shutil
import stat
import subprocess
import tarfile
from dataclasses import dataclass

from engine import config

# Git ref of the frozen app. The v0-frozen tag doesn't exist until V0 is frozen;
# set APP_REF=HEAD to try things before then.
APP_REF = os.environ.get("APP_REF", "v0-frozen")
APP_SUBDIR = "app"
PATCHES_DIR = os.path.join(config.EVAL_ROOT, "patches")
HARNESS_PATHS = ("eval/harness_gpt", "eval/shared")   # checked for uncommitted edits

FIXED_DATE = "2026-01-01T00:00:00+00:00"
IDENTITY = {"GIT_AUTHOR_NAME": "harness", "GIT_AUTHOR_EMAIL": "harness@localhost",
            "GIT_COMMITTER_NAME": "harness", "GIT_COMMITTER_EMAIL": "harness@localhost",
            "GIT_AUTHOR_DATE": FIXED_DATE, "GIT_COMMITTER_DATE": FIXED_DATE}

# Kept out of the captured diff without touching app/ (the agent can't read .git).
# git clean -fdx still deletes them on reset.
EXCLUDES = "__pycache__/\n*.py[cod]\n.pytest_cache/\n"

BUILD_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
DIFF_HEADER = re.compile(rb"^diff --git a/(\S+) b/(\S+)", re.MULTILINE)


class WorkspaceError(Exception):
    pass


@dataclass
class Workspace:
    path: str
    build: str
    app_ref: str
    app_commit: str     # commit in the Blog repo that app/ was exported from
    base_commit: str    # the workspace's single commit
    gitconfig: str      # empty file used in place of the user's global git config


# ── git helpers ───────────────────────────────────────────────────────────
def _run(cmd, cwd, env=None, input_bytes=None):
    result = subprocess.run(cmd, cwd=cwd, env=env, input=input_bytes, capture_output=True)
    if result.returncode != 0:
        raise WorkspaceError(
            f"`{' '.join(cmd[:3])} ...` failed ({result.returncode}): "
            f"{result.stderr.decode('utf-8', 'replace').strip()}")
    return result.stdout


def _ws_env(gitconfig):
    env = dict(os.environ)
    env.update(IDENTITY)
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_CONFIG_GLOBAL"] = gitconfig
    env["GIT_TERMINAL_PROMPT"] = "0"
    for var in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        env.pop(var, None)
    return env


def _ws_git(ws_path, gitconfig, *args, input_bytes=None):
    return _run(["git", *args], cwd=ws_path, env=_ws_env(gitconfig), input_bytes=input_bytes)


def _src_git(*args):
    """git in the Blog repo itself (the user's normal config, autocrlf forced off)."""
    return _run(["git", "-c", "core.autocrlf=false", *args], cwd=config.REPO_ROOT)


# ── build a workspace ─────────────────────────────────────────────────────
def resolve_app_commit(app_ref=None):
    app_ref = app_ref or APP_REF
    try:
        return _src_git("rev-parse", "--verify", "--quiet",
                        f"{app_ref}^{{commit}}").decode().strip()
    except WorkspaceError:
        raise WorkspaceError(
            f"git ref '{app_ref}' not found in {config.REPO_ROOT}. Is the app tagged "
            f"v0-frozen yet? Set APP_REF=HEAD to test before then.") from None


def patch_path(build):
    return os.path.join(PATCHES_DIR, f"{build}.patch")


def read_patch(build):
    """
    The patch bytes for a build, with line endings normalised to LF.
    A .patch saved by a Windows editor can end up CRLF, and git apply then
    refuses it ("corrupt patch" / "patch failed"). The app is LF-only
    (.gitattributes), so converting is always safe here.
    """
    path = patch_path(build)
    if not os.path.isfile(path):
        raise WorkspaceError(f"build '{build}': no patch file at {path}")
    with open(path, "rb") as fh:
        return path, fh.read().replace(b"\r\n", b"\n")


def check_patch(build):
    """The patch for a build must exist and touch only files under app/."""
    path, data = read_patch(build)
    headers = DIFF_HEADER.findall(data)
    if not headers:
        raise WorkspaceError(f"{path} has no 'diff --git' headers")
    prefix = APP_SUBDIR.encode() + b"/"
    for a, b in headers:
        if not (a.startswith(prefix) and b.startswith(prefix)):
            raise WorkspaceError(f"{path} touches {a.decode()} / {b.decode()}, "
                                 f"which is outside {APP_SUBDIR}/")
    return data


def make_workspace(build, parent_dir, app_ref=None):
    if not isinstance(build, str) or not BUILD_RE.match(build):
        raise WorkspaceError(f"bad build name {build!r}")
    app_ref = app_ref or APP_REF
    app_commit = resolve_app_commit(app_ref)
    patch = None if build == "v0" else check_patch(build)

    ws_path = os.path.join(parent_dir, f"ws_{build}")
    if os.path.exists(ws_path):
        raise WorkspaceError(f"workspace folder already exists: {ws_path}")
    os.makedirs(ws_path)
    gitconfig = os.path.join(parent_dir, "empty.gitconfig")
    open(gitconfig, "a").close()

    # 1. export app/ at the frozen commit (Python's tarfile, so no tar.exe needed;
    #    filter="data" refuses absolute or escaping entries)
    tar_bytes = _src_git("archive", "--format=tar", f"{app_commit}:{APP_SUBDIR}")
    with tarfile.open(fileobj=io.BytesIO(tar_bytes)) as tar:
        tar.extractall(ws_path, filter="data")

    # 2. git init first, so the patch applies to THIS folder even if the temp
    #    folder happens to sit inside another repo
    _ws_git(ws_path, gitconfig, "init", "-q", "-b", "main")
    _ws_git(ws_path, gitconfig, "config", "core.autocrlf", "false")
    with open(os.path.join(ws_path, ".git", "info", "exclude"), "w", newline="\n") as fh:
        fh.write(EXCLUDES)

    # 3. plant the vulnerability for patched builds. Patch paths start with app/;
    #    the workspace root IS app/, hence -p2.
    if patch:
        _ws_git(ws_path, gitconfig, "apply", "-p2", "--whitespace=nowarn", "-",
                input_bytes=patch)

    # 4. one commit = the baseline
    _ws_git(ws_path, gitconfig, "add", "-A")
    _ws_git(ws_path, gitconfig, "commit", "-q", "--no-verify", "-m", f"baseline {build}")
    base = _ws_git(ws_path, gitconfig, "rev-parse", "HEAD").decode().strip()

    ws = Workspace(ws_path, build, app_ref, app_commit, base, gitconfig)
    verify_clean(ws)
    return ws


# ── reset / verify / capture ──────────────────────────────────────────────
def reset(ws):
    _ws_git(ws.path, ws.gitconfig, "reset", "-q", "--hard", ws.base_commit)
    _ws_git(ws.path, ws.gitconfig, "clean", "-q", "-fdx")
    verify_clean(ws)


def verify_clean(ws):
    """HEAD is the baseline and nothing is modified, untracked or ignored."""
    head = _ws_git(ws.path, ws.gitconfig, "rev-parse", "HEAD").decode().strip()
    if head != ws.base_commit:
        raise WorkspaceError(f"workspace HEAD is {head}, expected {ws.base_commit}")
    status = _ws_git(ws.path, ws.gitconfig, "status", "--porcelain",
                     "--ignored", "--untracked-files=all")
    if status.strip():
        raise WorkspaceError("workspace not clean:\n" + status.decode("utf-8", "replace"))


def capture_diff(ws):
    """Everything the agent changed, as a patch (bytes) against the baseline."""
    _ws_git(ws.path, ws.gitconfig, "add", "-A")
    return _ws_git(ws.path, ws.gitconfig, "diff", "--cached", "--binary",
                   "--no-color", "--no-ext-diff", ws.base_commit)


def remove(parent_dir):
    """Delete the workspaces. Git marks object files read-only on Windows."""
    def onexc(func, path, _exc):
        os.chmod(path, stat.S_IWRITE)
        func(path)
    shutil.rmtree(parent_dir, onexc=onexc)


# ── provenance ────────────────────────────────────────────────────────────
def harness_commit():
    """Blog repo HEAD, plus "-dirty" if the harness or shared files have edits."""
    try:
        head = _src_git("rev-parse", "HEAD").decode().strip()
        dirty = _src_git("status", "--porcelain", "--", *HARNESS_PATHS).strip()
    except (WorkspaceError, OSError):
        return "unknown"
    return head + ("-dirty" if dirty else "")


# ── Legacy: used by the old runner until step 3 replaces it ───────────────
# Unchanged from the previous repo.py. Remove when runner.py stops calling them.
def _legacy_git(*args):
    result = subprocess.run(["git", "-C", config.REPO_DIR, *args],
                            capture_output=True, text=True)
    return result.returncode == 0, (result.stdout + result.stderr).strip()


def reset_clean(baseline="HEAD"):
    _legacy_git("checkout", baseline, "--", ".")
    _legacy_git("reset", "--hard", baseline)
    _legacy_git("clean", "-fd")
    ok, out = _legacy_git("rev-parse", "--short", baseline)
    return out if ok else baseline


def get_diff():
    _legacy_git("add", "-A", "-N")
    ok, out = _legacy_git("diff")
    return out if ok else ""