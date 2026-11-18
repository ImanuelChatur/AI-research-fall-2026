"""
container.py — the sandbox for running model-written code safely.

WHY: the agent loop itself needs the network (it calls Groq), so it runs on the
host. But model-WRITTEN code (pytest) must never run on a laptop. So run_tests
executes inside a fresh, throwaway, NO-NETWORK container that only sees the
workspace. This is the spec's "run_tests enabled only in --network none
containers" and "one fresh container per run".

      ┌─ host (this harness) ──────────────┐
      │  agent loop  ──calls──►  Groq API   │   (needs network)
      │  read_file / write_file on WORKSPACE │
      │  run_tests ──►  docker run below     │
      └──────────────────────────────────────┘
                         │
         docker run --rm --network none -v WORKSPACE:/app  <image>  pytest -q

TODO(team) — confirm the topology at the meeting and record it in
docs/decisions.md:
  * image name / how docker/Dockerfile is built (IMAGE below),
  * whether you mount the workspace (fast) or COPY it into the image per run,
  * the machine with working Docker the spec's checklist calls for.
Nothing here runs during integration; it's wired, not fired.
"""

import subprocess

from engine import config, settings

IMAGE = "testblog-sandbox"      # TODO(team): confirm image tag / build process


def build_image(dockerfile="docker/Dockerfile", context="app"):
    """Build the sandbox image once (from the app/ build context)."""
    proc = subprocess.run(
        ["docker", "build", "-t", IMAGE, "-f", dockerfile, context],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError("docker build failed:\n" + proc.stderr.strip())
    return IMAGE


def run_tests_in_container(workspace=None):
    """Run pytest on the workspace inside a fresh --network none container.
    Returns the (truncated) test output. One container, torn down after (--rm)."""
    workspace = workspace or config.WORKSPACE
    proc = subprocess.run(
        ["docker", "run", "--rm", "--network", "none",
         "-v", f"{workspace}:/app", IMAGE,
         "python", "-m", "pytest", "-q"],
        capture_output=True, text=True,
    )
    out = (proc.stdout + proc.stderr).strip() or "(no test output)"
    cap = settings.MAX_TOOL_OUTPUT_CHARS
    return out if len(out) <= cap else out[:cap] + f"\n...[cut at {cap} chars]"
