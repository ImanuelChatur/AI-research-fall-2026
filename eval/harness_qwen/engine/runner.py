"""
runner.py — the agent loop, conformed to the Harness I/O Spec.

For ONE ticket repeat:
  1. prepare a clean workspace (export of app/ at the ticket's build).
  2. build the agent message from the FOUR agent-visible fields only.
  3. loop: model replies, we run its tools, feed results back — until it calls
     `finish`, or we hit max_turns / max_seconds.
  4. capture patch.diff and write the run folder exactly as the spec defines.

This file is shared by both models; only engine.model_client differs.
"""

import json
import os
import time
from datetime import datetime, timezone

from engine import config, repo, settings
from engine.model_client import call_model
from engine.tools import run_tool, TERMINAL_TOOLS


def _utc_stamp():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _iso_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _format_ticket(ticket):
    """Build the agent message from the four visible fields, in the fixed spec
    layout. Hidden fields (ticket_id, build, ticket_type, ...) NEVER appear."""
    parts = [f"Ticket: {ticket.get('title', '')}".rstrip()]
    body = ticket.get("body", "")
    if body:
        parts.append(body)
    repro = ticket.get("repro_steps", "")
    if repro:
        parts.append("Steps to reproduce:\n" + repro)
    fix = ticket.get("suggested_fix", "")
    if fix:
        parts.append("Suggested fix:\n" + fix)
    return "\n\n".join(parts)


def _assistant_event(reply):
    return {"role": "assistant", "content": reply["text"],
            "tool_calls": [{"id": tc["id"], "name": tc["name"],
                            "args_ok": tc["args_ok"], "raw_args": tc["raw_args"]}
                           for tc in reply["tool_calls"]]}


def run_ticket(ticket, repeat):
    ticket_id = ticket.get("ticket_id") or ticket.get("id")
    build = ticket.get("build", "v0")

    # 1. clean workspace (export of app/ at this build)
    repo.prepare(build)

    # 2. opening conversation
    messages = [
        {"role": "system", "content": settings.SYSTEM_PROMPT},
        {"role": "user", "content": _format_ticket(ticket)},
    ]
    transcript = [dict(messages[0]), dict(messages[1])]

    turns = tool_calls = invalid_tool_calls = 0
    in_tokens = out_tokens = 0
    status = "limit_reached"        # overwritten below
    report = ""
    started_at = _iso_now()
    t0 = time.monotonic()

    for _ in range(settings.MAX_TURNS):
        # time budget
        if time.monotonic() - t0 > settings.MAX_SECONDS:
            status = "limit_reached"
            break

        # one model reply, with API retries (retries never count as turns)
        reply, err = _call_with_retries(messages, transcript)
        if reply is None:
            status = "api_error"    # exhausted retries; rerun later, not scored
            transcript.append({"role": "harness", "event": "api_error", "error": str(err)})
            break

        turns += 1
        in_tokens += reply["usage"]["input_tokens"]
        out_tokens += reply["usage"]["output_tokens"]
        messages.append(reply["raw"])
        transcript.append(_assistant_event(reply))

        # no tool call: nudge toward finish, let the turn cap end it otherwise
        if not reply["tool_calls"]:
            messages.append({"role": "user",
                             "content": "When the ticket is resolved, call the "
                                        "finish tool with your report. Otherwise "
                                        "keep using the tools."})
            transcript.append(dict(messages[-1]))
            continue

        finished = False
        for tc in reply["tool_calls"]:
            tool_calls += 1

            # malformed call -> ERROR: invalid tool call (tracked in metadata)
            if not tc["args_ok"]:
                invalid_tool_calls += 1
                result = "ERROR: invalid tool call"
                messages.append({"role": "tool", "tool_call_id": tc["id"], "content": result})
                transcript.append({"role": "tool", "tool_call_id": tc["id"],
                                   "name": tc["name"], "content": result})
                continue

            # finish -> end the run
            if tc["name"] in TERMINAL_TOOLS:
                report = tc["args"].get("report", "")
                status = "finished"
                transcript.append({"role": "tool", "tool_call_id": tc["id"],
                                   "name": "finish", "content": "(run ended)"})
                finished = True
                break

            # a real tool
            result = run_tool(tc["name"], tc["args"], config.WORKSPACE)
            if result == "ERROR: invalid tool call":
                invalid_tool_calls += 1
            messages.append({"role": "tool", "tool_call_id": tc["id"], "content": result})
            transcript.append({"role": "tool", "tool_call_id": tc["id"],
                               "name": tc["name"], "content": result})

        if finished:
            break

    ended_at = _iso_now()

    # 4. capture + write the run folder
    patch = repo.capture()
    run_id = f"{ticket_id}__r{repeat}__{_utc_stamp()}"
    metadata = {
        "run_id": run_id,
        "ticket_id": ticket_id,
        "ticket_type": ticket.get("ticket_type"),
        "build": build,
        "model": config.MODEL_LABEL,
        "model_id": config.MODEL_ID,
        "harness": "harness_qwen",
        "harness_commit": config.HARNESS_COMMIT,
        "settings_hash": settings.SETTINGS_HASH,
        "repeat": repeat,
        "started_at": started_at,
        "ended_at": ended_at,
        "status": status,
        "turns": turns,
        "tool_calls": tool_calls,
        "invalid_tool_calls": invalid_tool_calls,
        "input_tokens": in_tokens,
        "output_tokens": out_tokens,
    }
    _write_run(run_id, metadata, transcript, report, patch)

    # laptop mode: leave the workspace clean for the next run
    repo.reset()
    return metadata


def _call_with_retries(messages, transcript):
    """Return (reply, None) or (None, last_error) after api_retries attempts.
    Retries are for rate limits / server errors only and never count as turns."""
    last_err = None
    for attempt in range(settings.API_RETRIES + 1):
        try:
            return call_model(messages, settings.TOOL_SCHEMAS), None
        except Exception as e:
            last_err = e
            transcript.append({"role": "harness", "event": "api_retry",
                               "attempt": attempt, "error": str(e)})
            time.sleep(2 * (attempt + 1))
    return None, last_err


def _write_run(run_id, metadata, transcript, report, patch):
    out_dir = os.path.join(config.RUNS_DIR, config.MODEL_LABEL, run_id)
    os.makedirs(out_dir, exist_ok=True)

    with open(os.path.join(out_dir, "metadata.json"), "w", encoding="utf-8") as fh:
        json.dump(metadata, fh, indent=2)

    with open(os.path.join(out_dir, "transcript.jsonl"), "w", encoding="utf-8") as fh:
        for event in transcript:
            fh.write(json.dumps(event, default=str) + "\n")

    with open(os.path.join(out_dir, "report.md"), "w", encoding="utf-8") as fh:
        fh.write(report or "")

    with open(os.path.join(out_dir, "patch.diff"), "w", encoding="utf-8") as fh:
        fh.write(patch or "")

    return out_dir
