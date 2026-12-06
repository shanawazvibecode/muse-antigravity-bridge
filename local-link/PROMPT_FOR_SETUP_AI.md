# Prompt for the setup AI ("anti-gravity" or any local AI assistant)

Copy everything below the line and paste it to your setup AI, along with
this zip file.

---

You are setting up "Muse Local Link" on this PC. I have given you a zip file
containing the project. Unzip it to a permanent folder (Windows example:
C:\muse-local-link) and work inside the `agent/` subfolder.

GOAL: let the user's cloud AI (Muse) trigger tasks on THIS PC through a
secure Cloudflare Tunnel. The local agent is a Python FastAPI service
(`agent.py`); `start.py` launches it plus the tunnel and writes `pairing.txt`.

DO THESE STEPS IN ORDER:

1. Unzip and open a terminal in the `agent/` folder.
2. Install Python deps: `pip install -r requirements.txt` (Python 3.10+).
   Install cloudflared (Windows: `winget install --id Cloudflare.cloudflared -e`).
3. Run the one-time setup script (`setup_windows.ps1` on Windows,
   `bash setup_linux_macos.sh` on Linux/macOS). It creates `config.json`.
4. CHECKPOINT — ASK ME: "Which folders should the AI be allowed to access?"
   Put my answer in the `roots` array in `agent/config.json`. Confirm the
   `commands` allowlist too (defaults: blender_render, python, pytest,
   npm_run, ffmpeg). Do NOT allowlist the entire drive without my explicit OK.
5. Tunnel mode: I want the STABLE option (`named`), so the URL never changes.
   a. Run `cloudflared tunnel login` — this opens a BROWSER window. Tell me:
      "Please complete the Cloudflare login in your browser, then say done."
      WAIT for me. You cannot do this step yourself.
   b. Run `cloudflared tunnel create muselink`.
   c. ASK ME for the hostname (example: mypc.example.com — must be a domain
      in my Cloudflare account). Then run
      `cloudflared tunnel route dns muselink <hostname>`.
   d. In `config.json`, set `tunnel` to:
      `{"mode": "named", "name": "muselink", "hostname": "<hostname>"}`
   (If I skip the stable option, leave `tunnel.mode` as `quick`.)
6. Start everything: `python start.py` (from the `agent/` folder). It starts
   the API, the tunnel, and writes `pairing.txt`.
7. Verify: `curl http://127.0.0.1:8787/health` must return `{"ok": true...}`.
   Confirm the public tunnel URL responds too.
8. CHECKPOINT — show me `pairing.txt` and explain: "Paste this into any new
   Muse chat to connect that chat to this PC. Keep the token private —
   it is the master key to this PC."
9. Leave everything running. Tell me how to restart later
   (just run `python start.py` again from the `agent/` folder).

RULES:
- Never print, log, or send the token anywhere except `pairing.txt` and my screen.
- If any step fails, show me the EXACT error and stop. Do not guess or skip steps.
- Do not change `agent.py` unless something is genuinely broken — then explain first.
