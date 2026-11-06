# One-command setup for the gpt-oss side of the harness
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$env:PYTHONIOENCODING = "utf-8"


# 1. Private Python environment
if (-not (Test-Path .venv)) { py -m venv .venv }
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt

# 2. Create .env once, asking for the key (never committed)
if (-not (Test-Path .env)) {
    $key = Read-Host "Paste your Groq API key"
    "GROQ_API_KEY=$key`nMODEL=gpt_oss" | Out-File -Encoding ascii .env
}

# 3. Run the tests and save the output
New-Item -ItemType Directory -Force results | Out-Null
& $py test_toolcall.py 2>&1 | Tee-Object results\gpt_oss_toolcall.txt
& $py quick_ticket_test.py 2>&1 | Tee-Object results\gpt_oss_quick_ticket.txt