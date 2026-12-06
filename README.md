# Muse AI ↔ Antigravity Bridge

Two-way MCP bridge connecting **Antigravity** (local) to **Muse AI** (cloud) for parallel image and video generation (up to 6 video clips or 4 images per run).

## Quick Setup (Works on Any Windows PC — No Cloudflare Account Needed)

1. **Clone or download** this repository.
2. **Double-click `setup.bat`**:
   - Creates a Python virtual environment and installs all dependencies.
   - Installs `cloudflared` automatically if missing.
   - Generates a fresh `local-link/config.json` in **Quick Tunnel** mode (`trycloudflare.com` — **no Cloudflare login or domain required**).
   - Automatically adds `muse-video` to `%USERPROFILE%\.gemini\antigravity\mcp_config.json`.
3. **Double-click `start_bridge.bat`**:
   - Starts the MCP server, proxy, and Quick Tunnel.
   - Generates `local-link/pairing.txt`.
4. **Paste `local-link/pairing.txt`** once into your **Muse AI** chat.
5. **Refresh MCP Servers** (or open a new chat) in Antigravity and start generating!

## Multi-Niche Chats (Space, Health, Story, etc.)
To keep separate, "trained" Muse AI chats for each niche:
1. Generate a reusable **Niche Pairing + Style Card**:
   ```bash
   python new_niche.py --niche space
   python new_niche.py --niche health
   python new_niche.py --niche story
   ```
2. Open 3 separate chats in Muse AI (e.g. **Space**, **Health**, **Story**).
3. Paste `niches/<niche>_pairing.txt` once into each matching chat.
4. In Antigravity, submit jobs with `project_id="space"`, `"health"`, or `"story"`:
   - Each Muse chat only claims its own niche (`pc_claim.py --niche <niche>`).
   - Finished videos are available via MCP and auto-sorted into `mcp-server/jobs/by_niche/<niche>/`.

## Notes for Friends vs. Permanent Setup
- **Friends / Quick Setup:** Quick Tunnel (`mode: "quick"`) requires zero Cloudflare account or domain. Each time `start_bridge.bat` is restarted, a fresh `pairing.txt` URL is generated—just paste it into your Muse chat.
- **Permanent URL (Optional):** Switch `tunnel.mode` to `"named"` in `local-link/config.json` after `cloudflared tunnel login`.
