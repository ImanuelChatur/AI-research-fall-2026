import json
import os
import shutil

import pytest

import run
from engine import config
from engine.model_client import AuthError, DailyLimitError

HASH = "h" * 64


def settings(repeats=2):
    return {"repeats": repeats, "settings_hash": HASH}


class FakeRepo:
    """Stands in for engine.repo: records what run.py asks of it."""

    def __init__(self, bad_patches=(), fail_workspace=None):
        self.made, self.removed, self.checked = [], [], []
        self.bad_patches, self.fail_workspace = set(bad_patches), fail_workspace

    def check_patch(self, build):
        self.checked.append(build)
        if build in self.bad_patches:
            raise run.repo.WorkspaceError(f"build '{build}': no patch file")

    def make_workspace(self, build, parent_dir):
        if build == self.fail_workspace:
            raise run.repo.WorkspaceError("git exploded")
        assert os.path.isdir(parent_dir)
        self.made.append(build)
        return f"ws:{build}"

    def remove(self, parent_dir):
        self.removed.append(parent_dir)
        shutil.rmtree(parent_dir)


class FakeRunner:
    def __init__(self, statuses=None, raises=None):
        self.calls, self.statuses, self.raises = [], statuses or {}, raises or {}

    def __call__(self, ticket, repeat, settings, ws, tool_schemas):
        key = (ticket["ticket_id"], repeat)
        self.calls.append((ticket["ticket_id"], repeat, ws))
        if key in self.raises:
            raise self.raises[key]
        return {"status": self.statuses.get(key, "finished"), "turns": 3,
                "input_tokens": 10, "output_tokens": 5}


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "API_KEY", "key")
    tdir = tmp_path / "tickets"
    tdir.mkdir()
    for tid, build in [("01-a", "v0"), ("02-b", "v0"), ("03-c", "06-sqli")]:
        (tdir / f"{tid}.json").write_text(json.dumps(
            {"ticket_id": tid, "build": build, "title": "T", "body": "B"}))
    lines = []
    return {"tickets": str(tdir), "runs": str(tmp_path / "runs"), "lines": lines,
            "out": lines.append, "tmp": tmp_path}


def go(env, argv, runner=None, repo_api=None, settings_=None):
    runner = runner or FakeRunner()
    repo_api = repo_api or FakeRepo()
    code = run.main(argv, run_ticket=runner, repo_api=repo_api,
                    settings=settings_ or settings(), tickets_dir=env["tickets"],
                    runs_dir=env["runs"], out=env["out"])
    return code, runner, repo_api


def make_done(env, tid, rep, status="finished", h=HASH, folder=None):
    d = os.path.join(env["runs"], folder or f"{tid}__r{rep}__x")
    os.makedirs(d)
    with open(os.path.join(d, "metadata.json"), "w") as fh:
        json.dump({"ticket_id": tid, "repeat": rep, "status": status, "settings_hash": h}, fh)


# ── order and basics ──────────────────────────────────────────────────────
def test_repeat_major_order(env):
    code, runner, _ = go(env, [])
    assert code == 0
    assert [(t, r) for t, r, _ in runner.calls] == [
        ("01-a", 1), ("02-b", 1), ("03-c", 1), ("01-a", 2), ("02-b", 2), ("03-c", 2)]


def test_repeats_flag_overrides_settings(env):
    _, runner, _ = go(env, ["--repeats", "1"])
    assert len(runner.calls) == 3
    assert any("overrides settings.json" in l for l in env["lines"])


def test_only_flag_repeated_and_comma_separated(env):
    _, runner, _ = go(env, ["--only", "01-a", "--only", "03-c,02-b", "--repeats", "1"])
    assert [t for t, _, _ in runner.calls] == ["01-a", "02-b", "03-c"]
    _, runner, _ = go(env, ["--only", "02-b", "--repeats", "1"])
    assert [t for t, _, _ in runner.calls] == ["02-b"]


def test_unknown_only_id_is_a_setup_error(env):
    code, runner, _ = go(env, ["--only", "nope"])
    assert code == 3 and runner.calls == []
    assert any("unknown ticket id" in l for l in env["lines"])


def test_one_workspace_per_build_shared_across_repeats_and_removed(env):
    _, runner, repo_api = go(env, [])
    assert repo_api.made == ["v0", "06-sqli"]
    assert {ws for _, _, ws in runner.calls} == {"ws:v0", "ws:06-sqli"}
    assert len(repo_api.removed) == 1 and not os.path.exists(repo_api.removed[0])


def test_workspace_for_unused_build_not_made(env):
    _, _, repo_api = go(env, ["--only", "01-a", "--repeats", "1"])
    assert repo_api.made == ["v0"]


# ── pre-flight ────────────────────────────────────────────────────────────
def test_patch_checked_up_front_for_non_v0_only(env):
    code, runner, repo_api = go(env, [], repo_api=FakeRepo(bad_patches={"06-sqli"}))
    assert code == 3 and runner.calls == [] and repo_api.made == []
    assert repo_api.checked == ["06-sqli"]


def test_patch_not_checked_for_builds_not_selected(env):
    code, _, repo_api = go(env, ["--only", "01-a", "--repeats", "1"],
                           repo_api=FakeRepo(bad_patches={"06-sqli"}))
    assert code == 0 and repo_api.checked == []


def test_bad_tickets_stop_before_anything_runs(env):
    (env["tmp"] / "tickets" / "04-d.json").write_text("{nope")
    code, runner, repo_api = go(env, [])
    assert code == 3 and runner.calls == [] and repo_api.made == []
    assert any("04-d.json" in l for l in env["lines"])


def test_missing_api_key(env, monkeypatch):
    monkeypatch.setattr(config, "API_KEY", None)
    code, runner, repo_api = go(env, [])
    assert code == 3 and runner.calls == [] and repo_api.made == []


# ── dry run ───────────────────────────────────────────────────────────────
def test_dry_run_calls_nothing_and_needs_no_key(env, monkeypatch):
    monkeypatch.setattr(config, "API_KEY", None)
    code, runner, repo_api = go(env, ["--dry-run"])
    assert code == 0 and runner.calls == [] and repo_api.made == []
    assert sum("would run" in l for l in env["lines"]) == 6
    assert not os.path.exists(env["runs"])


def test_dry_run_still_checks_patches(env):
    code, _, _ = go(env, ["--dry-run"], repo_api=FakeRepo(bad_patches={"06-sqli"}))
    assert code == 3


# ── resume ────────────────────────────────────────────────────────────────
def test_resume_skips_finished_and_limit_reached_same_hash(env):
    make_done(env, "01-a", 1)
    make_done(env, "02-b", 1, status="limit_reached")
    _, runner, _ = go(env, ["--resume"])
    assert [(t, r) for t, r, _ in runner.calls] == [
        ("03-c", 1), ("01-a", 2), ("02-b", 2), ("03-c", 2)]


def test_resume_reruns_errors_different_hash_and_interrupted(env):
    make_done(env, "01-a", 1, status="api_error")
    make_done(env, "02-b", 1, status="harness_error")
    make_done(env, "03-c", 1, h="other" * 12)
    os.makedirs(os.path.join(env["runs"], "01-a__r2__x"))       # no metadata.json
    open(os.path.join(env["runs"], "stray.txt"), "w").close()   # junk file in runs/
    (env["tmp"] / "runs" / "bad").mkdir()
    (env["tmp"] / "runs" / "bad" / "metadata.json").write_text("{broken")
    _, runner, _ = go(env, ["--resume"])
    assert len(runner.calls) == 6
    assert any("ignoring 1 finished run(s) made with different settings" in l
               for l in env["lines"])


def test_without_resume_everything_runs_again(env):
    make_done(env, "01-a", 1)
    _, runner, _ = go(env, [])
    assert len(runner.calls) == 6


def test_resume_with_everything_done(env):
    for t in ("01-a", "02-b", "03-c"):
        for r in (1, 2):
            make_done(env, t, r)
    code, runner, repo_api = go(env, ["--resume"])
    assert code == 0 and runner.calls == [] and repo_api.made == []
    assert any("Nothing to run" in l for l in env["lines"])


def test_find_done_ignores_other_status_values(env):
    make_done(env, "01-a", 1, status="weird")
    assert run.find_done(env["runs"], HASH) == (set(), 0)


# ── failures during the session ───────────────────────────────────────────
def test_stop_session_stops_everything_and_cleans_up(env):
    runner = FakeRunner(raises={("02-b", 1): DailyLimitError(
        "daily limit", kind="daily_limit")})
    code, runner, repo_api = go(env, [], runner=runner)
    assert code == 2
    assert [(t, r) for t, r, _ in runner.calls] == [("01-a", 1), ("02-b", 1)]
    assert len(repo_api.removed) == 1
    assert any("--resume" in l for l in env["lines"])


def test_auth_error_also_stops(env):
    runner = FakeRunner(raises={("01-a", 1): AuthError("bad key", kind="auth", status=401)})
    code, runner, _ = go(env, [], runner=runner)
    assert code == 2 and len(runner.calls) == 1


def test_api_error_run_does_not_stop_session_but_sets_exit_code(env):
    runner = FakeRunner(statuses={("01-a", 1): "api_error"})
    code, runner, _ = go(env, [], runner=runner)
    assert code == 1 and len(runner.calls) == 6


def test_limit_reached_is_a_normal_outcome(env):
    runner = FakeRunner(statuses={("01-a", 1): "limit_reached"})
    code, _, _ = go(env, [], runner=runner)
    assert code == 0


def test_workspace_failure_aborts_with_setup_code_and_cleans_up(env):
    code, runner, repo_api = go(env, [], repo_api=FakeRepo(fail_workspace="06-sqli"))
    assert code == 3
    assert [(t, r) for t, r, _ in runner.calls] == [("01-a", 1), ("02-b", 1)]
    assert len(repo_api.removed) == 1


def test_ctrl_c_cleans_up_and_exits_130(env):
    runner = FakeRunner(raises={("02-b", 1): KeyboardInterrupt()})
    code, runner, repo_api = go(env, [], runner=runner)
    assert code == 130 and len(runner.calls) == 2 and len(repo_api.removed) == 1


def test_summary_counts_statuses(env):
    runner = FakeRunner(statuses={("01-a", 1): "limit_reached"})
    go(env, ["--repeats", "1"], runner=runner)
    assert any("1 limit_reached" in l and "2 finished" in l for l in env["lines"])


def test_bad_repeats_flag():
    with pytest.raises(SystemExit):
        run.parse_args(["--repeats", "0"])