"""
settings.py — load the SHARED run settings, prompt and tool schemas.

Per the Harness I/O Spec, both harnesses load these three files from
eval/shared/ and NEVER from their own config, so a single settings_hash can
prove Qwen and gpt-oss ran with identical inputs. Only the model client differs.

Exposes:
    SETTINGS        dict from settings.json
    SYSTEM_PROMPT   text of system_prompt.md
    TOOL_SCHEMAS    list from tools.json (sent to the model)
    SETTINGS_HASH   sha256 of settings.json bytes + system_prompt bytes
    plus named shortcuts (MAX_TURNS, TEMPERATURE, ...) read from SETTINGS.
"""

import hashlib
import json
import os

# eval/shared/ location. Override with SHARED_DIR if your layout differs.
_HERE = os.path.dirname(os.path.abspath(__file__))          # .../engine
_HARNESS_DIR = os.path.dirname(_HERE)                        # .../harness_qwen
_EVAL_ROOT = os.environ.get("EVAL_ROOT", os.path.dirname(_HARNESS_DIR))
SHARED_DIR = os.environ.get("SHARED_DIR", os.path.join(_EVAL_ROOT, "shared"))

_SETTINGS_PATH = os.path.join(SHARED_DIR, "settings.json")
_TOOLS_PATH = os.path.join(SHARED_DIR, "tools.json")


def _read_bytes(path):
    with open(path, "rb") as fh:
        return fh.read()


# --- load settings.json -----------------------------------------------------
_settings_bytes = _read_bytes(_SETTINGS_PATH)
SETTINGS = json.loads(_settings_bytes)

# --- load the system prompt -------------------------------------------------
# settings.json stores system_prompt_file as a repo-root path
# (e.g. "eval/shared/system_prompt.md"); the file itself lives in shared/.
_prompt_rel = SETTINGS["system_prompt_file"]
_prompt_path = os.path.join(SHARED_DIR, os.path.basename(_prompt_rel))
_prompt_bytes = _read_bytes(_prompt_path)
SYSTEM_PROMPT = _prompt_bytes.decode("utf-8")

# --- load the tool schemas --------------------------------------------------
with open(_TOOLS_PATH, "r", encoding="utf-8") as _fh:
    TOOL_SCHEMAS = json.load(_fh)

# --- settings_hash: proves both harnesses used identical settings + prompt --
SETTINGS_HASH = hashlib.sha256(_settings_bytes + _prompt_bytes).hexdigest()

# --- named shortcuts --------------------------------------------------------
MAX_TURNS = int(SETTINGS["max_turns"])
MAX_SECONDS = int(SETTINGS["max_seconds"])
TEMPERATURE = float(SETTINGS["temperature"])
MAX_OUTPUT_TOKENS = int(SETTINGS["max_output_tokens"])
REPEATS = int(SETTINGS["repeats"])
MAX_TOOL_OUTPUT_CHARS = int(SETTINGS["max_tool_output_chars"])
API_RETRIES = int(SETTINGS["api_retries"])
