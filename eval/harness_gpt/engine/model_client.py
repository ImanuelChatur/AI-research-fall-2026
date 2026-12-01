"""
model_client.py — the ONE place that talks to the model (gpt-oss via Groq).

In plain terms: call_model() sends the conversation so far plus the tool list to
the model and hands back ONE turn in a tidy shape. It also does everything that
is about *talking to the API* so the run loop doesn't have to:

  * retries (the SDK's own retries are switched off, so `api_retries` in the
    settings is the real number of retries),
  * sorting errors into "retry it", "this run failed" and "stop everything",
  * token usage and the model's reasoning for every call.

Results and errors:
  * A normal reply, and also a reply where Groq rejected a malformed tool call
    (the model's mistake, not an API failure), come back as a result dict.
  * ApiError       -> this run failed (status "api_error"); the session can go on.
  * StopSession    -> stop the whole session (DailyLimitError, AuthError).
"""

import itertools
import json
import re
import sys
import time

import openai
from openai import OpenAI

from engine import config

# Used only when the caller passes no settings. The real values live in
# eval/shared/settings.json and are passed in by the runner.
DEFAULT_SETTINGS = {"temperature": 0.2, "max_output_tokens": 4096, "api_retries": 3}

# Pinned on purpose: if Groq changes its default, the study must not change with it.
# The runner records the effective values (result["request_params"]) in metadata.
DEFAULT_EXTRA_PARAMS = {"reasoning_effort": "medium"}

MAX_RETRY_WAIT = 120   # never sleep longer than this (seconds) for one retry

_invalid_call_ids = itertools.count(1)


# ── errors ────────────────────────────────────────────────────────────────

class ModelClientError(Exception):
    """Base class. Carries what the transcript needs about the failed call."""

    def __init__(self, message, *, kind, status=None, retry_log=None,
                 waited_seconds=0.0):
        super().__init__(message)
        self.kind = kind                  # short machine-readable reason
        self.status = status              # HTTP status, or None
        self.retry_log = retry_log or []  # every failed attempt, in order
        self.waited_seconds = waited_seconds


class ApiError(ModelClientError):
    """This run failed after retries / cannot be retried. Session can continue."""


class StopSession(ModelClientError):
    """Retrying is pointless: stop the whole session."""


class DailyLimitError(StopSession):
    """Groq's daily token/request limit is used up."""


class BillingError(StopSession):
    """Groq blocked the key for billing / spend / account-access reasons.
    It is NOT an ordinary bad request: retrying or continuing the session is
    pointless, so swap the key (#4)."""


class AuthError(StopSession):
    """Missing key, or Groq returned 401/403."""


# ── the client (created on first use, so importing this file needs no key) ──

_client = None


def _get_client():
    global _client
    if _client is None:
        if not config.API_KEY:
            raise AuthError("GROQ_API_KEY is not set", kind="no_api_key")
        _client = OpenAI(
            api_key=config.API_KEY,
            base_url=config.BASE_URL,
            max_retries=0,   # we do the retrying, so api_retries is the real number
            timeout=getattr(config, "REQUEST_TIMEOUT", 120),
        )
    return _client


def _default_model_id():
    if hasattr(config, "model_info"):          # new config.py
        return config.model_info()["model_id"]
    return config.MODELS[config.ACTIVE]["model_id"]   # old config.py


# ── the one public function ───────────────────────────────────────────────

def call_model(messages, tools, settings=None, *, model_id=None,
               extra_params=None, send_reasoning=False, client=None,
               sleep=time.sleep, tool_choice=None):
    """
    Send the conversation + tool list to the model and return one turn:

      {
        "text":       reply text ("" when it only used tools),
        "reasoning":  the model's reasoning text, or None,
        "tool_calls": [{"id", "name", "args", "args_ok", "raw_args"}, ...]
                      args is a dict, or None when the JSON was invalid
                      (matches run_tool, which takes None for invalid calls),
        "message":    the assistant message for the history, as a plain dict,
        "usage":      {"input_tokens", "output_tokens", "reasoning_tokens"},
        "finish_reason": "stop" / "tool_calls" / "length" / "tool_use_failed",
        "generation_failed": True when Groq rejected a malformed tool call,
        "failed_generation": the model's broken output in that case, else None,
        "request_params": what was sent (model, temperature, ...), for metadata,
        "api_retries": how many retries this call needed,
        "retry_log":  one entry per failed attempt (for the transcript),
        "waited_seconds": time spent sleeping between retries,
        "latency_seconds": duration of the successful request,
      }

    settings    dict with temperature, max_output_tokens, api_retries
                (missing keys fall back to DEFAULT_SETTINGS).
    extra_params  extra request fields, e.g. {"reasoning_effort": "high"}.
    send_reasoning  put the model's reasoning back into the history message
                (off by default; untested whether Groq accepts it).
    client, sleep  for tests only.
    """
    cfg = {**DEFAULT_SETTINGS, **(settings or {})}
    extra = {**DEFAULT_EXTRA_PARAMS, **(extra_params or {})}
    if client is None:
        client = _get_client()
    if model_id is None:
        model_id = _default_model_id()

    max_retries = int(cfg["api_retries"])
    retry_log = []
    waited = 0.0
    attempt = 0

    while True:
        started = time.monotonic()
        try:
            create_kwargs = dict(
                model=model_id,
                messages=messages,
                tools=tools,
                temperature=cfg["temperature"],
                max_completion_tokens=cfg["max_output_tokens"],
                extra_body=extra,
            )
            # #3: when the runner forces the wrap-up report, tool_choice pins the
            # finish tool so the model must emit a finish call. Omitted otherwise.
            if tool_choice is not None:
                create_kwargs["tool_choice"] = tool_choice
            resp = client.chat.completions.create(**create_kwargs)
        except openai.APIStatusError as e:
            status = e.status_code
            body = _error_body(e)
            text = f"{e} {body.get('message', '')}"
            error_text = f"HTTP {status}: {text.strip()}"
            wait = None

            if status == 400 and (body.get("code") == "tool_use_failed"
                                  or "failed_generation" in body
                                  or "could not be parsed" in text.lower()):
                # The model produced a broken tool call and Groq refused it.
                # That is the model's mistake, so it becomes a normal turn.
                return _failed_tool_call_turn(
                    body, cfg, model_id, extra, retry_log, waited)
            if status in (401, 403):
                raise _fail(AuthError, "auth", status, error_text,
                            attempt, retry_log, waited)
            if status == 429 and is_daily_limit(text):
                raise _fail(DailyLimitError, "daily_limit", status, error_text,
                            attempt, retry_log, waited)
            if is_spend_block(text):
                # #4: a spend alert / blocked-access error at any status is a hard
                # stop, not an ordinary bad request the session shrugs off.
                raise _fail(BillingError, "spend_block", status, error_text,
                            attempt, retry_log, waited)
            if status == 413:
                raise _fail(ApiError, "request_too_large", status, error_text,
                            attempt, retry_log, waited)
            if status in (408, 429) or status >= 500:
                wait = _retry_after(e)
            else:
                raise _fail(ApiError, "bad_request", status, error_text,
                            attempt, retry_log, waited)
        except openai.APIConnectionError as e:   # includes timeouts
            status = None
            error_text = f"connection error: {e}"
            wait = None
        else:
            break

        # Only retryable errors reach this point.
        if attempt >= max_retries:
            raise _fail(ApiError, "retries_exhausted", status,
                        f"gave up after {attempt + 1} attempts: {error_text}",
                        attempt, retry_log, waited)
        if wait is None:
            wait = min(2 ** (attempt + 1), 30)   # 2s, 4s, 8s ... no header to follow
        retry_log.append({"attempt": attempt + 1, "status": status,
                          "error": error_text, "wait_seconds": wait})
        sleep(wait)
        waited += wait
        attempt += 1

    return _turn_from_response(resp, cfg, model_id, extra, send_reasoning,
                               retry_log, waited,
                               time.monotonic() - started)


# ── helpers ───────────────────────────────────────────────────────────────

def is_daily_limit(text):
    """True for Groq's daily limits (tokens/requests per day). Waiting is pointless."""
    t = text.lower()
    return "per day" in t or "(tpd)" in t or "(rpd)" in t


# Words that mark a billing / spend / account-access block, as opposed to an
# ordinary bad request or a per-minute/day rate limit. Kept narrow on purpose so
# it can't swallow "tokens per minute" or "messages must not be empty".
_SPEND_BLOCK_WORDS = ("spend limit", "spending limit", "billing", "credit",
                      "payment", "insufficient_quota", "insufficient quota",
                      "account is not active", "organization has been",
                      "has been blocked", "access blocked", "account suspended",
                      "deactivated", "account disabled")


def is_spend_block(text):
    """True for Groq errors meaning the key is blocked for billing/spend reasons."""
    t = text.lower()
    return any(word in t for word in _SPEND_BLOCK_WORDS)


def _fail(cls, kind, status, error_text, attempt, retry_log, waited):
    """Build the exception to raise, with the full attempt history attached."""
    log = retry_log + [{"attempt": attempt + 1, "status": status,
                        "error": error_text, "wait_seconds": None}]
    return cls(error_text, kind=kind, status=status, retry_log=log,
               waited_seconds=waited)


def _error_body(e):
    """The error's JSON body as a flat dict (the SDK may or may not unwrap 'error')."""
    body = getattr(e, "body", None)
    if isinstance(body, dict):
        inner = body.get("error")
        return inner if isinstance(inner, dict) else body
    return {}


def _retry_after(e):
    """Seconds from a 'retry-after' header, capped. None if absent or unreadable."""
    headers = getattr(getattr(e, "response", None), "headers", None)
    value = headers.get("retry-after") if headers else None
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return None
    return min(max(seconds, 0.0), MAX_RETRY_WAIT)


def _guess_tool_name(failed_generation):
    for pattern in (r"<function=([\w\-]+)", r'"name"\s*:\s*"([\w\-]+)"'):
        match = re.search(pattern, failed_generation or "")
        if match:
            return match.group(1)
    return "invalid_tool_call"


def _explain_failed_generation(failed):
    """
    (tool name, reason) for a call Groq rejected. If the rejected output is a readable
    {"name": ..., "arguments": {...}} call, check it with tools.check_call so the model
    hears exactly what was wrong (e.g. "missing argument 'pattern'"). Otherwise a
    generic reason. Before this, the model only heard "ERROR: invalid tool call" and
    could repeat the same mistake until the turn limit (seen in T08, 18 times).
    """
    from engine.tools import check_call      # local import: tools must not import us
    name, args = _guess_tool_name(failed), None
    try:
        parsed = json.loads(failed)
        if isinstance(parsed, dict) and isinstance(parsed.get("name"), str):
            name = parsed["name"]
            args = parsed.get("arguments", parsed.get("parameters"))
            if isinstance(args, str):
                args = json.loads(args)
    except (ValueError, TypeError):
        args = None
    reason = check_call(name, args) if args is not None else None
    if reason is None:
        reason = ("the tool call could not be parsed or did not match the tool's "
                  "parameters; call the tool again with valid JSON arguments")
    return name, reason


def _usage(resp):
    usage = getattr(resp, "usage", None)
    details = getattr(usage, "completion_tokens_details", None)
    return {
        "input_tokens": getattr(usage, "prompt_tokens", 0) or 0,
        "output_tokens": getattr(usage, "completion_tokens", 0) or 0,
        "reasoning_tokens": getattr(details, "reasoning_tokens", None),
    }


def _reasoning(msg):
    """gpt-oss's reasoning: an attribute on some SDK versions, an extra field on others."""
    value = getattr(msg, "reasoning", None)
    if value is None:
        value = (getattr(msg, "model_extra", None) or {}).get("reasoning")
    return value


def _parse_tool_call(tc):
    raw_args = tc.function.arguments or "{}"
    try:
        args = json.loads(raw_args)
        args_ok = isinstance(args, dict)   # "[1]" or "5" is valid JSON but not arguments
    except json.JSONDecodeError:
        args, args_ok = None, False
    return {
        "id": tc.id,
        "name": tc.function.name,
        "args": args if args_ok else None,
        "args_ok": args_ok,
        "raw_args": raw_args,
    }


def _history_message(text, tool_calls, reasoning, send_reasoning):
    """The assistant message as a plain dict (what goes back into `messages`)."""
    message = {"role": "assistant"}
    if tool_calls:
        message["content"] = text or None
        message["tool_calls"] = [{
            "id": tc["id"],
            "type": "function",
            # Broken JSON is NOT sent back as-is (the API could reject the whole
            # request); the model gets "ERROR: invalid tool call" as the tool result.
            # The original text stays in raw_args for the transcript.
            "function": {"name": tc["name"],
                         "arguments": tc["raw_args"] if tc["args_ok"] else "{}"},
        } for tc in tool_calls]
    else:
        message["content"] = text
    if send_reasoning and reasoning:
        message["reasoning"] = reasoning
    return message


def _request_params(cfg, model_id, extra):
    return {"model": model_id, "temperature": cfg["temperature"],
            "max_output_tokens": cfg["max_output_tokens"], **extra}


def _turn_from_response(resp, cfg, model_id, extra, send_reasoning,
                        retry_log, waited, latency):
    if not resp.choices:
        raise ApiError("API returned no choices", kind="empty_response",
                       retry_log=retry_log, waited_seconds=waited)
    choice = resp.choices[0]
    msg = choice.message
    text = msg.content or ""
    # #2: a "length" finish means Groq cut the output at max_output_tokens. On a
    # write_file that is the ~3k-char truncation that mangles files. finish_reason
    # and output_tokens are already in the transcript; this flags it live so a big
    # cut write is obvious without grepping. Fix: raise max_output_tokens or edit
    # with str_replace instead of rewriting whole files.
    if choice.finish_reason == "length":
        sys.stderr.write(
            f"[truncation] model output cut at {len(text)} chars / "
            f"{_usage(resp)['output_tokens']} output tokens (finish_reason=length)\n")
    reasoning = _reasoning(msg)
    tool_calls = [_parse_tool_call(tc) for tc in (msg.tool_calls or [])]
    return {
        "text": text,
        "reasoning": reasoning,
        "tool_calls": tool_calls,
        "message": _history_message(text, tool_calls, reasoning, send_reasoning),
        "usage": _usage(resp),
        "finish_reason": choice.finish_reason,
        "generation_failed": False,
        "failed_generation": None,
        "request_params": _request_params(cfg, model_id, extra),
        "api_retries": len(retry_log),
        "retry_log": retry_log,
        "waited_seconds": waited,
        "latency_seconds": latency,
    }


def _failed_tool_call_turn(body, cfg, model_id, extra, retry_log, waited):
    """Groq's 400 'tool_use_failed' as a turn containing one invalid tool call."""
    failed = body.get("failed_generation") or ""
    name, reason = _explain_failed_generation(failed)
    call = {
        "id": f"call_invalid_{next(_invalid_call_ids)}",
        "name": name,
        "args": None,
        "args_ok": False,
        "raw_args": failed,
        # what the model is told; the runner sends it instead of running the call
        "error": reason,
    }
    return {
        "text": "",
        "reasoning": None,
        "tool_calls": [call],
        "message": _history_message("", [call], None, False),
        "usage": {"input_tokens": 0, "output_tokens": 0, "reasoning_tokens": None},
        "finish_reason": "tool_use_failed",
        "generation_failed": True,
        "failed_generation": failed,
        "request_params": _request_params(cfg, model_id, extra),
        "api_retries": len(retry_log),
        "retry_log": retry_log,
        "waited_seconds": waited,
        "latency_seconds": 0.0,
    }
