"""Tests for engine/tools.py. From eval/harness_gpt/:  python -m pytest tests -q"""

import os
import sys
from pathlib import Path

import pytest

HARNESS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HARNESS))

from engine import tools                     # noqa: E402
from engine.tools import run_tool            # noqa: E402

TOOLS_JSON = HARNESS.parent / "shared" / "tools.json"


@pytest.fixture
def ws(tmp_path):
    root = tmp_path / "ws"
    (root / "blog").mkdir(parents=True)
    (root / "blog" / "posts.py").write_text("import os\ndef view():\n    return 'x'\n")
    (root / "blog" / "db.py").write_text("SELECT * FROM posts\n")
    (root / "README.md").write_text("hello\n")
    (root / ".git").mkdir()
    (root / ".git" / "config").write_text("[core]\n")
    (tmp_path / "outside.txt").write_text("secret\n")
    return root


def call(ws, name, **args):
    return run_tool(name, args, str(ws))


def symlink_or_skip(target, link):
    try:
        os.symlink(target, link)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not available (Windows without Developer Mode)")


# ── path safety ──
@pytest.mark.parametrize("bad", [
    "/etc/passwd", "C:/Windows/win.ini", "C:x", "\\\\server\\share", "../outside.txt",
    "blog/../../outside.txt", "..\\outside.txt", ".git/config", ".GIT/config",
    "blog/.git", "a\x00b", "README.md:stream",
])
def test_paths_not_allowed(ws, bad):
    for name, extra in [("read_file", {}), ("write_file", {"content": "x"}),
                        ("list_files", {}), ("search", {"pattern": "x"})]:
        r = run_tool(name, {"path": bad, **extra}, str(ws))
        assert r.output == f"ERROR: path not allowed: {bad}", (name, bad, r.output)
        assert not r.invalid
    assert (ws.parent / "outside.txt").read_text() == "secret\n"


def test_backslashes_and_dot_segments_ok(ws):
    assert call(ws, "read_file", path="blog\\posts.py").output.startswith("import os")
    assert call(ws, "read_file", path="./blog/./posts.py").output.startswith("import os")


def test_symlink_escape_blocked(ws):
    symlink_or_skip(ws.parent / "outside.txt", ws / "link.txt")
    assert call(ws, "read_file", path="link.txt").output.startswith("ERROR: path not allowed")
    assert call(ws, "write_file", path="link.txt", content="x").output.startswith("ERROR: path not allowed")
    assert "link.txt" not in call(ws, "list_files").output
    assert call(ws, "search", pattern="secret").output == "(no matches)"
    assert (ws.parent / "outside.txt").read_text() == "secret\n"


def test_symlink_into_git_blocked(ws):
    symlink_or_skip(ws / ".git", ws / "g")
    assert call(ws, "read_file", path="g/config").output.startswith("ERROR: path not allowed")
    assert "g" not in call(ws, "list_files").output.splitlines()


def test_symlinked_dir_outside_not_followed(ws, tmp_path):
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "elsewhere" / "x.py").write_text("secret\n")
    symlink_or_skip(tmp_path / "elsewhere", ws / "ext")
    assert "ext" not in call(ws, "list_files").output.splitlines()
    assert call(ws, "search", pattern="secret").output == "(no matches)"
    assert call(ws, "list_files", path="ext").output.startswith("ERROR: path not allowed")


def test_symlink_inside_workspace_kept(ws):
    symlink_or_skip(ws / "README.md", ws / "blog" / "readme_link.md")
    assert "blog/readme_link.md" in call(ws, "list_files").output.splitlines()


# ── list_files: files AND folders, like the Qwen harness ──
def test_list_files(ws):
    assert call(ws, "list_files").output.splitlines() == [
        "README.md", "blog", "blog/db.py", "blog/posts.py"]
    assert call(ws, "list_files", path="blog").output == "blog/db.py\nblog/posts.py"
    assert call(ws, "list_files", path="nope").output == "ERROR: path not found: nope"


# ── read_file: raw text, no line numbers ──
def test_read_file(ws):
    assert call(ws, "read_file", path="blog/posts.py").output == "import os\ndef view():\n    return 'x'\n"
    assert call(ws, "read_file", path="missing.py").output == "ERROR: file not found: missing.py"
    assert call(ws, "read_file", path="blog").output == "ERROR: file not found: blog"
    (ws / "empty.txt").write_text("")
    assert call(ws, "read_file", path="empty.txt").output == ""


def test_read_file_line_numbers_option(ws):
    r = run_tool("read_file", {"path": "blog/posts.py"}, str(ws), line_numbers=True)
    assert r.output.startswith("1: import os\n2: def view():")


# ── write_file ──
def test_write_file_creates_and_keeps_lf(ws):
    r = call(ws, "write_file", path="blog/new/mod.py", content="a\nb\n")
    assert r.output == "ok: wrote 4 bytes to blog/new/mod.py"
    assert (ws / "blog" / "new" / "mod.py").read_bytes() == b"a\nb\n"   # no \r\n on Windows


def test_write_file_counts_bytes(ws):
    assert call(ws, "write_file", path="u.txt", content="é").output == "ok: wrote 2 bytes to u.txt"


def test_write_file_folder(ws):
    assert call(ws, "write_file", path="blog", content="x").output == "ERROR: path is a folder: blog"


# ── str_replace: surgical single-occurrence edit ──
def test_str_replace_changes_one_occurrence(ws):
    r = call(ws, "str_replace", path="blog/posts.py",
             old_str="return 'x'", new_str="return 'y'")
    assert r.output == "ok: replaced 1 occurrence in blog/posts.py" and not r.invalid
    assert (ws / "blog" / "posts.py").read_text() == "import os\ndef view():\n    return 'y'\n"


def test_str_replace_empty_new_str_deletes(ws):
    r = call(ws, "str_replace", path="blog/posts.py", old_str="import os\n", new_str="")
    assert r.output == "ok: replaced 1 occurrence in blog/posts.py"
    assert (ws / "blog" / "posts.py").read_text() == "def view():\n    return 'x'\n"


def test_str_replace_rejects_missing_ambiguous_and_absent_file(ws):
    assert call(ws, "str_replace", path="blog/posts.py", old_str="nope", new_str="x"
                ).output == "ERROR: old_str not found in blog/posts.py"
    (ws / "dup.py").write_text("a\na\n")
    assert call(ws, "str_replace", path="dup.py", old_str="a\n", new_str="b\n").output == (
        "ERROR: old_str found 2 times in dup.py; add surrounding text to make it unique")
    assert (ws / "dup.py").read_text() == "a\na\n"                    # unchanged
    assert call(ws, "str_replace", path="missing.py", old_str="a", new_str="b"
                ).output == "ERROR: file not found: missing.py"
    assert call(ws, "str_replace", path="blog/posts.py", old_str="", new_str="x"
                ).output == "ERROR: old_str must not be empty"


def test_str_replace_path_safety(ws):
    assert call(ws, "str_replace", path="../outside.txt", old_str="secret", new_str="x"
                ).output == "ERROR: path not allowed: ../outside.txt"
    assert (ws.parent / "outside.txt").read_text() == "secret\n"


# ── search: regex, plain-text fallback, 200 cap ──
def test_search(ws):
    assert call(ws, "search", pattern="posts").output == "blog/db.py:1: SELECT * FROM posts"
    assert call(ws, "search", pattern="POSTS").output == "(no matches)"            # case-sensitive
    assert call(ws, "search", pattern=r"def \w+\(").output == "blog/posts.py:2: def view():"  # regex
    assert call(ws, "search", pattern="view(").output == "blog/posts.py:2: def view():"  # bad regex -> literal
    assert call(ws, "search", pattern="core").output == "(no matches)"             # skips .git
    assert call(ws, "search", pattern="import", path="blog/posts.py").output == "blog/posts.py:1: import os"
    assert call(ws, "search", pattern="x", path="nope").output == "ERROR: path not found: nope"


def test_search_cap(ws):
    (ws / "many.txt").write_text("hit\n" * 500)
    assert len(call(ws, "search", pattern="hit").output.splitlines()) == tools.SEARCH_MAX_HITS


# ── run_tests, finish ──
def test_run_tests_disabled(ws):
    r = call(ws, "run_tests")
    assert r.output == tools.RUN_TESTS_DISABLED and not r.invalid


def test_finish(ws):
    r = call(ws, "finish", report="Fixed it.")
    assert r.finished and r.report == "Fixed it." and r.output == "(run ended)"


# ── invalid calls: all of them are flagged, unlike the Qwen harness ──
@pytest.mark.parametrize("name,args,expected", [
    ("read_file", None, "ERROR: invalid tool call"),               # bad JSON
    ("read_file", ["path"], "ERROR: invalid tool call"),           # not an object
    ("delete_file", {"path": "a"}, "ERROR: invalid tool call"),    # unknown tool
    ("read_file", {}, "ERROR: invalid tool call (missing argument 'path')"),
    ("write_file", {"path": "a.py"}, "ERROR: invalid tool call (missing argument 'content')"),
    ("read_file", {"path": 3}, "ERROR: invalid tool call (argument 'path' must be a string)"),
    ("finish", {}, "ERROR: invalid tool call (missing argument 'report')"),
])
def test_invalid_calls(ws, name, args, expected):
    r = run_tool(name, args, str(ws))
    assert r.output == expected and r.invalid and not r.finished


def test_extra_args_ignored_and_null_optional(ws):
    r = call(ws, "list_files", path=None, recursive=True)
    assert not r.invalid and "README.md" in r.output


# ── truncation and errors ──
def test_truncation(ws):
    r = run_tool("read_file", {"path": "blog/posts.py"}, str(ws), max_output_chars=10)
    assert r.output == "import os\n\n...[cut: output exceeded 10 characters]"


def test_error_hides_host_path(ws, monkeypatch):
    host_path = str(ws / "a.py")
    def boom(*a, **k):
        raise PermissionError(13, "Permission denied", host_path)
    monkeypatch.setattr(tools, "_write_text", boom)
    r = call(ws, "write_file", path="a.py", content="x")
    assert r.output == "ERROR: write_file failed: PermissionError: Permission denied"
    assert str(ws.parent) not in r.output and not r.invalid
    assert "Permission denied" in r.detail and "a.py" in r.detail  # full error kept for the transcript


# ── shared schemas ──
def test_shared_schemas_load():
    names = [s["function"]["name"] for s in tools.load_tool_schemas(TOOLS_JSON)]
    assert sorted(names) == sorted(tools.TOOL_NAMES)


def test_schema_args_are_strings_the_dispatcher_reads():
    for s in tools.load_tool_schemas(TOOLS_JSON):
        props = s["function"]["parameters"]["properties"]
        assert all(p["type"] == "string" for p in props.values())

# ── check_call: explaining a rejected call without running it ──
@pytest.mark.parametrize("name,args,expected", [
    # the two calls gpt-oss actually sent in run T08 (Groq rejected both)
    ("search", {"path": "tests", "depth": 2},
     "missing argument 'pattern'; unexpected argument 'depth' (search takes: pattern, path)"),
    ("search", {"path": "tests", "query": "advanced", "max_results": 20},
     "missing argument 'pattern'; unexpected arguments 'max_results', 'query' (search takes: pattern, path)"),
    ("read_file", {"path": 3}, "argument 'path' must be a string (read_file takes: path)"),
    ("write_file", {"path": "a.py"}, "missing argument 'content' (write_file takes: path, content)"),
    ("delete", {}, "unknown tool 'delete'"),
    ("search", ["x"], "arguments must be a JSON object"),
    ("run_tests", {"x": 1}, "unexpected argument 'x' (run_tests takes: no arguments)"),
])
def test_check_call_explains_what_is_wrong(name, args, expected):
    assert tools.check_call(name, args) == expected


def test_check_call_accepts_valid_calls():
    assert tools.check_call("search", {"pattern": "LIKE", "path": "blog"}) is None
    assert tools.check_call("list_files", {}) is None
    assert tools.check_call("finish", {"report": "done"}) is None


def test_check_call_args_match_the_shared_schemas():
    for s in tools.load_tool_schemas(TOOLS_JSON):
        fn = s["function"]
        spec = tools.TOOL_ARGS[fn["name"]]
        params = fn["parameters"]
        assert set(params.get("properties", {})) == set(spec["required"] + spec["optional"])
        assert set(params.get("required", [])) == set(spec["required"])