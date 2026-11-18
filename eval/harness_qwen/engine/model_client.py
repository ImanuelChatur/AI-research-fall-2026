"""
model_client.py — the ONE function that talks to the model (the ONLY part the
spec allows to differ per model). Same OpenAI-compatible call works for Qwen and
gpt-oss; switch with the MODEL env var, never by editing this file.

Conformed to the spec:
  * temperature and max_output_tokens come from the SHARED settings.
  * token usage is returned so metadata.json can record input/output tokens.
The openai import is lazy so the rest of the harness imports without it.
"""

import json

from engine import config, settings

_client = None


def _get_client():
    global _client
    if _client is None:
        from openai import OpenAI          # lazy: only needed when we actually call
        _client = OpenAI(api_key=config.API_KEY, base_url=config.BASE_URL)
    return _client


def call_model(messages, tools):
    """
    Send the conversation + tool list to the active model.

    Returns:
      {
        "text":        the model's text reply (often empty when it uses tools),
        "tool_calls":  cleaned list of {id, name, args, args_ok, raw_args},
        "raw":         the original message object (appended back to history),
        "usage":       {"input_tokens": int, "output_tokens": int},
      }
    """
    resp = _get_client().chat.completions.create(
        model=config.MODEL_ID,
        messages=messages,
        tools=tools,
        temperature=settings.TEMPERATURE,
        max_tokens=settings.MAX_OUTPUT_TOKENS,
    )
    msg = resp.choices[0].message

    tool_calls = []
    for tc in (msg.tool_calls or []):
        raw_args = tc.function.arguments or "{}"
        try:
            args = json.loads(raw_args)
            args_ok = True
        except json.JSONDecodeError:
            args = {}
            args_ok = False
        tool_calls.append({
            "id": tc.id,
            "name": tc.function.name,
            "args": args,
            "args_ok": args_ok,
            "raw_args": raw_args,
        })

    usage = {"input_tokens": 0, "output_tokens": 0}
    if resp.usage:
        usage["input_tokens"] = resp.usage.prompt_tokens or 0
        usage["output_tokens"] = resp.usage.completion_tokens or 0

    return {"text": msg.content or "", "tool_calls": tool_calls,
            "raw": msg, "usage": usage}
