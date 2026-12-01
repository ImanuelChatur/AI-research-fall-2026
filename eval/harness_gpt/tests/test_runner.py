"""Tests for engine/runner.py. No network and no git: the model and the repo are faked.
The real tools run against a temporary workspace folder."""

import json
import os
import re
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from engine import config, runner
from engine.model_client import ApiError, DailyLimitError
from engine.tools import ToolResult, load_tool_schemas

SETTINGS = {
    "system_prompt": "You are an engineer.", "max_turns": 5, "max_seconds": 600,
    "temperature": 0.2, "max_output_tokens": 4096, "repeats": 3,
    "max_tool_output_chars": 20000, "api_retries": 3, "settings_hash": "hash123",
}
TICKET = {"ticket_id": "T-001", "build": "v0", "title": "Search crashes",
          "body": "Searching crashes the page.", "repro_steps": "Search for O'Brien",
          "suggested_fix": "Escape the query"}
NOW = datetime(2026, 11, 18, 21, 30, 5, tzinfo=timezone.utc)


# ── fakes ─────────────────────────────────────────────────────────────────

def turn(text="", calls=(), usage=(100, 20, 5), waited=0.0, reasoning=None,
         generation_failed=False, failed_generation=None, api_retries=0):
    """A model_client result. calls: [(name, args_dict_or_None), ...]"""
    tool_calls, message_calls = [], []
    for i, (name, args) in enumerate(calls, start=1):
        raw = json.dumps(args) if args is not None else '{"broken": '
        call_id = f"call_{i}"
        tool_calls.append({"id": call_id, "name": name, "args": args,
                           "args_ok": args is not None, "raw_args": raw})
        message_calls.append({"id": call_id, "type": "function", "function": {
            "name": name, "arguments": raw if args is not None else "{}"}})
    message = {"role": "assistant", "content": text or None}
    if message_calls:
        message["tool_calls"] = message_calls
    return {
        "text": text, "reasoning": reasoning, "tool_calls": tool_calls,
        "message": message,
        "usage": {"input_tokens": usage[0], "output_tokens": usage[1],
                  "reasoning_tokens": usage[2]},
        "finish_reason": "tool_calls" if tool_calls else "stop",
        "generation_failed": generation_failed, "failed_generation": failed_generation,
        "request_params": {"model": "openai/gpt-oss-20b", "temperature": 0.2,
                           "max_output_tokens": 4096, "reasoning_effort": "medium"},
        "api_retries": api_retries, "retry_log": [], "waited_seconds": waited,
        "latency_seconds": 0.1,
    }


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class Script:
    """A fake call_model: plays back replies/exceptions, records what it was sent."""

    def __init__(self, *outcomes, clock=None, step=0.0):
        self.outcomes = list(outcomes)
        self.calls = []
        self.clock, self.step = clock, step

    def __call__(self, messages, tools, settings, **kwargs):
        self.calls.append({"messages": [dict(m) for m in messages], "tools": tools,
                           "settings": settings, **kwargs})
        if self.clock:
            self.clock.now += self.step
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


class FakeRepo:
    def __init__(self, diff=b"diff --git a/x b/x\n"):
        self.diff, self.events = diff, []

    def reset(self, ws):
        self.events.append("reset")

    def capture_diff(self, ws):
        self.events.append("capture_diff")
        return self.diff

    def harness_commit(self):
        return "abc1234"


@pytest.fixture
def ws(tmp_path):
    path = tmp_path / "workspace"
    path.mkdir()
    (path / "app.py").write_text("print('hi')\n")
    return SimpleNamespace(path=str(path), build="v0", app_ref="v0-frozen",
                           app_commit="aaa111", base_commit="bbb222")


@pytest.fixture
def schemas():
    return load_tool_schemas(config.TOOLS_FILE)


@pytest.fixture
def runs(tmp_path):
    return str(tmp_path / "runs")


def go(script, ws, schemas, runs, *, settings=None, repo=None, ticket=None,
       repeat=1, **kwargs):
    repo = repo or FakeRepo()
    meta = runner.run_ticket(
        ticket or TICKET, repeat, settings or SETTINGS, ws, schemas,
        runs_dir=runs, repo_api=repo, call=script, utcnow=lambda: NOW, **kwargs)
    return meta, repo


def folder(runs, meta):
    return os.path.join(runs, meta["run_id"])


def events(runs, meta):
    path = os.path.join(folder(runs, meta), "transcript.jsonl")
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh]


def finish(report="Fixed it."):
    return ("finish", {"report": report})


# ── what the model is sent ────────────────────────────────────────────────

def test_ticket_text_has_no_id_and_omits_empty_sections():
    text = runner.format_ticket(TICKET)
    assert text == ("Ticket: Search crashes\n\nSearching crashes the page.\n\n"
                    "Steps to reproduce:\nSearch for O'Brien\n\n"
                    "Suggested fix:\nEscape the query")
    assert "T-001" not in text

    short = runner.format_ticket({"title": "T", "body": "B", "repro_steps": "  ",
                                  "suggested_fix": ""})
    assert short == "Ticket: T\n\nB"


def test_model_gets_system_prompt_ticket_tools_and_settings(ws, schemas, runs):
    script = Script(turn(calls=[finish()]))
    go(script, ws, schemas, runs)

    sent = script.calls[0]
    assert sent["messages"][0] == {"role": "system", "content": "You are an engineer."}
    assert sent["messages"][1] == {"role": "user", "content": runner.format_ticket(TICKET)}
    assert sent["tools"] is schemas
    assert sent["settings"] is SETTINGS
    assert sent["model_id"] == config.model_info()["model_id"]


# ── a normal run ──────────────────────────────────────────────────────────

def test_finished_run_writes_files_and_counts(ws, schemas, runs):
    script = Script(
        turn(calls=[("read_file", {"path": "app.py"})], usage=(100, 20, 5)),
        turn(calls=[("write_file", {"path": "app.py", "content": "print('fixed')\n"})],
             usage=(150, 30, 8)),
        turn(calls=[finish("Escaped the query.")], usage=(200, 10, 2)),
    )
    meta, _ = go(script, ws, schemas, runs)

    assert meta["status"] == "finished" and meta["stop_reason"] == "finish"
    assert (meta["turns"], meta["tool_calls"], meta["invalid_tool_calls"]) == (3, 3, 0)
    assert (meta["input_tokens"], meta["output_tokens"]) == (450, 60)
    assert meta["reasoning_tokens"] == 15
    with open(os.path.join(ws.path, "app.py")) as fh:          # the real tool ran
        assert fh.read() == "print('fixed')\n"

    d = folder(runs, meta)
    assert sorted(os.listdir(d)) == ["metadata.json", "patch.diff", "report.md",
                                     "transcript.jsonl"]
    assert open(os.path.join(d, "report.md"), encoding="utf-8").read() == "Escaped the query."
    assert open(os.path.join(d, "patch.diff"), "rb").read() == b"diff --git a/x b/x\n"
    assert json.load(open(os.path.join(d, "metadata.json"), encoding="utf-8")) == meta


def test_tool_results_go_back_to_the_model_with_their_call_ids(ws, schemas, runs):
    script = Script(turn(calls=[("read_file", {"path": "app.py"})]),
                    turn(calls=[finish()]))
    go(script, ws, schemas, runs)

    second = script.calls[1]["messages"]
    assert second[2]["role"] == "assistant" and second[2]["tool_calls"][0]["id"] == "call_1"
    assert second[3] == {"role": "tool", "tool_call_id": "call_1",
                         "content": "print('hi')\n"}


def test_metadata_has_every_spec_field(ws, schemas, runs):
    meta, _ = go(Script(turn(calls=[finish()])), ws, schemas, runs, repeat=2)
    spec = {"run_id", "ticket_id", "build", "model", "model_id", "harness",
            "harness_commit", "settings_hash", "repeat", "started_at", "ended_at",
            "status", "turns", "tool_calls", "invalid_tool_calls", "input_tokens",
            "output_tokens"}
    assert spec <= set(meta)
    assert meta["run_id"] == "T-001__r2__20261118T213005Z"
    assert meta["ticket_id"] == "T-001" and meta["build"] == "v0" and meta["repeat"] == 2
    assert meta["harness"] == "harness_gpt" and meta["harness_commit"] == "abc1234"
    assert meta["settings_hash"] == "hash123"
    assert meta["model"] == config.model_info()["label"]
    assert meta["started_at"] == "2026-11-18T21:30:05Z"
    assert (meta["app_ref"], meta["app_commit"], meta["base_commit"]) == (
        "v0-frozen", "aaa111", "bbb222")
    assert meta["request_params"]["reasoning_effort"] == "medium"


def test_two_runs_in_the_same_second_get_different_folders(ws, schemas, runs):
    first, _ = go(Script(turn(calls=[finish()])), ws, schemas, runs)
    second, _ = go(Script(turn(calls=[finish()])), ws, schemas, runs)
    assert first["run_id"] != second["run_id"]
    assert os.path.isdir(folder(runs, first)) and os.path.isdir(folder(runs, second))
    assert re.fullmatch(r"T-001__r1__\d{8}T\d{6}Z", second["run_id"])


def test_workspace_is_reset_before_and_after_and_diff_comes_between(ws, schemas, runs):
    _, repo = go(Script(turn(calls=[finish()])), ws, schemas, runs)
    assert repo.events == ["reset", "capture_diff", "reset"]


# ── the transcript keeps everything, in full ──────────────────────────────

def test_transcript_has_reasoning_raw_args_outputs_and_tool_detail(
        ws, schemas, runs, monkeypatch):
    def fake_run_tool(name, args, work_dir, **kwargs):
        if name == "read_file":
            return ToolResult(output="ERROR: read_file failed: OSError",
                              detail="OSError: [Errno 5] C:\\secret\\path")
        return ToolResult(output="(run ended)", finished=True, report="done")
    monkeypatch.setattr(runner, "run_tool", fake_run_tool)

    script = Script(turn("Let me look.", calls=[("read_file", {"path": "app.py"})],
                         reasoning="I should read the file first."),
                    turn(calls=[finish("done")]))
    meta, _ = go(script, ws, schemas, runs)

    log = events(runs, meta)
    assert [e["type"] for e in log] == [
        "run_start", "system", "user", "model_turn", "tool_result",
        "model_turn", "tool_result", "run_end"]
    assert log[1]["content"] == "You are an engineer."
    first_turn = log[3]
    assert first_turn["text"] == "Let me look."
    assert first_turn["reasoning"] == "I should read the file first."
    assert first_turn["tool_calls"][0]["raw_args"] == '{"path": "app.py"}'
    assert first_turn["usage"] == {"input_tokens": 100, "output_tokens": 20,
                                   "reasoning_tokens": 5}
    assert log[4]["output"] == "ERROR: read_file failed: OSError"
    assert log[4]["detail"] == "OSError: [Errno 5] C:\\secret\\path"   # full, transcript only
    assert log[-1]["status"] == "finished"


def test_transcript_is_written_as_it_happens(ws, schemas, runs):
    """If the process dies mid-run, what already happened is on disk."""
    class Boom(BaseException):
        pass

    script = Script(turn(calls=[("read_file", {"path": "app.py"})]), Boom())
    with pytest.raises(Boom):
        go(script, ws, schemas, runs)

    (run_id,) = os.listdir(runs)
    d = os.path.join(runs, run_id)
    assert os.listdir(d) == ["transcript.jsonl"]            # no metadata.json
    with open(os.path.join(d, "transcript.jsonl"), encoding="utf-8") as fh:
        types = [json.loads(line)["type"] for line in fh]
    assert types[-2:] == ["model_turn", "tool_result"]


# ── invalid tool calls and Groq-rejected calls ────────────────────────────

def test_invalid_tool_call_is_counted_and_the_run_continues(ws, schemas, runs):
    script = Script(turn(calls=[("read_file", None)]), turn(calls=[finish()]))
    meta, _ = go(script, ws, schemas, runs)

    assert meta["status"] == "finished"
    assert (meta["turns"], meta["tool_calls"], meta["invalid_tool_calls"]) == (2, 2, 1)
    result = [e for e in events(runs, meta) if e["type"] == "tool_result"][0]
    assert result["output"] == "ERROR: invalid tool call" and result["invalid"] is True


def test_unknown_tool_counts_as_invalid(ws, schemas, runs):
    script = Script(turn(calls=[("delete_everything", {})]), turn(calls=[finish()]))
    meta, _ = go(script, ws, schemas, runs)
    assert meta["invalid_tool_calls"] == 1


def test_a_call_groq_rejected_is_a_counted_turn_with_an_invalid_call(ws, schemas, runs):
    rejected = turn(calls=[("read_file", None)], generation_failed=True,
                    failed_generation="<function=read_file {broken", usage=(0, 0, 0))
    meta, _ = go(Script(rejected, turn(calls=[finish()])), ws, schemas, runs)

    assert meta["turns"] == 2 and meta["invalid_tool_calls"] == 1
    assert meta["tool_use_failed_turns"] == 1 and meta["status"] == "finished"
    first_turn = [e for e in events(runs, meta) if e["type"] == "model_turn"][0]
    assert first_turn["generation_failed"] is True
    assert first_turn["failed_generation"] == "<function=read_file {broken"


# ── text only replies ─────────────────────────────────────────────────────

def test_text_only_reply_gets_the_fixed_nudge_and_counts_as_a_turn(ws, schemas, runs):
    script = Script(turn("I think the bug is in search."), turn(calls=[finish()]))
    meta, _ = go(script, ws, schemas, runs)

    assert meta["turns"] == 2 and meta["status"] == "finished"
    second_call = script.calls[1]["messages"]
    assert second_call[-1] == {"role": "user", "content": runner.NUDGE}
    assert [e["type"] for e in events(runs, meta)].count("nudge") == 1


# ── finish ────────────────────────────────────────────────────────────────

def test_calls_after_finish_in_the_same_turn_are_not_run(ws, schemas, runs):
    script = Script(turn(calls=[finish("done"),
                                ("write_file", {"path": "late.py", "content": "x"})]))
    meta, _ = go(script, ws, schemas, runs)

    assert meta["status"] == "finished" and meta["tool_calls"] == 1
    assert not os.path.exists(os.path.join(ws.path, "late.py"))
    assert [e["type"] for e in events(runs, meta)].count("skipped_after_finish") == 1


# ── limits ────────────────────────────────────────────────────────────────

def test_max_turns_gives_limit_reached_and_an_empty_report(ws, schemas, runs):
    """If the model ignores BOTH forced wrap-up attempts, the report stays empty."""
    settings = {**SETTINGS, "max_turns": 3}
    script = Script(*[turn(calls=[("list_files", {})]) for _ in range(5)])
    meta, _ = go(script, ws, schemas, runs, settings=settings)

    assert meta["status"] == "limit_reached" and meta["stop_reason"] == "max_turns"
    assert meta["turns"] == 3 and len(script.calls) == 5   # 3 turns + 2 forced wrap-ups
    assert meta["wrap_up"] == "no_report"
    assert open(os.path.join(folder(runs, meta), "report.md")).read() == ""


def test_wrap_up_forces_finish_and_retries_once(ws, schemas, runs):
    """The wrap-up pins the finish tool and retries once; a late finish is saved."""
    settings = {**SETTINGS, "max_turns": 1}
    script = Script(turn(calls=[("list_files", {})]),              # the one real turn
                    turn(calls=[("list_files", {})]),              # ignores wrap-up
                    turn(calls=[finish("## Summary\nLate report.")]))  # retry finishes
    meta, _ = go(script, ws, schemas, runs, settings=settings)

    assert meta["status"] == "limit_reached" and meta["wrap_up"] == "report"
    assert len(script.calls) == 3                 # 1 turn + 2 forced wrap-up attempts
    assert script.calls[1]["tool_choice"] == {"type": "function",
                                              "function": {"name": "finish"}}
    assert open(os.path.join(folder(runs, meta), "report.md")).read() == \
        "## Summary\nLate report."


# ── wrap-up: one last request for the report when a limit is hit ─────────

def test_limit_asks_once_for_the_report_and_saves_it(ws, schemas, runs):
    settings = {**SETTINGS, "max_turns": 2}
    script = Script(turn(calls=[("list_files", {})]), turn(calls=[("list_files", {})]),
                    turn(calls=[finish("## Summary\nPartial.")], usage=(500, 40, 10)))
    meta, _ = go(script, ws, schemas, runs, settings=settings)

    assert meta["status"] == "limit_reached" and meta["stop_reason"] == "max_turns"
    assert meta["turns"] == 2                                  # wrap-up is not a turn
    assert meta["wrap_up"] == "report"
    assert meta["input_tokens"] == 100 + 100 + 500             # but its tokens count
    assert open(os.path.join(folder(runs, meta), "report.md")).read() == "## Summary\nPartial."
    asked = script.calls[2]["messages"][-1]
    assert asked == {"role": "user", "content": runner.WRAP_UP}
    types = [e["type"] for e in events(runs, meta)]
    assert "wrap_up" in types and "wrap_up_reply" in types


def test_wrap_up_never_runs_other_tools(ws, schemas, runs):
    settings = {**SETTINGS, "max_turns": 1}
    script = Script(turn(calls=[("list_files", {})]),
                    turn(calls=[("write_file", {"path": "app.py", "content": "changed"}),
                                finish("done")]))
    meta, repo = go(script, ws, schemas, runs, settings=settings)

    assert open(os.path.join(ws.path, "app.py")).read() == "print('hi')\n"   # not written
    assert meta["wrap_up"] == "report" and meta["status"] == "limit_reached"
    assert meta["tool_calls"] == 1                             # only the real turn's call
    not_run = [e for e in events(runs, meta) if e["type"] == "wrap_up_not_run"]
    assert not_run and not_run[0]["tool_call_ids"] == ["call_1"]


def test_wrap_up_api_error_keeps_limit_reached(ws, schemas, runs):
    settings = {**SETTINGS, "max_turns": 1}
    failure = ApiError("gave up", kind="retries_exhausted", status=500)
    meta, _ = go(Script(turn(calls=[("list_files", {})]), failure), ws, schemas, runs,
                 settings=settings)
    assert meta["status"] == "limit_reached" and meta["wrap_up"] == "api_error"


def test_wrap_up_daily_limit_saves_the_run_then_stops(ws, schemas, runs):
    settings = {**SETTINGS, "max_turns": 1}
    limit = DailyLimitError("tokens per day (TPD) used up", kind="daily_limit", status=429)
    with pytest.raises(DailyLimitError):
        go(Script(turn(calls=[("list_files", {})]), limit), ws, schemas, runs,
           settings=settings)
    [run_dir] = os.listdir(runs)
    meta = json.load(open(os.path.join(runs, run_dir, "metadata.json")))
    assert meta["status"] == "limit_reached" and meta["wrap_up"] == "api_error"


def test_time_limit_also_gets_a_wrap_up(ws, schemas, runs):
    clock = Clock()
    script = Script(turn(calls=[("list_files", {})]), turn(calls=[("list_files", {})]),
                    turn(calls=[finish("out of time")]), clock=clock, step=400)
    meta, _ = go(script, ws, schemas, runs, clock=clock)
    assert meta["stop_reason"] == "max_seconds" and meta["wrap_up"] == "report"


def test_finished_runs_need_no_wrap_up(ws, schemas, runs):
    script = Script(turn(calls=[finish()]))
    meta, _ = go(script, ws, schemas, runs)
    assert meta["wrap_up"] is None and len(script.calls) == 1


def test_finishing_on_the_last_allowed_turn_counts_as_finished(ws, schemas, runs):
    settings = {**SETTINGS, "max_turns": 2}
    script = Script(turn(calls=[("list_files", {})]), turn(calls=[finish()]))
    meta, _ = go(script, ws, schemas, runs, settings=settings)
    assert meta["status"] == "finished"


def test_max_seconds_gives_limit_reached(ws, schemas, runs):
    clock = Clock()
    script = Script(*[turn(calls=[("list_files", {})]) for _ in range(5)],
                    clock=clock, step=400)        # every model call takes 400 s
    meta, _ = go(script, ws, schemas, runs, clock=clock)

    assert meta["status"] == "limit_reached" and meta["stop_reason"] == "max_seconds"
    assert meta["turns"] == 2                     # 400 s < 600 s, then 800 s >= 600 s


def test_time_spent_waiting_on_rate_limits_does_not_count(ws, schemas, runs):
    clock = Clock()
    script = Script(turn(calls=[("list_files", {})], waited=400),
                    turn(calls=[("list_files", {})], waited=400),
                    turn(calls=[finish()], waited=400),
                    clock=clock, step=400)        # all of each call was waiting
    meta, _ = go(script, ws, schemas, runs, clock=clock)

    assert meta["status"] == "finished" and meta["turns"] == 3
    assert meta["waited_seconds"] == 1200


# ── failures ──────────────────────────────────────────────────────────────

def test_api_failure_is_api_error_with_no_invented_reply(ws, schemas, runs):
    failure = ApiError("gave up after 4 attempts: HTTP 500: down", kind="retries_exhausted",
                       status=500, waited_seconds=14,
                       retry_log=[{"attempt": 1, "status": 500, "error": "HTTP 500",
                                   "wait_seconds": 2}])
    script = Script(turn(calls=[("list_files", {})]), failure)
    meta, repo = go(script, ws, schemas, runs)

    assert meta["status"] == "api_error" and meta["stop_reason"] == "retries_exhausted"
    assert "gave up" in meta["error"] and meta["waited_seconds"] == 14
    assert meta["turns"] == 1                       # the failed call is not a turn
    log = events(runs, meta)
    api_error = [e for e in log if e["type"] == "api_error"][0]
    assert api_error["fatal"] is False and api_error["retry_log"][0]["status"] == 500
    assert log[-1]["type"] == "run_end"
    assert repo.events == ["reset", "capture_diff", "reset"]        # still cleaned up
    assert os.path.exists(os.path.join(folder(runs, meta), "metadata.json"))


def test_daily_limit_saves_the_run_then_stops_the_session(ws, schemas, runs):
    limit = DailyLimitError("tokens per day (TPD) used up", kind="daily_limit", status=429)
    with pytest.raises(DailyLimitError):
        go(Script(limit), ws, schemas, runs)

    (run_id,) = os.listdir(runs)
    d = os.path.join(runs, run_id)
    meta = json.load(open(os.path.join(d, "metadata.json"), encoding="utf-8"))
    assert meta["status"] == "api_error" and meta["stop_reason"] == "daily_limit"
    types = [json.loads(line) for line in open(os.path.join(d, "transcript.jsonl"),
                                               encoding="utf-8")]
    assert [e for e in types if e["type"] == "api_error"][0]["fatal"] is True


def test_a_bug_in_the_harness_is_harness_error_and_does_not_stop_the_session(
        ws, schemas, runs):
    meta, _ = go(Script(RuntimeError("oops")), ws, schemas, runs)

    assert meta["status"] == "harness_error" and meta["stop_reason"] == "run"
    assert "RuntimeError: oops" in meta["error"]
    error = [e for e in events(runs, meta) if e["type"] == "harness_error"][0]
    assert "Traceback" in error["traceback"]


def test_a_failing_diff_capture_is_harness_error_even_after_a_good_run(
        ws, schemas, runs):
    class BrokenRepo(FakeRepo):
        def capture_diff(self, ws):
            raise OSError("git went away")

    meta, _ = go(Script(turn(calls=[finish()])), ws, schemas, runs, repo=BrokenRepo())
    assert meta["status"] == "harness_error" and meta["stop_reason"] == "capture_diff"
    assert open(os.path.join(folder(runs, meta), "patch.diff"), "rb").read() == b""

def test_a_rejected_call_sends_its_reason_and_is_never_run(ws, schemas, runs):
    rejected = turn(calls=[("write_file", None)], generation_failed=True,
                    failed_generation='{"name":"write_file","arguments":{"path":"app.py"}}')
    rejected["tool_calls"][0]["error"] = "missing argument 'content' (write_file takes: path, content)"
    script = Script(rejected, turn(calls=[finish()]))
    meta, _ = go(script, ws, schemas, runs)

    told = script.calls[1]["messages"][-1]
    assert told["role"] == "tool"
    assert told["content"] == ("ERROR: invalid tool call (missing argument 'content' "
                               "(write_file takes: path, content))")
    assert meta["invalid_tool_calls"] == 1 and meta["status"] == "finished"
    assert open(os.path.join(ws.path, "app.py")).read() == "print('hi')\n"   # not touched