"""Tests for engine/model_client.py. No network: the API is faked with real SDK types."""

import json
from types import SimpleNamespace

import openai
import pytest
from openai.types.chat import ChatCompletion

try:                      # openai 3.x uses httpx2; older versions use httpx
    import httpx2 as httpx
except ImportError:
    import httpx

from engine import model_client
from engine.model_client import (
    ApiError, AuthError, DailyLimitError, StopSession, call_model,
)

SETTINGS = {"temperature": 0.2, "max_output_tokens": 4096, "api_retries": 3}
MESSAGES = [{"role": "user", "content": "hi"}]
TOOLS = [{"type": "function", "function": {"name": "read_file", "parameters": {}}}]
URL = "https://api.groq.com/openai/v1/chat/completions"


# ── fakes ─────────────────────────────────────────────────────────────────

def completion(content="Hello", tool_calls=None, reasoning=None, usage="default",
               finish_reason="stop"):
    message = {"role": "assistant", "content": content}
    if tool_calls is not None:
        message["tool_calls"] = tool_calls
    if reasoning is not None:
        message["reasoning"] = reasoning        # Groq adds this as an extra field
    if usage == "default":
        usage = {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120,
                 "completion_tokens_details": {"reasoning_tokens": 12}}
    data = {"id": "chatcmpl-1", "object": "chat.completion", "created": 0,
            "model": "openai/gpt-oss-20b",
            "choices": [{"index": 0, "finish_reason": finish_reason,
                         "message": message}]}
    if usage is not None:
        data["usage"] = usage
    return ChatCompletion.model_validate(data)


def tool_call(name="read_file", arguments='{"path": "a.py"}', call_id="call_1"):
    return {"id": call_id, "type": "function",
            "function": {"name": name, "arguments": arguments}}


def status_error(cls, status, message="boom", headers=None, body=None):
    request = httpx.Request("POST", URL)
    response = httpx.Response(status, headers=headers or {}, request=request)
    return cls(message, response=response, body=body)


def connection_error():
    return openai.APIConnectionError(request=httpx.Request("POST", URL))


class FakeClient:
    """Plays back a list of outcomes: a response to return or an exception to raise."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class Sleeps:
    def __init__(self):
        self.waits = []

    def __call__(self, seconds):
        self.waits.append(seconds)


def run(client, **kwargs):
    sleeps = kwargs.pop("sleep", None) or Sleeps()
    kwargs.setdefault("settings", SETTINGS)
    result = call_model(MESSAGES, TOOLS, client=client, model_id="openai/gpt-oss-20b",
                        sleep=sleeps, **kwargs)
    return result, sleeps


# ── a normal reply ────────────────────────────────────────────────────────

def test_text_reply_and_request_settings():
    client = FakeClient(completion("All done"))
    result, _ = run(client)

    assert result["text"] == "All done"
    assert result["tool_calls"] == []
    assert result["message"] == {"role": "assistant", "content": "All done"}
    assert result["generation_failed"] is False

    sent = client.calls[0]
    assert sent["model"] == "openai/gpt-oss-20b"
    assert sent["temperature"] == 0.2
    assert sent["max_completion_tokens"] == 4096
    assert sent["extra_body"] == {"reasoning_effort": "medium"}   # pinned default
    assert sent["tools"] == TOOLS and sent["messages"] == MESSAGES


def test_request_params_recorded_for_metadata_and_overridable():
    client = FakeClient(completion())
    result, _ = run(client, extra_params={"reasoning_effort": "high"})
    assert client.calls[0]["extra_body"] == {"reasoning_effort": "high"}
    assert result["request_params"] == {
        "model": "openai/gpt-oss-20b", "temperature": 0.2,
        "max_output_tokens": 4096, "reasoning_effort": "high"}


def test_usage_with_reasoning_tokens():
    result, _ = run(FakeClient(completion()))
    assert result["usage"] == {"input_tokens": 100, "output_tokens": 20,
                               "reasoning_tokens": 12}


def test_usage_without_details_or_usage_block():
    plain = {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7}
    result, _ = run(FakeClient(completion(usage=plain)))
    assert result["usage"] == {"input_tokens": 5, "output_tokens": 2,
                               "reasoning_tokens": None}

    result, _ = run(FakeClient(completion(usage=None)))
    assert result["usage"] == {"input_tokens": 0, "output_tokens": 0,
                               "reasoning_tokens": None}


def test_reasoning_is_captured_but_not_sent_back_by_default():
    result, _ = run(FakeClient(completion(reasoning="I should read the file first")))
    assert result["reasoning"] == "I should read the file first"
    assert "reasoning" not in result["message"]


def test_reasoning_can_be_sent_back_when_asked():
    result, _ = run(FakeClient(completion(reasoning="thinking")), send_reasoning=True)
    assert result["message"]["reasoning"] == "thinking"


def test_no_reasoning_gives_none():
    result, _ = run(FakeClient(completion()))
    assert result["reasoning"] is None


# ── tool calls ────────────────────────────────────────────────────────────

def test_tool_call_parsed_and_history_message_is_a_plain_dict():
    reply = completion(content=None, tool_calls=[tool_call()],
                       finish_reason="tool_calls")
    result, _ = run(FakeClient(reply))

    assert result["text"] == ""
    assert result["tool_calls"] == [{
        "id": "call_1", "name": "read_file", "args": {"path": "a.py"},
        "args_ok": True, "raw_args": '{"path": "a.py"}'}]
    assert result["message"] == {
        "role": "assistant", "content": None,
        "tool_calls": [{"id": "call_1", "type": "function",
                        "function": {"name": "read_file",
                                     "arguments": '{"path": "a.py"}'}}]}
    json.dumps(result["message"])      # plain data: the transcript can store it


def test_invalid_json_arguments_are_flagged():
    reply = completion(content=None, tool_calls=[tool_call(arguments='{"path": ')])
    result, _ = run(FakeClient(reply))

    call = result["tool_calls"][0]
    assert call["args_ok"] is False
    assert call["args"] is None                    # run_tool takes None for invalid
    assert call["raw_args"] == '{"path": '         # kept in full for the transcript
    # the broken text is not replayed to the API
    assert result["message"]["tool_calls"][0]["function"]["arguments"] == "{}"


def test_arguments_that_are_not_an_object_are_invalid():
    reply = completion(content=None, tool_calls=[tool_call(arguments="[1, 2]")])
    result, _ = run(FakeClient(reply))
    assert result["tool_calls"][0]["args_ok"] is False


def test_empty_arguments_mean_no_arguments():
    reply = completion(content=None, tool_calls=[tool_call("list_files", "")])
    result, _ = run(FakeClient(reply))
    call = result["tool_calls"][0]
    assert call["args_ok"] is True and call["args"] == {}


def test_several_tool_calls_in_one_turn():
    reply = completion(content=None, tool_calls=[
        tool_call("read_file", '{"path": "a.py"}', "call_1"),
        tool_call("search", '{"pattern": "x"}', "call_2")])
    result, _ = run(FakeClient(reply))
    assert [c["id"] for c in result["tool_calls"]] == ["call_1", "call_2"]
    assert len(result["message"]["tool_calls"]) == 2


# ── Groq rejecting a malformed tool call (the model's mistake) ────────────

@pytest.mark.parametrize("wrapped", [False, True])
def test_tool_use_failed_becomes_an_invalid_tool_call_turn(wrapped):
    inner = {"message": "Failed to call a function.", "type": "invalid_request_error",
             "code": "tool_use_failed",
             "failed_generation": '<function=read_file {"path": "a.py"</function>'}
    body = {"error": inner} if wrapped else inner
    client = FakeClient(status_error(openai.BadRequestError, 400, body=body))
    result, sleeps = run(client)

    assert len(client.calls) == 1 and sleeps.waits == []      # not retried
    assert result["generation_failed"] is True
    assert result["finish_reason"] == "tool_use_failed"
    assert result["failed_generation"] == inner["failed_generation"]
    call = result["tool_calls"][0]
    assert call["name"] == "read_file"
    assert call["args_ok"] is False and call["args"] is None
    assert call["raw_args"] == inner["failed_generation"]
    assert result["message"]["tool_calls"][0]["id"] == call["id"]


def test_tool_use_failed_with_unreadable_output_still_returns_a_call():
    body = {"code": "tool_use_failed", "failed_generation": "???"}
    result, _ = run(FakeClient(status_error(openai.BadRequestError, 400, body=body)))
    assert result["tool_calls"][0]["name"] == "invalid_tool_call"


# ── errors that stop things ───────────────────────────────────────────────

DAILY = ("Error code: 429 - Rate limit reached for model `openai/gpt-oss-20b` on "
         "tokens per day (TPD): Limit 200000, Used 199990, Requested 1200.")


def test_daily_limit_stops_the_session_without_retrying():
    client = FakeClient(status_error(openai.RateLimitError, 429, DAILY))
    with pytest.raises(DailyLimitError) as info:
        run(client)
    assert isinstance(info.value, StopSession)
    assert len(client.calls) == 1
    assert info.value.kind == "daily_limit" and info.value.status == 429
    assert "tokens per day" in str(info.value)


@pytest.mark.parametrize("text", [
    "on requests per day (RPD): Limit 1000", "tokens per day (TPD)", "(RPD) used up"])
def test_daily_limit_wordings(text):
    assert model_client.is_daily_limit(text)


def test_per_minute_wording_is_not_a_daily_limit():
    assert not model_client.is_daily_limit("on tokens per minute (TPM): Limit 8000")


@pytest.mark.parametrize("cls,status", [(openai.AuthenticationError, 401),
                                        (openai.PermissionDeniedError, 403)])
def test_auth_errors_stop_the_session(cls, status):
    client = FakeClient(status_error(cls, status, "bad key"))
    with pytest.raises(AuthError) as info:
        run(client)
    assert isinstance(info.value, StopSession) and len(client.calls) == 1


def test_missing_api_key_stops_the_session(monkeypatch):
    monkeypatch.setattr(model_client, "_client", None)
    monkeypatch.setattr(model_client.config, "API_KEY", None)
    with pytest.raises(AuthError):
        call_model(MESSAGES, TOOLS, SETTINGS, model_id="m")


# ── errors that fail one run ──────────────────────────────────────────────

def test_request_too_large_is_not_retried():
    client = FakeClient(status_error(openai.APIStatusError, 413, "too large"))
    with pytest.raises(ApiError) as info:
        run(client)
    assert info.value.kind == "request_too_large"
    assert not isinstance(info.value, StopSession)
    assert len(client.calls) == 1


def test_other_client_errors_are_not_retried():
    client = FakeClient(status_error(openai.BadRequestError, 400, "bad",
                                     body={"message": "messages must not be empty"}))
    with pytest.raises(ApiError) as info:
        run(client)
    assert info.value.kind == "bad_request" and len(client.calls) == 1


def test_spend_block_stops_the_session():
    body = {"message": "Your organization has been blocked. Please check your billing."}
    client = FakeClient(status_error(openai.BadRequestError, 400, "blocked", body=body))
    with pytest.raises(StopSession) as info:
        run(client)
    assert info.value.kind == "spend_block" and len(client.calls) == 1


def test_spend_block_wording_is_not_an_ordinary_bad_request():
    assert model_client.is_spend_block("your spend limit has been reached")
    assert model_client.is_spend_block("billing: payment required")
    assert not model_client.is_spend_block("messages must not be empty")
    assert not model_client.is_spend_block("on tokens per minute (TPM): Limit 8000")


def test_retries_exhausted_raises_api_error_with_full_history():
    errors = [status_error(openai.InternalServerError, 500, f"down {i}")
              for i in range(4)]
    client = FakeClient(*errors)
    with pytest.raises(ApiError) as info:
        run(client)                      # api_retries = 3 -> 1 try + 3 retries
    err = info.value
    assert len(client.calls) == 4
    assert err.kind == "retries_exhausted" and err.status == 500
    assert [e["attempt"] for e in err.retry_log] == [1, 2, 3, 4]
    assert err.retry_log[-1]["wait_seconds"] is None      # the final failure
    assert err.waited_seconds == 2 + 4 + 8


def test_api_retries_setting_is_the_real_number():
    client = FakeClient(*[status_error(openai.InternalServerError, 500)
                          for _ in range(2)])
    with pytest.raises(ApiError):
        run(client, settings={**SETTINGS, "api_retries": 1})
    assert len(client.calls) == 2


def test_empty_choices_is_an_api_error():
    empty = ChatCompletion.model_validate(
        {"id": "x", "object": "chat.completion", "created": 0,
         "model": "m", "choices": []})
    with pytest.raises(ApiError) as info:
        run(FakeClient(empty))
    assert info.value.kind == "empty_response"


# ── retrying ──────────────────────────────────────────────────────────────

def test_per_minute_rate_limit_waits_for_retry_after_then_succeeds():
    limit = status_error(openai.RateLimitError, 429,
                         "Rate limit reached ... on tokens per minute (TPM)",
                         headers={"retry-after": "3"})
    client = FakeClient(limit, completion("ok"))
    result, sleeps = run(client)

    assert result["text"] == "ok"
    assert sleeps.waits == [3.0]
    assert result["api_retries"] == 1 and result["waited_seconds"] == 3.0
    assert result["retry_log"][0]["status"] == 429
    assert "tokens per minute" in result["retry_log"][0]["error"]


def test_retry_after_is_capped():
    limit = status_error(openai.RateLimitError, 429, "tokens per minute (TPM)",
                         headers={"retry-after": "100000"})
    _, sleeps = run(FakeClient(limit, completion()))
    assert sleeps.waits == [model_client.MAX_RETRY_WAIT]


def test_server_error_backs_off_then_succeeds():
    client = FakeClient(status_error(openai.InternalServerError, 503),
                        status_error(openai.InternalServerError, 502),
                        completion("recovered"))
    result, sleeps = run(client)
    assert result["text"] == "recovered"
    assert sleeps.waits == [2, 4]
    assert result["api_retries"] == 2


def test_connection_errors_and_timeouts_are_retried():
    timeout = openai.APITimeoutError(request=httpx.Request("POST", URL))
    client = FakeClient(connection_error(), timeout, completion("back"))
    result, sleeps = run(client)
    assert result["text"] == "back" and len(sleeps.waits) == 2
    assert result["retry_log"][0]["status"] is None


def test_clean_call_has_no_retries():
    result, sleeps = run(FakeClient(completion()))
    assert result["api_retries"] == 0 and result["retry_log"] == []
    assert result["waited_seconds"] == 0.0 and sleeps.waits == []


# ── the real client's setup ───────────────────────────────────────────────

def test_sdk_retries_are_switched_off(monkeypatch):
    seen = {}

    class FakeOpenAI:
        def __init__(self, **kwargs):
            seen.update(kwargs)

    monkeypatch.setattr(model_client, "_client", None)
    monkeypatch.setattr(model_client, "OpenAI", FakeOpenAI)
    monkeypatch.setattr(model_client.config, "API_KEY", "test-key")
    model_client._get_client()
    assert seen["max_retries"] == 0
    assert seen["api_key"] == "test-key"
    monkeypatch.setattr(model_client, "_client", None)   # don't leak the fake

def test_parsing_failed_also_becomes_an_invalid_tool_call_turn():
    body = {"message": "Parsing failed. The model generated output that could not be parsed.",
            "type": "invalid_request_error", "failed_generation": "<|channel|>commentary to=read_file ..."}
    result = model_client._failed_tool_call_turn(body, {"temperature": 0.2, "max_output_tokens": 4096},
                                                 "openai/gpt-oss-20b", {}, [], 0.0)
    assert result["generation_failed"] and len(result["tool_calls"]) == 1
    assert result["tool_calls"][0]["args"] is None


# ── a rejected call tells the model exactly what was wrong ────────────────

def test_rejected_call_carries_a_specific_reason():
    body = {"code": "tool_use_failed",
            "failed_generation": '{"name": "search", "arguments": {"path":"tests","query":"advanced"}}'}
    result = model_client._failed_tool_call_turn(body, {"temperature": 0.2, "max_output_tokens": 4096},
                                                 "openai/gpt-oss-20b", {}, [], 0.0)
    call = result["tool_calls"][0]
    assert call["name"] == "search" and call["args"] is None and call["args_ok"] is False
    assert call["error"] == ("missing argument 'pattern'; unexpected argument 'query' "
                             "(search takes: pattern, path)")


def test_rejected_call_with_unreadable_output_gets_a_generic_reason():
    for failed in ("???", '<function=read_file {"path": "a.py"</function>', ""):
        body = {"code": "tool_use_failed", "failed_generation": failed}
        call = model_client._failed_tool_call_turn(body, {"temperature": 0.2, "max_output_tokens": 4096},
                                                   "openai/gpt-oss-20b", {}, [], 0.0)["tool_calls"][0]
        assert "could not be parsed" in call["error"]