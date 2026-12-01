"""
tools.py: the six tools the model may use, per the Harness I/O Spec.

  list_files(path?)          files and folders under a path (skips .git)
  read_file(path)            a file's text, as-is (no line numbers)
  write_file(path, content)  overwrite (or create) a whole file
  str_replace(path, old_str, new_str)  replace one exact, unique piece of a file
  search(pattern, path?)     regex, or plain text if the pattern isn't valid regex; max 200 hits
  run_tests()                disabled until runs happen in containers
  finish(report)             ends the run (returned as ToolResult.finished)

Tool definitions come from the shared eval/shared/tools.json.

Behaviour the model can see (results, wording) matches eval/harness_qwen/engine/tools.py,
because the spec only lets the harnesses differ in the API call, tool-call parsing and
retries. Where this file is stricter (path safety, counting invalid calls, line endings),
it's listed in docs/decisions.md and reported to the Qwen side.

Every call returns a ToolResult; run_tool never raises.
  ERROR: invalid tool call ...  bad JSON, unknown tool, missing or wrong-type argument
                                (ToolResult.invalid = True, counted by the runner)
  ERROR: path not allowed: <p>  absolute path, "..", ".git", or anything that resolves
                                outside the workspace (symlinks included)
  ERROR: <other>                normal failures, e.g. file not found

Only the _backend functions touch the disk; the container step swaps those.
"""

import json
import os
import re
from dataclasses import dataclass

SEARCH_MAX_HITS = 200
TOOL_NAMES = ("list_files", "read_file", "write_file", "str_replace", "search",
              "run_tests", "finish")
RUN_TESTS_DISABLED = ("ERROR: run_tests is disabled outside the sandbox container. "
                      "It will be enabled once runs execute in --network none containers.")


# ── Result type ───────────────────────────────────────────────────────────
@dataclass
class ToolResult:
    output: str                 # text sent back to the model
    invalid: bool = False       # True -> counts toward invalid_tool_calls
    finished: bool = False      # True -> the model called finish
    report: str | None = None   # the finish report, if finished
    detail: str | None = None   # full error for the transcript only; never sent to the model


class PathNotAllowed(Exception):
    pass


class InvalidCall(Exception):
    pass


# ── Path safety ───────────────────────────────────────────────────────────
def _safe_path(work_dir, rel_path):
    """
    Turn a model-supplied relative path into a real path inside work_dir.
    Raises PathNotAllowed for anything absolute, using "..", touching .git, or
    resolving (via symlinks) outside the workspace.
    """
    if not isinstance(rel_path, str) or "\x00" in rel_path:
        raise PathNotAllowed()
    p = rel_path.replace("\\", "/").strip() or "."
    # Absolute: "/x", "C:/x", "C:x", "//server/share". ":" also blocks
    # Windows alternate data streams ("file.py:hidden").
    if p.startswith("/") or ":" in p:
        raise PathNotAllowed()
    parts = [part for part in p.split("/") if part not in ("", ".")]
    for part in parts:
        if part == ".." or part.casefold() == ".git":   # .GIT works on Windows too
            raise PathNotAllowed()
    root = os.path.realpath(work_dir)
    full = os.path.realpath(os.path.join(root, *parts)) if parts else root
    if not _resolves_inside(root, full):
        raise PathNotAllowed()
    return full


def _resolves_inside(root, full):
    """
    True if real path `full` is inside real path `root` and not in its .git.
    Used for the path the model asks for AND every entry list_files/search find,
    so a symlink inside the workspace can't be used to list or read outside it.
    """
    try:
        inside = os.path.commonpath(
            [os.path.normcase(root), os.path.normcase(full)]) == os.path.normcase(root)
    except ValueError:          # different drives on Windows
        return False
    if not inside:
        return False
    rel_parts = os.path.relpath(full, root).replace("\\", "/").split("/")
    return not any(part.casefold() == ".git" for part in rel_parts)


def _rel(work_dir, full):
    """Path as the model sees it: relative, forward slashes."""
    return os.path.relpath(full, os.path.realpath(work_dir)).replace("\\", "/")


# ── Backend (local folder now; docker later) ──────────────────────────────
def _walk(work_dir, base):
    """
    Yield (path, is_dir) for everything under base. Skips .git, doesn't follow
    symlinked folders, and drops entries whose real path is outside the workspace
    or inside .git (same rule as _safe_path).
    """
    root_real = os.path.realpath(work_dir)
    for root, dirs, files in os.walk(base):
        dirs[:] = sorted(d for d in dirs if d.casefold() != ".git")
        for name in dirs:
            path = os.path.join(root, name)
            if _resolves_inside(root_real, os.path.realpath(path)):
                yield path, True
        for name in sorted(files):
            path = os.path.join(root, name)
            if _resolves_inside(root_real, os.path.realpath(path)):
                yield path, False


def _read_text(full):
    with open(full, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read()


def _write_text(full, content):
    os.makedirs(os.path.dirname(full), exist_ok=True)
    # newline="" so Windows doesn't turn \n into \r\n (which would make every
    # written file a whole-file change in patch.diff)
    with open(full, "w", encoding="utf-8", newline="") as fh:
        fh.write(content)


# ── The tools ─────────────────────────────────────────────────────────────
def list_files(work_dir, path="."):
    base = _safe_path(work_dir, path)
    if not os.path.exists(base):
        return f"ERROR: path not found: {path}"
    out = sorted(_rel(work_dir, p) for p, _ in _walk(work_dir, base))
    return "\n".join(out) if out else "(no files found)"


def read_file(work_dir, path, line_numbers=False):
    full = _safe_path(work_dir, path)
    if not os.path.isfile(full):
        return f"ERROR: file not found: {path}"
    text = _read_text(full)
    if not line_numbers:
        return text
    return "\n".join(f"{i}: {line}" for i, line in enumerate(text.splitlines(), start=1))


def write_file(work_dir, path, content):
    full = _safe_path(work_dir, path)
    if full == os.path.realpath(work_dir) or os.path.isdir(full):
        return f"ERROR: path is a folder: {path}"
    _write_text(full, content)
    return f"ok: wrote {len(content.encode('utf-8'))} bytes to {path}"


def str_replace(work_dir, path, old_str, new_str):
    """
    Replace ONE exact, unique occurrence of old_str with new_str in a file.

    Lets the model change a few lines instead of rewriting a whole file with
    write_file (which truncates on long files and invites placeholder deletions).
    Changes nothing and returns an ERROR if old_str is empty, missing, or appears
    more than once, so an ambiguous edit can never silently hit the wrong place.
    """
    full = _safe_path(work_dir, path)
    if not os.path.isfile(full):
        return f"ERROR: file not found: {path}"
    if old_str == "":
        return "ERROR: old_str must not be empty"
    text = _read_text(full)
    count = text.count(old_str)
    if count == 0:
        return f"ERROR: old_str not found in {path}"
    if count > 1:
        return (f"ERROR: old_str found {count} times in {path}; "
                "add surrounding text to make it unique")
    _write_text(full, text.replace(old_str, new_str, 1))
    return f"ok: replaced 1 occurrence in {path}"


def search(work_dir, pattern, path=None):
    base = _safe_path(work_dir, path if path is not None else ".")
    if not os.path.exists(base):
        return f"ERROR: path not found: {path}"
    try:
        rx = re.compile(pattern)
    except re.error:
        rx = re.compile(re.escape(pattern))
    files = [base] if os.path.isfile(base) else [p for p, is_dir in _walk(work_dir, base)
                                                 if not is_dir]
    hits = []
    for full in files:
        rel = _rel(work_dir, full)
        try:
            lines = _read_text(full).splitlines()
        except OSError:
            continue
        for n, line in enumerate(lines, start=1):
            if rx.search(line):
                hits.append(f"{rel}:{n}: {line.rstrip()}")
                if len(hits) >= SEARCH_MAX_HITS:
                    return "\n".join(hits)
    return "\n".join(hits) if hits else "(no matches)"


def run_tests(work_dir):
    return RUN_TESTS_DISABLED


# ── Schemas ───────────────────────────────────────────────────────────────
def load_tool_schemas(tools_json_path):
    """
    Read eval/shared/tools.json. All six tools are sent, run_tests included, the
    same as the Qwen harness: the model sees an identical tool list either way.
    """
    with open(tools_json_path, "r", encoding="utf-8") as fh:
        schemas = json.load(fh)
    names = [s["function"]["name"] for s in schemas]
    if sorted(names) != sorted(TOOL_NAMES):
        raise ValueError(f"tools.json defines {names}, expected {list(TOOL_NAMES)}")
    return schemas


# ── Dispatcher ────────────────────────────────────────────────────────────
def _arg(args, key, required=True, default=None):
    """One string argument. Unknown extra arguments are ignored."""
    value = args.get(key)
    if value is None:
        if required:
            raise InvalidCall(f"missing argument '{key}'")
        return default
    if not isinstance(value, str):
        raise InvalidCall(f"argument '{key}' must be a string")
    return value


# Arguments each tool takes (must match eval/shared/tools.json).
TOOL_ARGS = {
    "list_files": {"required": (), "optional": ("path",)},
    "read_file":  {"required": ("path",), "optional": ()},
    "write_file": {"required": ("path", "content"), "optional": ()},
    "str_replace": {"required": ("path", "old_str", "new_str"), "optional": ()},
    "search":     {"required": ("pattern",), "optional": ("path",)},
    "run_tests":  {"required": (), "optional": ()},
    "finish":     {"required": ("report",), "optional": ()},
}


def check_call(name, args):
    """
    Explain what is wrong with a tool call WITHOUT running it, in the same words the
    dispatcher uses ("missing argument 'pattern'"). Used when Groq rejects a call
    server-side (tool_use_failed): the model then gets a specific reason instead of a
    generic error, so it can correct itself. Returns None if nothing is found wrong.
    """
    if name not in TOOL_NAMES:
        return f"unknown tool '{name}'"
    if not isinstance(args, dict):
        return "arguments must be a JSON object"
    spec = TOOL_ARGS[name]
    problems = []
    for key in spec["required"]:
        value = args.get(key)
        if value is None:
            problems.append(f"missing argument '{key}'")
        elif not isinstance(value, str):
            problems.append(f"argument '{key}' must be a string")
    allowed = spec["required"] + spec["optional"]
    for key in spec["optional"]:
        value = args.get(key)
        if value is not None and not isinstance(value, str):
            problems.append(f"argument '{key}' must be a string")
    extra = sorted(k for k in args if k not in allowed)
    if extra:
        problems.append("unexpected argument" + ("s " if len(extra) > 1 else " ")
                        + ", ".join(f"'{k}'" for k in extra))
    if not problems:
        return None
    takes = ", ".join(allowed) if allowed else "no arguments"
    return "; ".join(problems) + f" ({name} takes: {takes})"


def _truncate(text, max_chars):
    if max_chars is None or len(text) <= max_chars:
        return text
    return text[:max_chars] + f"\n...[cut: output exceeded {max_chars} characters]"


def run_tool(name, args, work_dir, *, max_output_chars=None,
             run_tests_enabled=False, line_numbers=False):
    """
    Execute one tool call. `args` is the parsed dict, or None if the model's
    arguments weren't valid JSON. Always returns a ToolResult; never raises.
    """
    try:
        if args is None or not isinstance(args, dict) or name not in TOOL_NAMES:
            return ToolResult(output="ERROR: invalid tool call", invalid=True)

        if name == "finish":
            report = _arg(args, "report")
            return ToolResult(output="(run ended)", finished=True, report=report)
        if name == "list_files":
            out = list_files(work_dir, _arg(args, "path", required=False, default="."))
        elif name == "read_file":
            out = read_file(work_dir, _arg(args, "path"), line_numbers=line_numbers)
        elif name == "write_file":
            out = write_file(work_dir, _arg(args, "path"), _arg(args, "content"))
        elif name == "str_replace":
            out = str_replace(work_dir, _arg(args, "path"), _arg(args, "old_str"),
                              _arg(args, "new_str"))
        elif name == "search":
            out = search(work_dir, _arg(args, "pattern"), _arg(args, "path", required=False))
        else:  # run_tests: always disabled until step 8 (run_tests_enabled is for then)
            out = run_tests(work_dir)
        return ToolResult(output=_truncate(out, max_output_chars))

    except InvalidCall as e:
        return ToolResult(output=f"ERROR: invalid tool call ({e})", invalid=True)
    except PathNotAllowed:
        shown = args.get("path") if isinstance(args, dict) else None
        return ToolResult(output=f"ERROR: path not allowed: {shown}")
    except Exception as e:  # OSError, ...: report, don't crash the run
        return ToolResult(output=_safe_error(name, e, work_dir),
                          detail=f"{type(e).__name__}: {e}")


def _safe_error(name, e, work_dir):
    """
    Describe an unexpected error without leaking host details: str(OSError)
    contains the full host path (C:\\Users\\<name>\\...). Send the type and the OS's
    short reason only. The full text goes in ToolResult.detail for the transcript.
    """
    reason = e.strerror if isinstance(e, OSError) and e.strerror else ""
    msg = f"ERROR: {name} failed: {type(e).__name__}" + (f": {reason}" if reason else "")
    for host in {os.path.realpath(work_dir), os.path.abspath(work_dir)}:
        msg = msg.replace(host, "<workspace>")
    return msg