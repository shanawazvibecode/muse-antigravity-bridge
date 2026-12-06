$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$McpDir = Join-Path $Root "mcp-server"
$LinkDir = Join-Path $Root "local-link"
$VenvPy = Join-Path $McpDir ".venv\Scripts\python.exe"

Write-Host "=== Muse AI <-> Antigravity Bridge Setup ===" -ForegroundColor Cyan

# 1. Check Python
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) {
    Write-Host "ERROR: Python 3.10+ not found in PATH. Install Python first." -ForegroundColor Red
    exit 1
}

# 2. Create venv & install dependencies
if (-not (Test-Path $VenvPy)) {
    Write-Host "[1/5] Creating Python virtual environment..."
    python -m venv (Join-Path $McpDir ".venv")
}
Write-Host "[2/5] Installing Python packages..."
& $VenvPy -m pip install --upgrade pip -q
& $VenvPy -m pip install -r (Join-Path $McpDir "requirements.txt") -q
& $VenvPy -m pip install -r (Join-Path $LinkDir "requirements.txt") -q

# 3. Ensure cloudflared is installed (Quick Tunnel needs NO Cloudflare account)
if (-not (Get-Command cloudflared -ErrorAction SilentlyContinue)) {
    Write-Host "[3/5] Installing cloudflared (no Cloudflare account needed for Quick Tunnel)..."
    winget install --id Cloudflare.cloudflared --accept-source-agreements --accept-package-agreements
} else {
    Write-Host "[3/5] cloudflared already installed."
}

# 4. Create job folders & generate local-link/config.json (Quick Tunnel mode)
New-Item -ItemType Directory -Force -Path (Join-Path $McpDir "jobs\inbox"), (Join-Path $McpDir "jobs\outbox"), (Join-Path $McpDir "jobs\processing"), (Join-Path $McpDir "jobs\done"), (Join-Path $McpDir "jobs\failed"), (Join-Path $McpDir "heartbeats") | Out-Null

$CfgPath = Join-Path $LinkDir "config.json"
if (-not (Test-Path $CfgPath)) {
    Write-Host "[4/5] Generating fresh config.json in Quick Tunnel mode..."
    $bytes = New-Object byte[] 32
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $token = ([Convert]::ToBase64String($bytes) -replace '[+/=]', '').Substring(0, 40)

    $roots = @($Root)
    if (Test-Path "C:\") { $roots += "C:\" }
    if (Test-Path "D:\") { $roots += "D:\" }

    $cfg = @{
        port = 8787
        tunnel = @{ mode = "quick" }
        token = $token
        commands = @{
            python = @{ argv = @("python", "{script}") }
            ffmpeg = @{ argv = @("ffmpeg", "-y", "{args}") }
        }
        roots = $roots | Select-Object -Unique
    } | ConvertTo-Json -Depth 5
    $cfg | Set-Content -Path $CfgPath -Encoding UTF8
} else {
    Write-Host "[4/5] Keeping existing local-link/config.json."
}

# 5. Register muse-video in Antigravity mcp_config.json (preserving existing servers)
$AgyDir = Join-Path $env:USERPROFILE ".gemini\antigravity"
$AgyCfg = Join-Path $AgyDir "mcp_config.json"
New-Item -ItemType Directory -Force -Path $AgyDir | Out-Null

if (Test-Path $AgyCfg) {
    $json = Get-Content $AgyCfg -Raw | ConvertFrom-Json
} else {
    $json = [PSCustomObject]@{ mcpServers = [PSCustomObject]@{} }
}
if (-not $json.mcpServers) {
    $json | Add-Member -NotePropertyName mcpServers -NotePropertyValue ([PSCustomObject]@{}) -Force
}
$museEntry = [PSCustomObject]@{
    command = $VenvPy
    args = @((Join-Path $McpDir "server.py"))
}
$json.mcpServers | Add-Member -NotePropertyName "muse-video" -NotePropertyValue $museEntry -Force
$json | ConvertTo-Json -Depth 10 | Set-Content -Path $AgyCfg -Encoding UTF8

Write-Host "[5/5] Registered 'muse-video' in $AgyCfg" -ForegroundColor Green
Write-Host ""
Write-Host "DONE! Next: double-click start_bridge.bat, paste pairing.txt into your Muse AI chat, and restart/refresh Antigravity." -ForegroundColor Cyan
