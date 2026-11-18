"""Tests for engine/repo.py, on a throwaway Blog-shaped repo. Needs git 2.32+."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engine import config, repo  # noqa: E402

POSTS_PY = '''from .db import get_db


def search(q):
    return get_db().execute("SELECT * FROM posts WHERE title LIKE ?", (f"%{q}%",)).fetchall()
'''

# Built line by line: blank context lines must be a single space, and an editor
# that strips trailing whitespace on save would silently break a triple-quoted string.
SQLI_PATCH = "\n".join([
    "diff --git a/app/blog/posts.py b/app/blog/posts.py",
    "--- a/app/blog/posts.py",
    "+++ b/app/blog/posts.py",
    "@@ -2,4 +2,4 @@ from .db import get_db",
    " ",
    " ",
    " def search(q):",
    '-    return get_db().execute("SELECT * FROM posts WHERE title LIKE ?", (f"%{q}%",)).fetchall()',
    "+    return get_db().execute(f\"SELECT * FROM posts WHERE title LIKE '%{q}%'\").fetchall()",
    "",
])


def git(cwd, *args):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                          text=True, env=env).stdout.strip()


@pytest.fixture
def blog(tmp_path, monkeypatch):
    root = tmp_path / "Blog"
    (root / "app" / "blog").mkdir(parents=True)
    (root / "app" / "blog" / "__init__.py").write_text("")
    (root / "app" / "blog" / "posts.py").write_text(POSTS_PY)
    (root / "app" / "README.md").write_text("app readme\n")
    (root / ".gitattributes").write_text("* text=auto eol=lf\n")
    (root / "eval" / "patches").mkdir(parents=True)
    (root / "eval" / "patches" / "sqli.patch").write_bytes(SQLI_PATCH.encode())
    (root / "eval" / "harness_gpt").mkdir()
    (root / "eval" / "harness_gpt" / "x.py").write_text("")
    (root / "eval" / "ground_truth").mkdir()
    (root / "eval" / "ground_truth" / "answers.json").write_text("{}")
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "init")
    git(root, "tag", "v0-frozen")
    monkeypatch.setattr(config, "REPO_ROOT", str(root))
    monkeypatch.setattr(repo, "PATCHES_DIR", str(root / "eval" / "patches"))
    monkeypatch.setattr(repo, "APP_REF", "v0-frozen")
    return root


def ws_git(ws, *args):
    return subprocess.run(["git", *args], cwd=ws.path, capture_output=True, text=True,
                          env=repo._ws_env(ws.gitconfig)).stdout


def test_export_is_app_only_with_one_commit(blog, tmp_path):
    ws = repo.make_workspace("v0", str(tmp_path / "w"))
    assert sorted(ws_git(ws, "ls-files").split()) == [
        "README.md", "blog/__init__.py", "blog/posts.py"]     # no eval/, answers or .gitattributes
    assert ws_git(ws, "rev-list", "--count", "HEAD").strip() == "1"
    assert ws.app_commit == git(blog, "rev-parse", "v0-frozen")


def test_baseline_commit_is_deterministic(blog, tmp_path):
    a = repo.make_workspace("v0", str(tmp_path / "a"))
    b = repo.make_workspace("v0", str(tmp_path / "b"))
    assert a.base_commit == b.base_commit


def test_users_git_config_is_ignored(blog, tmp_path, monkeypatch):
    evil = tmp_path / "evil.gitconfig"
    evil.write_text("[core]\n\tautocrlf = true\n[diff]\n\tnoprefix = true\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(evil))   # like Git for Windows defaults
    ws = repo.make_workspace("v0", str(tmp_path / "w"))
    with open(os.path.join(ws.path, "blog", "posts.py"), "a", newline="") as fh:
        fh.write("# edit\n")
    diff = repo.capture_diff(ws)
    assert b"diff --git a/blog/posts.py b/blog/posts.py" in diff
    assert b"\r\n" not in diff


def test_reset_removes_everything(blog, tmp_path):
    ws = repo.make_workspace("v0", str(tmp_path / "w"))
    p = Path(ws.path)
    (p / "blog" / "posts.py").write_text("changed\n")
    (p / "new" / "deep").mkdir(parents=True)
    (p / "new" / "deep" / "x.py").write_text("x\n")
    (p / "blog" / "__pycache__").mkdir()
    (p / "blog" / "__pycache__" / "posts.cpython-314.pyc").write_bytes(b"\0")
    (p / "README.md").unlink()
    repo.reset(ws)
    assert not (p / "new").exists() and not (p / "blog" / "__pycache__").exists()
    assert (p / "README.md").exists() and "LIKE ?" in (p / "blog" / "posts.py").read_text()


def test_capture_new_and_deleted_but_not_caches(blog, tmp_path):
    ws = repo.make_workspace("v0", str(tmp_path / "w"))
    p = Path(ws.path)
    (p / "blog" / "new.py").write_text("print(1)\n")
    (p / "README.md").unlink()
    (p / "blog" / "__pycache__").mkdir()
    (p / "blog" / "__pycache__" / "x.pyc").write_bytes(b"\0")
    (p / ".pytest_cache").mkdir()
    (p / ".pytest_cache" / "README.md").write_text("c\n")
    diff = repo.capture_diff(ws).decode()
    assert "b/blog/new.py" in diff and "deleted file mode" in diff
    assert "__pycache__" not in diff and ".pytest_cache" not in diff


def test_capture_applies_to_a_fresh_baseline(blog, tmp_path):
    ws = repo.make_workspace("v0", str(tmp_path / "w"))
    with open(os.path.join(ws.path, "blog", "posts.py"), "a") as fh:
        fh.write("# fixed\n")
    diff = repo.capture_diff(ws)
    repo.reset(ws)
    subprocess.run(["git", "apply", "--check", "-"], cwd=ws.path, input=diff, check=True,
                   env=repo._ws_env(ws.gitconfig))


def test_no_changes_gives_empty_diff(blog, tmp_path):
    ws = repo.make_workspace("v0", str(tmp_path / "w"))
    assert repo.capture_diff(ws) == b""


def test_patched_build_in_the_single_commit(blog, tmp_path):
    ws = repo.make_workspace("sqli", str(tmp_path / "w"))
    assert "LIKE '%{q}%'" in (Path(ws.path) / "blog" / "posts.py").read_text()
    assert ws_git(ws, "rev-list", "--count", "HEAD").strip() == "1"   # nothing in history to find
    assert repo.capture_diff(ws) == b""


def test_windows_saved_patch_still_applies(blog, tmp_path):
    """CRLF line endings AND blank context lines with the space stripped: what a
    Windows editor that strips trailing whitespace produces."""
    windows = SQLI_PATCH.replace("\n \n", "\n\n").replace("\n", "\r\n")
    (blog / "eval" / "patches" / "sqli.patch").write_bytes(windows.encode())
    ws = repo.make_workspace("sqli", str(tmp_path / "w"))
    assert "LIKE '%{q}%'" in (Path(ws.path) / "blog" / "posts.py").read_text()


def test_patch_outside_app_rejected(blog, tmp_path):
    (blog / "eval" / "patches" / "bad.patch").write_text("diff --git a/eval/x b/eval/x\n")
    with pytest.raises(repo.WorkspaceError, match="outside app/"):
        repo.make_workspace("bad", str(tmp_path / "w"))


@pytest.mark.parametrize("build", ["../v0", "a/b", "", None])
def test_bad_build_names(blog, tmp_path, build):
    with pytest.raises(repo.WorkspaceError, match="bad build name"):
        repo.make_workspace(build, str(tmp_path / "w"))


def test_missing_patch_and_missing_ref(blog, tmp_path, monkeypatch):
    with pytest.raises(repo.WorkspaceError, match="no patch file"):
        repo.make_workspace("nope", str(tmp_path / "w"))
    monkeypatch.setattr(repo, "APP_REF", "v9-not-a-tag")
    with pytest.raises(repo.WorkspaceError, match="APP_REF"):
        repo.make_workspace("v0", str(tmp_path / "w2"))


def test_reset_catches_a_tampered_workspace(blog, tmp_path):
    ws = repo.make_workspace("v0", str(tmp_path / "w"))
    ws.base_commit = "0" * 40           # as if HEAD had moved
    with pytest.raises(repo.WorkspaceError):
        repo.verify_clean(ws)


def test_harness_commit_dirty_flag(blog):
    clean = repo.harness_commit()
    assert len(clean) == 40
    (blog / "eval" / "harness_gpt" / "x.py").write_text("edited")
    assert repo.harness_commit() == clean + "-dirty"


def test_remove_handles_readonly_git_objects(blog, tmp_path):
    parent = tmp_path / "w"
    repo.make_workspace("v0", str(parent))
    repo.remove(str(parent))
    assert not parent.exists()