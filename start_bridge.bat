@echo off
title Muse AI <-> Antigravity Bridge
cd /d "%~dp0"
set "VENV_PY=%~dp0mcp-server\.venv\Scripts\python.exe"

echo Starting Muse MCP HTTP server (port 8765)...
start "Muse MCP Server" /min "%VENV_PY%" "%~dp0mcp-server\server.py" --http

echo Starting Muse Cloud Proxy (port 8766)...
start "Muse Cloud Proxy" /min "%VENV_PY%" "%~dp0mcp-server\mcp_cloud_proxy.py"

echo Starting Muse Local Link + Quick Tunnel (no Cloudflare account required)...
cd /d "%~dp0local-link"
"%VENV_PY%" start.py
pause
