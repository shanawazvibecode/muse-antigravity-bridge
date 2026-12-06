#!/usr/bin/env python3
"""
Muse Local Link - launcher (cross-platform).
Starts the local agent (uvicorn) + the Cloudflare tunnel, then writes
pairing.txt -- the ready-to-paste card that connects any new Muse chat.

Usage:  python start.py        (run from the agent/ folder)

Tunnel modes (set in config.json -> tunnel.mode):
  quick : random https://xxx.trycloudflare.com URL each run. pairing.txt
          is regenerated every run. No Cloudflare account needed.
  named : permanent URL. One-time manual steps first:
            cloudflared tunnel login
            cloudflared tunnel create muselink
            cloudflared tunnel route dns muselink <your-hostname>
          Then set tunnel.name / tunnel.hostname in config.json.
"""
import json
import re
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent
CFG = json.loads((BASE / "config.json").read_text(encoding="utf-8"))
PORT = int(CFG.get("port", 8787))
TOKEN = CFG["token"]
TUNNEL = CFG.get("tunnel", {"mode": "quick"})
MODE = TUNNEL.get("mode", "quick")


def have(cmd: str) -> bool:
    from shutil import which
    return which(cmd) is not None


def start_agent():
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "agent:app",
         "--host", "127.0.0.1", "--port", str(PORT)],
        cwd=BASE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    # wait for /health
    for _ in range(30):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health",
                                        timeout=2) as r:
                if r.status == 200:
                    print(f"Agent up on 127.0.0.1:{PORT}")
                    return proc
        except Exception:  # noqa: BLE001
            time.sleep(1)
    print("ERROR: agent did not start. Check agent_stdout.log / console.",
          file=sys.stderr)
    proc.terminate()
    sys.exit(1)


def write_pairing(url: str):
    card = f"""MUSE LOCAL LINK - pairing card (KEEP PRIVATE)
Paste the block below into any new Muse chat to connect it to this PC.

---
You have access to my local PC via Muse Local Link.
BASE_URL: {url}
TOKEN: {TOKEN}
Rules: send `Authorization: Bearer <TOKEN>` header on every request.
API: GET /health | POST /list /read /write /search /run /screenshot /upload | GET /job/{{id}} /download?path=...
Only access files inside the allowed roots. Ask before deleting or overwriting files.
Privacy: If accessing sensitive or private personal information (credentials, keys, personal data, browser profiles), ask the user for confirmation in chat first.
Long tasks: use /run with background=true, then poll /job/{{id}} until done.
---
"""
    (BASE / "pairing.txt").write_text(card, encoding="utf-8")
    print(card)
    print("Pairing card saved to pairing.txt")


def quick_tunnel():
    print("Starting Cloudflare quick tunnel (URL changes every run)...")
    quick_cfg = BASE / "quick_tunnel.yml"
    quick_cfg.write_text("# quick tunnel config\n", encoding="utf-8")
    proc = subprocess.Popen(
        ["cloudflared", "tunnel", "--config", str(quick_cfg), "--url", f"http://127.0.0.1:{PORT}"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    pat = re.compile(r"https://[a-zA-Z0-9.-]+\.trycloudflare\.com")
    url, start = None, time.time()
    while time.time() - start < 90:
        line = proc.stdout.readline()
        if not line:
            break
        print(line.rstrip(), flush=True)
        m = pat.search(line)
        if m:
            url = m.group(0)
            break
    if not url:
        print("ERROR: could not detect tunnel URL from cloudflared output.",
              file=sys.stderr)
        sys.exit(1)
    def drain():
        for line in iter(proc.stdout.readline, ''):
            if not line:
                break
            print(line.rstrip(), flush=True)

    threading.Thread(target=drain, daemon=True).start()
    return proc, url


def named_tunnel():
    name = TUNNEL.get("name", "muselink")
    hostname = TUNNEL.get("hostname", "")
    if not hostname:
        sys.exit("ERROR: tunnel.hostname not set in config.json "
                 "(e.g. mypc.example.com).")
    cfdir = Path.home() / ".cloudflared"
    creds = [p for p in cfdir.glob("*.json") if p.name != "cert.pem"] \
        if cfdir.exists() else []
    if not creds:
        sys.exit("ERROR: no tunnel credentials found. Run first:\n"
                 "  cloudflared tunnel login\n"
                 f"  cloudflared tunnel create {name}\n"
                 f"  cloudflared tunnel route dns {name} {hostname}")
    cred = creds[0]
    mcp_host = TUNNEL.get("mcp_hostname", "")
    mcp_port = int(TUNNEL.get("mcp_port", 8766))
    ingress = ("ingress:\n"
               f"  - hostname: {hostname}\n"
               f"    service: http://127.0.0.1:{PORT}\n")
    if mcp_host:
        ingress += (f"  - hostname: {mcp_host}\n"
                    f"    service: http://127.0.0.1:{mcp_port}\n")
    ingress += "  - service: http_status:404\n"
    yml = (f"tunnel: {cred.stem}\n"
           f"credentials-file: {cred}\n"
           + ingress)
    (BASE / "tunnel_config.yml").write_text(yml, encoding="utf-8")
    print(f"Starting named tunnel '{name}' -> https://{hostname} ...")
    proc = subprocess.Popen(
        ["cloudflared", "tunnel", "--config", str(BASE / "tunnel_config.yml"),
         "run", name])
    time.sleep(5)
    return proc, f"https://{hostname}"


def start_mcp_proxy():
    """Start the token-guarded MCP cloud proxy (port 8766) if it is down.

    The proxy is the front door for https://mcp.pipeautolab.online
    (Cloudflare tunnel -> 127.0.0.1:8766 -> MCP server on 8765). It is
    stdlib-only, so the system python runs it. Best-effort: if the proxy
    files are missing, or it is already running, the bridge still starts
    normally.
    """
    import socket
    try:
        with socket.create_connection(("127.0.0.1", 8766), timeout=2):
            print("MCP cloud proxy already running on 127.0.0.1:8766")
            return
    except OSError:
        pass
    proxy = Path(r"D:\MuseCentral\mcp-server\mcp_cloud_proxy.py")
    token = Path(r"D:\MuseCentral\mcp-server\mcp_cloud_token.txt")
    if not proxy.is_file() or not token.is_file():
        print("MCP cloud proxy files not found; skipping (bridge unaffected).")
        return
    try:
        subprocess.Popen(
            [sys.executable, str(proxy)],
            cwd=str(proxy.parent), stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print("MCP cloud proxy started on 127.0.0.1:8766")
    except OSError as exc:
        print(f"MCP cloud proxy failed to start ({exc}); bridge unaffected.")


def main():
    if not have("cloudflared"):
        sys.exit("ERROR: cloudflared not found. Install it first "
                 "(Windows: winget install --id Cloudflare.cloudflared -e).")
    start_mcp_proxy()
    agent = start_agent()
    tunnel_proc = None
    try:
        if MODE == "named":
            tunnel_proc, url = named_tunnel()
        else:
            tunnel_proc, url = quick_tunnel()
        write_pairing(url)
        print("\nEverything is running. Leave this window open.")
        print("Press Ctrl+C to stop.")
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        print("\nStopping...")
    finally:
        agent.terminate()
        if tunnel_proc:
            tunnel_proc.terminate()


if __name__ == "__main__":
    main()
