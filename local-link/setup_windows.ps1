#Requires -Version 5.1
<#
  Muse Local Link - Windows one-time setup.
  Installs deps + cloudflared, creates config.json.
  Afterwards: edit 'roots' in config.json, then run:  python start.py
#>
$ErrorActionPreference = "Stop"
$AgentDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Write-Host "== Muse Local Link setup ==" -ForegroundColor Cyan

python --version | Out-Null
pip install -r (Join-Path $AgentDir "requirements.txt")

if (-not (Get-Command cloudflared -ErrorAction SilentlyContinue)) {
    Write-Host "Installing cloudflared via winget..."
    winget install --id Cloudflare.cloudflared -e --accept-source-agreements --accept-package-agreements
    $env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User")
}

$cfgPath = Join-Path $AgentDir "config.json"
if (-not (Test-Path $cfgPath)) {
    $token = -join ((48..57)+(65..90)+(97..122) | Get-Random -Count 48 | ForEach-Object {[char]$_})
    # >>> EDIT THESE: folders the AI is allowed to touch <<<
    $roots = @("$env:USERPROFILE\Documents\Projects")
    $commands = @{
        blender_render = @{ argv = @("blender","-b","{blend}","-o","{out}","-f","{frame}") }
        python         = @{ argv = @("python","{script}") }
        pytest         = @{ argv = @("python","-m","pytest","{target}") }
        npm_run        = @{ argv = @("npm","run","{script}") }
        ffmpeg         = @{ argv = @("ffmpeg","-y","{args}") }
    }
    @{ token=$token; port=8787; roots=$roots; commands=$commands;
       tunnel=@{ mode="quick" } } | ConvertTo-Json -Depth 5 | Out-File $cfgPath -Encoding utf8
    Write-Host "Created config.json." -ForegroundColor Green
}
Write-Host ""
Write-Host "Next steps:" -ForegroundColor Cyan
Write-Host "  1. Edit allowed folders: $cfgPath  ('roots')"
Write-Host "  2. Run:  python start.py   (from the agent folder)"
Write-Host "  3. Paste the generated pairing.txt into any Muse chat."
