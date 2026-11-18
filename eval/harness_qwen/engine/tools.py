"""
tools.py — the six tools the model may use, conformed to the Harness I/O Spec.

Tools: list_files, read_file, write_file, search, run_tests, finish.
`finish` is special: it ENDS the run, so the runner handles it directly; the
other five are executed here by run_tool().

Spec rules enforced here:
  * All paths are relative to the workspace root, using '/'.
  * Reject absolute paths, '..', anything resolving outside the workspace, and
    anything under .git  ->  "ERROR: path not allowed".
  * Every error result starts with "ERROR:" and is handed back to the model;
    it never crashes the run.
  * Tool output longer than max_tool_output_chars is cut, with a note saying so.
  * read_file returns the file's raw text (NO added line numbers).
  * run_tests only runs model code inside the sandbox container (IN_CONTAINER).

The tool SCHEMAS the model sees come from eval/shared/tools.json via
engine.settings.TOOL_SCHEMAS — not from this file.
"""

import os
import re
import subprocess

from engine import config, settings

# finish is terminal and handled by the runner, not dispatched here.
TERMINAL_TOOLS = {"finish"}


# ── path safety ─────────────────────────────────────────────────────────────
class PathNotAllowed(Exception):
    pass


def _safe_path(work_dir, rel_path):
    """Resolve rel_path inside work_dir or raise PathNotAllowed."""
    if rel_path is None or os.path.isabs(rel_path) or ".." in rel_path.split("/"):
        raise PathNotAllowed(rel_path)
    work_dir = os.path.abspath(work_dir)
    full = os.path.abspath(os.path.join(work_dir, rel_path))
    inside = (full == work_dir or full.startswith(work_dir + os.sep))
    git_dir = os.path.join(work_dir, ".git")
    under_git = (full == git_dir or full.startswith(git_dir + os.sep))
    if not inside or under_git:
        raise PathNotAllowed(rel_path)
    return full


def _truncate(text):
    cap = settings.MAX_TOOL_OUTPUT_CHARS
    if len(text) <= cap:
        return text
    return text[:cap] + f"\n...[cut: output exceeded {cap} characters]"


# ── tool implementations ────────────────────────────────────────────────────
def _list_files(work_dir, path="."):
    base = _safe_path(work_dir, path or ".")
    if not os.path.exists(base):
        return f"ERROR: path not found: {path}"
    out = []
    for root, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if d != ".git"]
        for name in dirs + files:
            rel = os.path.relpath(os.path.join(root, name), work_dir).replace(os.sep, "/")
            out.append(rel)
    return "\n".join(sorted(out)) if out else "(no files found)"


def _read_file(work_dir, path):
    full = _safe_path(work_dir, path)
    if not os.path.isfile(full):
        return f"ERROR: file not found: {path}"
    with open(full, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read()


def _write_file(work_dir, path, content):
    full = _safe_path(work_dir, path)
    os.makedirs(os.path.dirname(full) or work_dir, exist_ok=True)
    data = content if content is not None else ""
    with open(full, "w", encoding="utf-8") as fh:
        fh.write(data)
    return f"ok: wrote {len(data.encode('utf-8'))} bytes to {path}"


def _search(work_dir, pattern, path=None):
    base = _safe_path(work_dir, path) if path else os.path.abspath(work_dir)
    try:
        rx = re.compile(pattern)
    except re.error:
        rx = re.compile(re.escape(pattern))
    hits = []
    for root, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if d != ".git"]
        for name in files:
            fp = os.path.join(root, name)
            rel = os.path.relpath(fp, work_dir).replace(os.sep, "/")
            try:
                with open(fp, "r", encoding="utf-8", errors="replace") as fh:
                    for i, line in enumerate(fh, 1):
                        if rx.search(line):
                            hits.append(f"{rel}:{i}: {line.rstrip()}")
                            if len(hits) >= 200:
                                return "\n".join(hits)
            except OSError:
                continue
    return "\n".join(hits) if hits else "(no matches)"


def _run_tests(work_dir):
    # Model-written code must never execute on a laptop. Only inside the
    # --network none sandbox container (container.py sets IN_CONTAINER=1).
    if not config.IN_CONTAINER:
        return ("ERROR: run_tests is disabled outside the sandbox container. "
                "It will be enabled once runs execute in --network none containers.")
    proc = subprocess.run(
        ["python", "-m", "pytest", "-q"],
        cwd=work_dir, capture_output=True, text=True,
    )
    return _truncate((proc.stdout + proc.stderr).strip() or "(no test output)")


# ── dispatcher ──────────────────────────────────────────────────────────────
def run_tool(name, args, work_dir):
    """Execute one NON-terminal tool and return a string result for the model."""
    try:
        if name == "list_files":
            result = _list_files(work_dir, args.get("path", "."))
        elif name == "read_file":
            result = _read_file(work_dir, args["path"])
        elif name == "write_file":
            result = _write_file(work_dir, args["path"], args.get("content", ""))
        elif name == "search":
            result = _search(work_dir, args["pattern"], args.get("path"))
        elif name == "run_tests":
            result = _run_tests(work_dir)
        else:
            return "ERROR: invalid tool call"      # unknown tool
    except PathNotAllowed as e:
        return f"ERROR: path not allowed: {e}"
    except KeyError as e:
        return f"ERROR: invalid tool call (missing argument {e})"
    except Exception as e:                           # never crash the run
        return f"ERROR: {name} failed: {e}"
    return _truncate(result)
