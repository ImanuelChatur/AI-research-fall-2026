"""
runner.py — the agent loop. THIS IS THE HEART OF THE ENGINE.

Plain-English version of what this file does, for ONE ticket:
  1. Put the code copy back to a clean starting point (so old edits don't linger).
  2. Hand the ticket to the AI model, and tell it which tools it can use.
  3. Let the model work in a loop: it asks to read or edit files, we do what it
     asks and hand the result back, over and over, until it says "DONE".
  4. Save what it changed (the diff), a full log of its steps, and a tidy
     one-line summary record.

The same loop runs for both models. You (Qwen) and your teammate (gpt-oss)
share this exact file.
"""

import json
import time
from engine import config, repo
from engine.model_client import call_model
from engine import config as _config
from engine.tools import load_tool_schemas, run_tool
TOOL_SCHEMAS = load_tool_schemas(_config.TOOLS_FILE)

# This is the instruction we give the model at the very start of every ticket.
# It tells the model who it's pretending to be and how to behave.
SYSTEM_PROMPT = (
    "You are a software engineer resolving a ticket in a code repository. "
    "Investigate the code using the tools, then make the change the ticket asks for. "
    "Only edit files when you are confident. If you cannot complete the ticket with the "
    "information available, say so plainly instead of guessing. "
    "When you are finished, reply with a short summary of exactly what you changed and why, "
    "and begin that final message with the word DONE."
)
# Note: we treat "a message that starts with DONE" as the model's way of saying
# it has finished. This works the same across different models.


def run_ticket(ticket):
    """
    Run ONE ticket from start to finish.
    `ticket` is a dict like: {"id": "...", "description": "...", "baseline": "..."}.
    Returns a small results record (dict) and also writes a full log to disk.
    """
    # Friendly name of whichever model is active right now (Qwen or gpt-oss).
    model_label = config.MODELS[config.ACTIVE]["label"]
    # Which clean state to reset to. "HEAD" = the latest commit of the site repo.
    baseline = ticket.get("baseline", "HEAD")

    # STEP 1: clean slate — undo any leftover edits from a previous run.
    baseline_rev = repo.reset_clean(baseline)

    # STEP 2: start the conversation. First the system instruction, then the ticket.
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": _format_ticket(ticket)},
    ]

    step_log = []           # we record every single step here, for the log file
    final_message = ""      # the model's closing summary
    stop_reason = "max_steps"   # how the loop ended (updated below)

    # STEP 3: the loop. Each pass = one turn from the model.
    # We cap it at MAX_STEPS so a confused model can't loop forever.
    for step in range(config.MAX_STEPS):
        # Ask the model what it wants to do next.
        reply = _call_with_retries(messages, step_log)
        # Keep the model's turn in the conversation history so it remembers.
        messages.append(reply["message"])

        # CASE A: the model sent text but did NOT ask to use a tool.
        # That usually means it's either finished or just thinking out loud.
        if not reply["tool_calls"]:
            final_message = reply["text"]
            step_log.append({"step": step, "type": "message", "text": final_message})
            # Did it signal it's done?
            if final_message.strip().upper().startswith("DONE"):
                stop_reason = "done"
                break
            # It talked but didn't act or finish — give it one gentle nudge.
            messages.append({
                "role": "user",
                "content": "If the ticket is resolved, reply starting with DONE. "
                           "Otherwise continue using the tools.",
            })
            continue   # go to the next loop pass

        # CASE B: the model asked to use one or more tools. Run each one.
        for tc in reply["tool_calls"]:
            # If the model's request was garbled (bad JSON), don't crash —
            # tell it to try again with proper formatting.
            if not tc["args_ok"]:
                result = (f"Error: your arguments were not valid JSON. "
                          f"Call {tc['name']} again with valid JSON.")
            else:
                # Actually run the tool (read_file / write_file / list_files)
                # on the code copy, and get back a text result.
                result = run_tool(tc["name"], tc["args"], config.REPO_DIR).output


            # Write this tool use into the step log.
            step_log.append({
                "step": step, "type": "tool_call", "tool": tc["name"],
                "args": tc["args"], "args_ok": tc["args_ok"],
                "result_preview": result[:500],   # first 500 chars, to keep logs small
            })
            # Hand the tool's result back to the model so it can continue.
            messages.append({
                "role": "tool",
                "tool_call_id": tc["id"],
                "content": result,
            })

    # STEP 4: the model is done (or hit the cap). Capture what it changed.
    diff = repo.get_diff()   # the exact lines of code the model added/removed

    # Build the tidy one-record summary of this run.
    record = {
        "ticket_id": ticket["id"],
        "model": model_label,
        "baseline": baseline,
        "baseline_rev": baseline_rev,
        "stop_reason": stop_reason,        # "done" or "max_steps"
        "steps_used": len(step_log),
        "diff": diff,                      # what changed
        "made_change": bool(diff.strip()), # True if it edited anything at all
        "model_final_message": final_message,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }

    # Save the full step-by-step log to its own file.
    _write_log(ticket["id"], model_label, step_log)
    # Reset once more so we leave the repo clean for the next run / next person.
    repo.reset_clean(baseline)
    return record


# ── small helper functions ────────────────────────────────────────────────

def _format_ticket(ticket):
    """Turn the ticket dict into the plain text we send the model."""
    lines = [f"TICKET {ticket['id']}"]
    if ticket.get("title"):
        lines.append(f"Title: {ticket['title']}")
    lines.append("")                    # blank line
    lines.append(ticket["description"]) # the actual ask
    return "\n".join(lines)


def _call_with_retries(messages, step_log):
    """
    Call the model, but if the network/API hiccups (e.g. a rate limit),
    wait a moment and try again a couple of times instead of crashing.
    """
    last_err = None
    for attempt in range(config.MAX_TOOLCALL_RETRIES + 1):
        try:
            return call_model(messages, TOOL_SCHEMAS)   # the real call
        except Exception as e:          # something went wrong talking to Groq
            last_err = e
            step_log.append({"type": "api_error", "attempt": attempt, "error": str(e)})
            time.sleep(2 * (attempt + 1))   # wait longer each retry
    # If all retries failed, return an empty "assistant" turn so the loop
    # ends gracefully for this ticket instead of blowing up the whole run.
    return {"text": f"(model call failed: {last_err})", "tool_calls": [],
            "message": {"role": "assistant", "content": "(model call failed)"}}


def _write_log(ticket_id, model_label, step_log):
    """Save every step of this run to logs/<ticket>_<model>.jsonl (one JSON per line)."""
    import os
    os.makedirs(config.LOGS_DIR, exist_ok=True)
    safe_model = model_label.replace("/", "_")   # no slashes in filenames
    path = os.path.join(config.LOGS_DIR, f"{ticket_id}_{safe_model}.jsonl")
    with open(path, "w", encoding="utf-8") as fh:
        for entry in step_log:
            fh.write(json.dumps(entry) + "\n")
