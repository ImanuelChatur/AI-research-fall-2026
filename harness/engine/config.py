"""
config.py — all the knobs in one place.

This engine lives in the eval repo's  harness/  folder and reads/writes the
repo's shared folders (tickets/, runs/, ground_truth/) which sit one level up.

Each team member runs the SAME engine; only the MODEL env var differs:
    you:       export MODEL=qwen
    teammate:  export MODEL=gpt_oss
"""

import os
try:
    from dotenv import load_dotenv
    load_dotenv()          # reads your .env file automatically
except ImportError:
    pass

# ── Figure out where the repo folders are, no matter where you run from ───
# This file is at:  eval/harness/engine/config.py
_HERE = os.path.dirname(os.path.abspath(__file__))   # eval/harness/engine
_HARNESS_DIR = os.path.dirname(_HERE)                # eval/harness
_REPO_ROOT = os.path.dirname(_HARNESS_DIR)           # eval/   (the repo root)

# ── Which model THIS person runs ──────────────────────────────────────────
# Pick your model with an env var, so nobody edits this file (no git clashes):
#     export MODEL=qwen        (you)
#     export MODEL=gpt_oss     (teammate)
# Defaults to "qwen" if MODEL isn't set.
ACTIVE = os.environ.get("MODEL", "qwen")

# ── Model definitions (both go through Groq, OpenAI-compatible API) ────────
MODELS = {
    "qwen":    {"label": "qwen3.8-27b", "model_id": "qwen/qwen3.8-27b"},
    "gpt_oss": {"label": "gpt-oss-20b", "model_id": "openai/gpt-oss-20b"},
}

# ── Groq connection ───────────────────────────────────────────────────────
# Key comes from an environment variable — NEVER hardcode it, NEVER commit it.
#   export GROQ_API_KEY="your_key_here"
BASE_URL = "https://api.groq.com/openai/v1"
API_KEY = os.environ.get("GROQ_API_KEY")

# ── Paths (shared repo folders live one level up from harness/) ───────────
# REPO_DIR : the cloned VULNERABLE SITE (its own git repo). The model edits a
#            copy of this and we git-reset it clean between runs.
#            The website team gives you this; set it with  export REPO_DIR=...
#            Default assumes you cloned it as  eval/site_repo/.
REPO_DIR = os.environ.get("REPO_DIR", os.path.join(_REPO_ROOT, "site_repo"))

# These are the eval repo's own shared folders:
TICKETS_DIR = os.path.join(_REPO_ROOT, "tickets")        # input: the tickets
RUNS_DIR = os.path.join(_REPO_ROOT, "runs")              # output: everything per run
LOGS_DIR = os.path.join(RUNS_DIR, "logs")                # step-by-step logs
RESULTS_DIR = RUNS_DIR                                    # the results .json files
GROUND_TRUTH_DIR = os.path.join(_REPO_ROOT, "ground_truth")  # known answers (scoring uses this)

# ── Run settings ──────────────────────────────────────────────────────────
TEMPERATURE = 0.0          # low = more repeatable runs
MAX_STEPS = 20             # safety cap on tool calls per ticket
MAX_TOOLCALL_RETRIES = 2   # retry a failed API call this many times
REPEATS = 1                # bump to 3 for the real study (reliability)
