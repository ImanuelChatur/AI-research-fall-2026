"""
config.py — paths, model identity, and the Groq connection.

Run settings (temperature, turns, repeats, ...) now live in the SHARED file
eval/shared/settings.json and are read via engine.settings — NOT here — so both
harnesses are provably identical. This file only holds things that are allowed
to differ per person: which model, where the folders are, the API key.

Pick your model with the MODEL env var (so nobody edits this file):
    you:       export MODEL=qwen
    teammate:  export MODEL=gpt_oss
"""

import os

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# ── Locate the eval repo folders ────────────────────────────────────────────
# This file sits at  eval/harness_qwen/engine/config.py
_HERE = os.path.dirname(os.path.abspath(__file__))     # eval/harness_qwen/engine
_HARNESS_DIR = os.path.dirname(_HERE)                   # eval/harness_qwen
EVAL_ROOT = os.environ.get("EVAL_ROOT", os.path.dirname(_HARNESS_DIR))  # eval/

TICKETS_DIR = os.environ.get("TICKETS_DIR", os.path.join(EVAL_ROOT, "tickets"))
RUNS_DIR = os.environ.get("RUNS_DIR", os.path.join(EVAL_ROOT, "runs"))
SHARED_DIR = os.environ.get("SHARED_DIR", os.path.join(EVAL_ROOT, "shared"))
GROUND_TRUTH_DIR = os.path.join(EVAL_ROOT, "ground_truth")

# ── The agent's workspace ───────────────────────────────────────────────────
# NOT a clone of our repo. It is an EXPORT of app/ at the ticket's build tag:
#   git archive <tag> app/  ->  WORKSPACE  ->  git init  ->  one commit
# repo.py builds this. SITE_SRC is the website repo we export app/ from.
SITE_SRC = os.environ.get("SITE_SRC", os.path.join(EVAL_ROOT, "site_src"))
WORKSPACE = os.environ.get("WORKSPACE", os.path.join(EVAL_ROOT, ".workspace"))

# ── Which model THIS person runs ────────────────────────────────────────────
ACTIVE = os.environ.get("MODEL", "qwen")
MODELS = {
    "qwen":    {"label": "qwen",    "model_id": "qwen/qwen3.8-27b"},
    "gpt_oss": {"label": "gpt_oss", "model_id": "openai/gpt-oss-20b"},
}
MODEL_LABEL = MODELS[ACTIVE]["label"]
MODEL_ID = MODELS[ACTIVE]["model_id"]

# ── Groq connection (OpenAI-compatible) ─────────────────────────────────────
BASE_URL = "https://api.groq.com/openai/v1"
API_KEY = os.environ.get("GROQ_API_KEY")

# ── Container mode ──────────────────────────────────────────────────────────
# run_tests only executes model-written code when we are inside the sandbox
# container (set by container.py). On a laptop it stays OFF, per the spec.
IN_CONTAINER = os.environ.get("IN_CONTAINER") == "1"

# This harness's own git commit, recorded in metadata (set by run.py/CI).
HARNESS_COMMIT = os.environ.get("HARNESS_COMMIT", "unknown")
