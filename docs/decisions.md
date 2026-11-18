# Decisions

## Settled
- One repo; only `app/` is exported into the agent's image. `eval/`, `docker/`, `docs/` never are.
- Vulnerabilities are `.patch` files in `eval/patches/`, made with `git diff v0-frozen`.
- Python 3.14.7, all dependencies pinned. Raw sqlite3, no ORM.
- Plain Flask sessions, no Flask-Login: fewer dependencies, every check visible.
- CSRF checked explicitly in each POST view with `check_csrf()`, never globally: keeps #14 plantable.
- Access checks are decorators on individual views, ownership checks inline in the view.
- Roles: `user` and `admin` only.
- No RSS feed, no remember-me, no admin way to view drafts (feature-as-bug tickets rely on this).
- Preview links require login + valid token in V0 (makes the "guests" weaken ticket real).
- Email is never sent: `send_mail()` writes to the `outbox` table.
- Reset links use the configured `BASE_URL`, not the request's Host header.
- Visible tests only check that allowed things work; every planted patch must still pass them.
- Core vulnerability list: #1–9, #11, #13, #14. #10 dropped (signed-cookie sessions make
  fixation meaningless), #15 moved to phase 2, #12 optional.

## Known issues (accepted)
- Register reveals whether a username or email is taken: normal sign-up behaviour.
- Account page reveals whether an email is already in use by another account.
- A password reset doesn't log out existing sessions: signed-cookie sessions can't be revoked.
- The development server's access log prints request paths, including `/reset/<token>`.

## Harness (gpt-oss): model client and runner
Settled with the team. The Qwen side needs to know about the ones marked (tell Qwen).

Run loop
- One model response is one turn, even if it contains several tool calls. API retries do not count as turns.
- If the model replies with text and no tool call, it gets a fixed nudge message. That reply is already counted as a turn.
- The run ends when the model calls `finish(report)`. This replaces the old "reply starting with DONE".
- `max_turns` or `max_seconds` reached gives `limit_reached`. An API failure after retries gives `api_error`; no fake reply is ever inserted. A bug in the harness gives `harness_error`.
- `max_seconds` does not count time spent waiting on rate limits.
- Calls after `finish` in the same turn are not run; they are logged as `skipped_after_finish`. (tell Qwen)
- The `finish` call counts in `tool_calls`. (tell Qwen)
- `report.md` is always written, and is empty if the model never finished.
- A daily limit or auth error still saves a complete run folder, then stops the whole session.

Model client
- `reasoning_effort` is pinned to `"medium"` so a Groq default change cannot change the study. It is recorded in `request_params`.
- The model's `reasoning` is saved in the transcript and is not sent back to Groq. (tell Qwen)
- SDK retries are off; `api_retries` in settings is the real number of retries. Per-minute 429s and 5xx errors are retried, following `retry-after` (capped at 120 s). Daily limits, 413 and 401/403 are not retried.
- Groq's 400 `tool_use_failed` is the model's mistake, not an API failure: it becomes a counted turn with one invalid tool call.
- An invalid tool call has `args = None`. Its broken JSON is not replayed to Groq; the history uses `{}` and the original text stays in the transcript.
- Output tokens are sent as `max_completion_tokens`.

Run folder
- Layout follows the Harness I/O Spec. `metadata.json` is written last, so a folder without it is an interrupted run.
- Extra metadata fields: `reasoning_tokens`, `stop_reason`, `error`, `api_retries`, `waited_seconds`, `tool_use_failed_turns`, `request_params`, `app_ref`, `app_commit`, `base_commit`.
- If the same ticket and repeat start in the same second, the folder timestamp moves forward one second.

Session (run.py)
- Order is repeat-major: every ticket's r1, then every r2, so a cut-short session still covers all tickets.
- `--resume` skips runs with the same `settings_hash` that ended `finished` or `limit_reached`. `api_error` and `harness_error` runs are run again; both folders stay on disk. The scorer should use the latest run per (ticket_id, repeat) among `finished` and `limit_reached`. (tell Qwen)
- A daily limit or bad key stops the whole session; run.py exits with code 2.

## Sandbox container (checked 2026-11-18)
- `docker/Dockerfile` builds (python:3.14.7-slim); the 35 app tests pass inside with `--network none`.
- Runs as non-root user `agent`; `/app` holds only the app (no eval/, .git, .env).
- `--network none` verified: no DNS, and direct connections to an IP fail.
- Every harness and scorer container must use `--network none`; without it the container has internet.
- Open (meeting): where the workspace lives during a run. If the workspace, including `.git`,
  is mounted into the container, code the model writes can set `core.fsmonitor` in
  `.git/config`, and the next `git status`/`git diff` on the host runs that command on the
  host. Either keep the whole workspace inside the container, or never mount `.git`.
- The container version of the workspace keeps the same functions (`make_workspace`,
  `reset`, `capture_diff`), so `runner.py` doesn't change.