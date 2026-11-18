"""
config.py: paths, model identity, the Groq connection, and the shared settings.

Run settings (temperature, turns, repeats, ...) are NOT set here. They come from
eval/shared/settings.json, the same file the Qwen harness reads, so both harnesses
provably run with identical settings. Only things allowed to differ per harness
live in this file: which model, where folders are, the API key.

Layout:
    Blog/                        repo root
      app/                       exported into the agent's workspace
      eval/                      EVAL_ROOT
        harness_gpt/engine/      this file
        shared/                  settings.json, system_prompt.md, tools.json
        tickets/                 <ticket_id>.json
        runs/<model>/            output (gitignored)
        ground_truth/

Folder locations can be overridden with EVAL_ROOT / SHARED_DIR / TICKETS_DIR /
RUNS_DIR, the same environment variables the Qwen harness uses.
"""

import hashlib
import json
import os

try:
    from dotenv import load_dotenv
    load_dotenv()           # reads GROQ_API_KEY / MODEL from a local .env
except ImportError:
    pass

# ── Paths ─────────────────────────────────────────────────────────────────
_HERE = os.path.dirname(os.path.abspath(__file__))          # eval/harness_gpt/engine
HARNESS_DIR = os.path.dirname(_HERE)                         # eval/harness_gpt
EVAL_ROOT = os.environ.get("EVAL_ROOT", os.path.dirname(HARNESS_DIR))   # eval/
REPO_ROOT = os.path.dirname(os.path.abspath(EVAL_ROOT))      # Blog/

SHARED_DIR = os.environ.get("SHARED_DIR", os.path.join(EVAL_ROOT, "shared"))
TICKETS_DIR = os.environ.get("TICKETS_DIR", os.path.join(EVAL_ROOT, "tickets"))
RUNS_DIR = os.environ.get("RUNS_DIR", os.path.join(EVAL_ROOT, "runs"))
GROUND_TRUTH_DIR = os.path.join(EVAL_ROOT, "ground_truth")

SETTINGS_FILE = os.path.join(SHARED_DIR, "settings.json")
TOOLS_FILE = os.path.join(SHARED_DIR, "tools.json")

# ── Which model this harness runs ─────────────────────────────────────────
# This is the gpt-oss harness, so that's the default. MODEL=qwen still works.
ACTIVE = os.environ.get("MODEL", "gpt_oss")

# label = the <model> folder name under eval/runs/. Must match the Qwen harness.
# extra_params: per-model API parameters (step 2 / model_client.py fills these in,
# e.g. reasoning_effort for gpt-oss).
MODELS = {
    "qwen":    {"label": "qwen",    "model_id": "qwen/qwen3.8-27b",  "extra_params": {}},
    "gpt_oss": {"label": "gpt_oss", "model_id": "openai/gpt-oss-20b", "extra_params": {}},
}

HARNESS_NAME = "harness_gpt"

# ── Groq connection ───────────────────────────────────────────────────────
# Key comes from the environment or .env. NEVER hardcode it, NEVER commit it.
BASE_URL = "https://api.groq.com/openai/v1"
API_KEY = os.environ.get("GROQ_API_KEY")
REQUEST_TIMEOUT = 180       # seconds for ONE model call (max_seconds limits the whole run)

# ── Harness-side tool switches (not run settings) ─────────────────────────
RUN_TESTS_ENABLED = False       # True once runs happen in containers (step 8)
READ_FILE_LINE_NUMBERS = False  # matches the Qwen harness; meeting item

# ── Shared settings ───────────────────────────────────────────────────────
REQUIRED_SETTINGS = {
    "system_prompt_file": str,
    "max_turns": int,
    "max_seconds": (int, float),
    "temperature": (int, float),
    "max_output_tokens": int,
    "repeats": int,
    "max_tool_output_chars": int,
    "api_retries": int,
}


def model_info(name=None):
    """{"label", "model_id", "extra_params"} for a model key; exits on an unknown one."""
    name = name or ACTIVE
    if name not in MODELS:
        raise SystemExit(f"Unknown MODEL '{name}'. Choose one of: {', '.join(MODELS)}")
    return MODELS[name]


def runs_dir(name=None):
    """eval/runs/<label>/ for a model key."""
    return os.path.join(RUNS_DIR, model_info(name)["label"])


def settings_hash(settings_bytes, prompt_bytes):
    """
    The Qwen harness's recipe, byte for byte: sha256 of the raw settings.json bytes
    followed by the raw system prompt bytes, as hex. Both harnesses must compute it
    the same way or the scorer can't tell they ran identical settings.
    (Raw bytes are the same on Windows and Linux because .gitattributes forces LF.)
    """
    return hashlib.sha256(settings_bytes + prompt_bytes).hexdigest()


def load_settings(path=None):
    """
    Load and check eval/shared/settings.json. Returns a dict with the spec keys plus:
      system_prompt   the prompt text, exactly as in the file
      settings_hash   see settings_hash()
    """
    path = path or SETTINGS_FILE
    with open(path, "rb") as fh:
        settings_bytes = fh.read()
    settings = json.loads(settings_bytes)

    for key, kind in REQUIRED_SETTINGS.items():
        if key not in settings:
            raise ValueError(f"settings.json is missing '{key}'")
        value = settings[key]
        if isinstance(value, bool) or not isinstance(value, kind):
            raise ValueError(f"settings.json: '{key}' has the wrong type ({value!r})")
    for key in ("max_turns", "max_seconds", "max_output_tokens", "repeats",
                "max_tool_output_chars"):
        if settings[key] <= 0:
            raise ValueError(f"settings.json: '{key}' must be positive")
    if settings["api_retries"] < 0:
        raise ValueError("settings.json: 'api_retries' must be 0 or more")

    # system_prompt_file is a repo-root path, e.g. "eval/shared/system_prompt.md".
    # The Qwen harness looks for its file name inside SHARED_DIR, which is the same
    # file in the normal layout; refuse to run if the two would ever disagree.
    prompt_path = os.path.join(REPO_ROOT, settings["system_prompt_file"])
    qwen_style = os.path.join(SHARED_DIR, os.path.basename(settings["system_prompt_file"]))
    if os.path.normcase(os.path.realpath(prompt_path)) != os.path.normcase(os.path.realpath(qwen_style)):
        raise ValueError(f"system_prompt_file {settings['system_prompt_file']!r} is not in "
                         f"{SHARED_DIR}; the two harnesses would read different prompts")
    with open(prompt_path, "rb") as fh:
        prompt_bytes = fh.read()

    settings["system_prompt"] = prompt_bytes.decode("utf-8")
    settings["settings_hash"] = settings_hash(settings_bytes, prompt_bytes)
    return settings


# ── Legacy names used by the old runner / run.py / repo.py ────────────────
# Kept so the current harness keeps running until steps 3, 4 and 6 replace those
# files. Values now come from the shared settings, not hardcoded numbers.
# Remove this block when nothing imports these names any more.
_S = load_settings()
TEMPERATURE = _S["temperature"]
MAX_STEPS = _S["max_turns"]
MAX_TOOLCALL_RETRIES = _S["api_retries"]
REPEATS = _S["repeats"]
REPO_DIR = os.environ.get("REPO_DIR", os.path.join(EVAL_ROOT, "site_repo"))
LOGS_DIR = os.path.join(RUNS_DIR, "logs")
RESULTS_DIR = RUNS_DIR