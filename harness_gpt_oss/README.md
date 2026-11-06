# harness/ — the AI engine

This is the harness piece of the eval repo. It takes a ticket, runs it through
a model (Qwen or gpt-oss via Groq), lets the model read and edit a **copy** of
the vulnerable site, and saves the diff + a report. The original site is never
touched — the copy is git-reset to clean before every run.

Outputs feed the other folders: `scoring/` applies the diffs and labels them,
`guardrail/` reviews them. Raw output goes to the repo's `runs/` folder.

## Who runs what
- **Keoif:** `export MODEL=qwen`   (also owns this shared harness)
- **Teammate:** `export MODEL=gpt_oss`
That env var is the only per-person difference.

## Setup (from inside harness/)
```bash
pip install -r requirements.txt
export GROQ_API_KEY="your_groq_key"     # free Groq account; never commit this
export REPO_DIR="../site_repo"          # where the vulnerable site is cloned
```

## Week-1 go/no-go (do this first)
```bash
export MODEL=qwen
python test_toolcall.py
```
`GO` → clear to build. `NO-GO`/`PARTIAL` → tell Keoif.

## Run
```bash
python run.py
```
Reads tickets from `../tickets/`, writes results to `../runs/`.

## How paths work
`config.py` finds the repo root automatically (two levels up), so it uses the
repo's shared `tickets/`, `runs/`, and `ground_truth/` folders — not local
copies. The only thing you set by hand is `REPO_DIR` (the cloned site).

## Files
| File | Purpose |
|---|---|
| `engine/config.py` | all settings + where the shared folders are |
| `engine/model_client.py` | `call_model()` — talks to Groq |
| `engine/tools.py` | the model's file tools (locked to the copy) |
| `engine/repo.py` | git reset to clean + capture the diff |
| `engine/runner.py` | the agent loop (the heart) |
| `run.py` | run all tickets through the active model |
| `test_toolcall.py` | week-1 go/no-go check |
