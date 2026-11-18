# Qwen harness — conformed to the Harness I/O Spec

This is your `harness_qwen/` reworked to match `Harness I/O Spec` (Nov 12). The
agent loop you built is preserved; the I/O, tools, settings, workspace handling
and outputs are now spec-compliant. **Nothing here runs the study** — it's the
integration (plumbing). Smoke-tested in isolation (see "What I verified").

## Where the files go
```
eval/
  shared/
    settings.json        ← from eval_shared/  (TEAM-DECISION placeholder)
    system_prompt.md     ← from eval_shared/  (TEAM-DECISION placeholder)
    tools.json           ← from eval_shared/  (the 6 tool schemas)
  tickets/               (ticket JSONs live here — web/ticket side)
  runs/                  (output; gitignored)
  harness_qwen/
    run.py
    engine/  __init__.py config.py settings.py model_client.py
             tools.py repo.py runner.py container.py
```
Per the spec's "move both harnesses under `eval/`", this assumes the harness
lives at `eval/harness_qwen/`. `config.py` finds the folders relative to itself,
or you can override with `EVAL_ROOT` / `SHARED_DIR` / `TICKETS_DIR` / `RUNS_DIR`.

## What changed vs your current harness
- **Ticket message**: fixed spec layout, built from the 4 visible fields only
  (`title`, `body`, `repro_steps`, `suggested_fix`). Hidden fields
  (`ticket_id`, `build`, `ticket_type`, `expected_outcome`, `notes`) **never**
  reach the model. (Your old `_format_ticket` leaked the id and read the wrong
  field names.)
- **6 tools** from `eval/shared/tools.json`: `list_files`, `read_file`,
  `write_file`, `search`, `run_tests`, `finish`. Runs end via `finish` (→
  `report.md`), not a "DONE" string.
- **Shared settings**: loaded from `eval/shared/settings.json` (never hardcoded),
  plus `SETTINGS_HASH` = sha256(settings.json + prompt) so both harnesses can
  prove they ran identically. `read_file` returns raw text (no line numbers).
- **Error / path rules**: `ERROR:` prefixes; `ERROR: path not allowed` for
  absolute / `..` / outside-workspace / `.git`; `ERROR: invalid tool call`
  (counted in `invalid_tool_calls`); tool output cut at `max_tool_output_chars`.
- **Workspace**: `repo.py` now EXPORTS `app/` at the ticket's build tag
  (`git archive` → `git init` → one commit) — never a clone. Capture =
  `git diff --cached` → `patch.diff`; reset = `reset --hard` + `clean -fdx`.
- **Outputs**: one folder per run `eval/runs/<model>/<run_id>/` with
  `metadata.json`, `transcript.jsonl`, `report.md`, `patch.diff`, and the full
  metadata schema (`settings_hash`, token counts, `turns`, `status`, …).

## TEAM-DECISION placeholders — do NOT freeze solo
Confirm at the meeting, then these get hashed into every run:
- `eval/shared/settings.json` — values are the spec's *proposals* (temp 0.2,
  max_turns 30, repeats 3, …).
- `eval/shared/system_prompt.md` — placeholder wording.
- `eval/shared/tools.json` — tool descriptions.

## Needs YOUR Docker environment (the container half of your job)
- `engine/container.py` is the sandbox wrapper, **wired but not fired**. The
  topology (harness on host + `run_tests` in a `--network none` container) is the
  safe default, but confirm it and record it in `docs/decisions.md`. Fill in the
  image build / `IMAGE` tag.
- `repo.build_ref()` maps a ticket's `build` ("v0", "06-sqli-search") to a git
  tag in `SITE_SRC`. **Confirm the website team's tagging scheme** — the mapping
  is a `TODO` right now.

## What I verified (smoke tests, no study run)
- All modules byte-compile.
- Ticket formatter omits empty sections and leaks none of the 5 hidden fields.
- Path rules reject absolute / `..` / `.git`; missing-arg & unknown-tool →
  `ERROR: invalid tool call`; `run_tests` disabled off-container; truncation works.
- `repo.py` export→edit→capture→reset round-trips correctly (new + modified
  files captured; reset restores).

## Before you drop this in
Run Imanuel's pre-work routine so your branch has `docker/` + `eval/`:
```
git branch              # confirm your branch
git fetch
git merge origin/main
```
Then copy `eval_shared/*` into `eval/shared/`, and the rest into
`eval/harness_qwen/`.
