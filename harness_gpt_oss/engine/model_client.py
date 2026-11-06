"""
model_client.py — the ONE function that talks to an AI model.

In plain terms: this takes the conversation so far + the list of tools, sends
it to the model through Groq, and hands back the model's reply in a tidy shape.

Because Groq speaks the same "language" as OpenAI's library, the exact same
code works for BOTH Qwen and gpt-oss. To switch models you change a setting
(the MODEL env var), never this file.
"""

import json
from openai import OpenAI

from engine import config

# Set up the connection to Groq once, when this file first loads.
# api_key = your Groq key (from an env var); base_url = points the OpenAI
# library at Groq instead of OpenAI.
_client = OpenAI(api_key=config.API_KEY, base_url=config.BASE_URL)


def call_model(messages, tools):
    """
    Send the conversation + tool list to whichever model is active.

    Returns a dict:
      {
        "text":       the model's text reply (often empty when it uses a tool),
        "tool_calls": a list of tools it asked to use (cleaned up for us),
        "raw":        the original reply object (we add this back to history),
      }
    """
    # The actual API call to the model.
    resp = _client.chat.completions.create(
        model=config.MODELS[config.ACTIVE]["model_id"],  # "qwen/..." or "openai/..."
        messages=messages,     # the conversation so far
        tools=tools,           # the tools the model is allowed to use
        temperature=config.TEMPERATURE,  # 0 = steadier, more repeatable answers
    )
    # The model's reply lives here.
    msg = resp.choices[0].message

    # A model can ask to use several tools at once. Clean each one up.
    tool_calls = []
    for tc in (msg.tool_calls or []):      # (msg.tool_calls is None if it used none)
        raw_args = tc.function.arguments or "{}"   # the arguments, as raw text
        try:
            # The arguments arrive as a text string of JSON. Turn it into a
            # real Python dict. Models SOMETIMES send broken JSON here...
            args = json.loads(raw_args)
            args_ok = True
        except json.JSONDecodeError:
            # ...so if it's broken, we don't crash — we flag it, and the main
            # loop will ask the model to try again.
            args = {}
            args_ok = False
        tool_calls.append({
            "id": tc.id,              # an id linking the call to its result
            "name": tc.function.name, # which tool, e.g. "read_file"
            "args": args,             # the arguments as a dict
            "args_ok": args_ok,       # was the JSON valid?
            "raw_args": raw_args,     # keep the original text just in case
        })

    return {"text": msg.content or "", "tool_calls": tool_calls, "raw": msg}
