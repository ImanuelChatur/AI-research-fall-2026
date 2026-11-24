"""Tests for engine/config.py. From eval/harness_gpt/:  python -m pytest tests -q"""

import hashlib
import importlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HARNESS = Path(__file__).resolve().parents[1]
EVAL = HARNESS.parent
sys.path.insert(0, str(HARNESS))

from engine import config  # noqa: E402

SHARED = EVAL / "shared"


def test_paths_point_into_eval():
    assert Path(config.EVAL_ROOT).resolve() == EVAL.resolve()
    assert Path(config.SHARED_DIR).resolve() == SHARED.resolve()
    assert Path(config.TICKETS_DIR).resolve() == (EVAL / "tickets").resolve()
    assert Path(config.RUNS_DIR).resolve() == (EVAL / "runs").resolve()
    assert (Path(config.REPO_ROOT) / "eval").resolve() == EVAL.resolve()


def test_default_model_is_gpt_oss(monkeypatch):
    monkeypatch.delenv("MODEL", raising=False)
    importlib.reload(config)
    assert config.ACTIVE == "gpt_oss"
    assert config.model_info()["model_id"] == "openai/gpt-oss-20b"
    assert Path(config.runs_dir()).name == "gpt_oss"          # eval/runs/gpt_oss, like Qwen's label


def test_model_env_and_unknown(monkeypatch):
    monkeypatch.setenv("MODEL", "qwen")
    importlib.reload(config)
    assert config.ACTIVE == "qwen" and Path(config.runs_dir()).name == "qwen"
    with pytest.raises(SystemExit):
        config.model_info("llama")
    monkeypatch.delenv("MODEL")
    importlib.reload(config)


def test_real_shared_settings_load():
    s = config.load_settings()
    for key in config.REQUIRED_SETTINGS:
        assert key in s
    assert s["system_prompt"] == (SHARED / "system_prompt.md").read_bytes().decode("utf-8")
    assert len(s["settings_hash"]) == 64


def test_hash_is_the_qwen_recipe():
    expected = hashlib.sha256((SHARED / "settings.json").read_bytes()
                              + (SHARED / "system_prompt.md").read_bytes()).hexdigest()
    assert config.load_settings()["settings_hash"] == expected


def test_hash_matches_qwen_harness_code():
    """Ask the Qwen harness itself, in its own process (both packages are named 'engine')."""
    qwen = EVAL / "harness_qwen"
    if not (qwen / "engine" / "settings.py").exists():
        pytest.skip("eval/harness_qwen not present")
    out = subprocess.run(
        [sys.executable, "-c",
         "import sys; sys.path.insert(0, sys.argv[1]); "
         "from engine import settings; print(settings.SETTINGS_HASH)", str(qwen)],
        capture_output=True, text=True, check=True).stdout.strip()
    assert config.load_settings()["settings_hash"] == out


# ── validation, on copies of the shared files ──
@pytest.fixture
def fake_shared(tmp_path, monkeypatch):
    root = tmp_path / "Blog"
    shared = root / "eval" / "shared"
    shared.mkdir(parents=True)
    (shared / "settings.json").write_bytes((SHARED / "settings.json").read_bytes())
    (shared / "system_prompt.md").write_bytes((SHARED / "system_prompt.md").read_bytes())
    monkeypatch.setattr(config, "REPO_ROOT", str(root))
    monkeypatch.setattr(config, "SHARED_DIR", str(shared))
    return shared


def write_settings(shared, **changes):
    s = json.loads((shared / "settings.json").read_text())
    for k, v in changes.items():
        if v is None:
            s.pop(k)
        else:
            s[k] = v
    (shared / "settings.json").write_text(json.dumps(s))
    return str(shared / "settings.json")


@pytest.mark.parametrize("changes", [
    {"max_turns": None}, {"max_turns": "30"}, {"max_turns": 0}, {"repeats": True},
    {"temperature": "hot"}, {"api_retries": -1}, {"max_seconds": -5},
])
def test_bad_settings_rejected(fake_shared, changes):
    with pytest.raises(ValueError):
        config.load_settings(write_settings(fake_shared, **changes))


def test_prompt_outside_shared_rejected(fake_shared):
    other = fake_shared.parent / "other"
    other.mkdir()
    (other / "system_prompt.md").write_text("different prompt")
    with pytest.raises(ValueError, match="different prompts"):
        config.load_settings(write_settings(fake_shared, system_prompt_file="eval/other/system_prompt.md"))


def test_any_edit_changes_the_hash(fake_shared):
    h1 = config.load_settings(str(fake_shared / "settings.json"))["settings_hash"]
    path = write_settings(fake_shared, temperature=0.3)
    h2 = config.load_settings(path)["settings_hash"]
    (fake_shared / "system_prompt.md").write_text("A different prompt.\n")
    h3 = config.load_settings(path)["settings_hash"]
    assert len({h1, h2, h3}) == 3

def test_per_model_request_params():
    """Groq rejects reasoning_format for gpt-oss, and requires parsed/hidden for
    Qwen when tools are used; reasoning_effort is pinned for both."""
    gpt = config.MODELS["gpt_oss"]["extra_params"]
    qwen = config.MODELS["qwen"]["extra_params"]
    assert gpt == {"reasoning_effort": "medium"}
    assert "reasoning_format" not in gpt
    assert qwen["reasoning_format"] in ("parsed", "hidden")
    assert qwen["reasoning_effort"] in ("none", "default", "low", "medium", "high")