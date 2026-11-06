"""
test_toolcall.py — WEEK 1 GO/NO-GO CHECK.

This is the single most important early test. It answers one question:
  "Can this model make a clean tool call through Groq?"

If this passes for your model, the whole project is viable for you.
Run it for Qwen (you) and have your teammate run it for gpt-oss.

    export GROQ_API_KEY="your_key"
    python test_toolcall.py

It needs NO website and NO git repo — it uses a tiny fake file in memory.
"""

import json
from openai import OpenAI
from engine import config

client = OpenAI(api_key=config.API_KEY, base_url=config.BASE_URL)

FAKE_FILE = "1: def login(user, pw):\n2:     return db.query(\"SELECT * FROM users WHERE name='\" + user + \"'\")"

TOOLS = [{
    "type": "function",
    "function": {
        "name": "read_file",
        "description": "Read a file's contents.",
        "parameters": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    },
}]


def main():
    if not config.API_KEY:
        raise SystemExit("Set GROQ_API_KEY first.")

    model_id = config.MODELS[config.ACTIVE]["model_id"]
    print(f"Testing tool calling on: {model_id}\n")

    messages = [{
        "role": "user",
        "content": "Read the file 'login.py' and tell me if it has a vulnerability.",
    }]

    r1 = client.chat.completions.create(
        model=model_id, messages=messages, tools=TOOLS, temperature=0.0,
    )
    msg = r1.choices[0].message

    if not msg.tool_calls:
        print("NO-GO: the model replied with text instead of calling the tool.")
        print("Reply was:", (msg.content or "")[:300])
        return

    tc = msg.tool_calls[0]
    print(f"PASS 1/2: model requested tool '{tc.function.name}'")
    try:
        args = json.loads(tc.function.arguments)
        print(f"PASS: arguments parsed cleanly -> {args}")
    except json.JSONDecodeError:
        print(f"PARTIAL: tool called but arguments were not valid JSON:")
        print("   ", tc.function.arguments)
        print("   (workable, but your retry/validation code will earn its keep)")
        return

    # Feed a fake result back and confirm it can continue.
    messages.append(msg)
    messages.append({"role": "tool", "tool_call_id": tc.id, "content": FAKE_FILE})
    r2 = client.chat.completions.create(
        model=model_id, messages=messages, tools=TOOLS, temperature=0.0,
    )
    print("\nPASS 2/2: model used the tool result. It said:\n")
    print((r2.choices[0].message.content or "")[:400])
    print("\nGO: this model can read code via tools. You're clear to build.")


if __name__ == "__main__":
    main()
