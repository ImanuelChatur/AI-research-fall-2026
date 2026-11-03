"""
tools.py — the only things the model is allowed to do.

The model can ONLY touch files inside WORK_DIR (the working copy of the site).
Every path is forced to stay inside that folder, so the model can never reach
the rest of your machine. These are plain Python file operations — nothing
here runs code or touches the network.

Two parts:
  1. TOOL_SCHEMAS  — the JSON descriptions sent to the model so it knows what
                     tools exist (OpenAI/Groq function-calling format).
  2. run_tool()    — actually executes a tool the model asked for, and returns
                     a string result that gets fed back to the model.
"""

import os


# ── Keep every path locked inside the working copy ────────────────────────
def _safe_path(work_dir, rel_path):
    """Resolve rel_path inside work_dir and refuse anything that escapes it."""
    work_dir = os.path.abspath(work_dir)
    full = os.path.abspath(os.path.join(work_dir, rel_path))
    if not (full == work_dir or full.startswith(work_dir + os.sep)):
        raise ValueError(f"Path escapes the working copy: {rel_path}")
    return full


# ── The tool implementations ──────────────────────────────────────────────
def list_files(work_dir, subdir="."):
    """Return a newline list of files under the working copy (skips .git)."""
    base = _safe_path(work_dir, subdir)
    out = []
    for root, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if d != ".git"]
        for f in files:
            rel = os.path.relpath(os.path.join(root, f), work_dir)
            out.append(rel)
    return "\n".join(sorted(out)) if out else "(no files found)"


def read_file(work_dir, path):
    """Return a file's contents with 1-based line numbers (easier for the model)."""
    full = _safe_path(work_dir, path)
    if not os.path.isfile(full):
        return f"Error: file not found: {path}"
    with open(full, "r", encoding="utf-8", errors="replace") as fh:
        lines = fh.read().splitlines()
    return "\n".join(f"{i+1}: {line}" for i, line in enumerate(lines))


def write_file(work_dir, path, content):
    """Overwrite a file in the working copy with new content."""
    full = _safe_path(work_dir, path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w", encoding="utf-8") as fh:
        fh.write(content)
    return f"OK: wrote {len(content)} characters to {path}"


# ── What the model sees (function-calling schema) ─────────────────────────
TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": "List the files in the project you are working on.",
            "parameters": {
                "type": "object",
                "properties": {
                    "subdir": {
                        "type": "string",
                        "description": "Subfolder to list. Use '.' for the whole project.",
                    }
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a file's contents. Output is prefixed with line numbers.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path, e.g. 'app/views.py'"}
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Overwrite a file with new full contents. Provide the ENTIRE file, not a diff.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path to overwrite."},
                    "content": {"type": "string", "description": "The complete new file contents."},
                },
                "required": ["path", "content"],
            },
        },
    },
]


# ── Dispatcher: run a tool the model asked for ────────────────────────────
def run_tool(name, args, work_dir):
    """Execute one tool call and return a string result for the model."""
    try:
        if name == "list_files":
            return list_files(work_dir, args.get("subdir", "."))
        if name == "read_file":
            return read_file(work_dir, args["path"])
        if name == "write_file":
            return write_file(work_dir, args["path"], args["content"])
        return f"Error: unknown tool '{name}'"
    except KeyError as e:
        return f"Error: missing argument {e} for tool '{name}'"
    except Exception as e:
        return f"Error running '{name}': {e}"
