#!/usr/bin/env bash
# Muse Local Link - Linux/macOS one-time setup.
# Installs deps + cloudflared, creates config.json.
# Afterwards: edit 'roots' in config.json, then run:  python3 start.py
set -euo pipefail
AGENT_DIR="$(cd "$(dirname "$0")" && pwd)"
echo "== Muse Local Link setup =="

python3 --version
pip3 install -r "$AGENT_DIR/requirements.txt"

if ! command -v cloudflared >/dev/null; then
  echo "Downloading cloudflared..."
  OS="$(uname -s)"; ARCH="$(uname -m)"
  case "$OS-$ARCH" in
    Linux-x86_64)  BIN="cloudflared-linux-amd64" ;;
    Darwin-arm64)  BIN="cloudflared-darwin-arm64" ;;
    Darwin-x86_64) BIN="cloudflared-darwin-amd64" ;;
    *) echo "Unsupported: $OS-$ARCH (install cloudflared manually)"; exit 1 ;;
  esac
  curl -sSL "https://github.com/cloudflare/cloudflared/releases/latest/download/$BIN" \
    -o "$AGENT_DIR/cloudflared" && chmod +x "$AGENT_DIR/cloudflared"
  echo "Note: add $AGENT_DIR to PATH, or the script uses ./cloudflared."
fi

if [ ! -f "$AGENT_DIR/config.json" ]; then
  TOKEN="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
  # >>> EDIT THESE: folders the AI is allowed to touch <<<
  ROOTS_JSON='["/home/'"$(whoami)"'/projects"]'
  python3 - "$AGENT_DIR/config.json" <<EOF
import json, sys
cfg = {
  "token": "$TOKEN",
  "port": 8787,
  "roots": json.loads('$ROOTS_JSON'),
  "commands": {
    "blender_render": {"argv": ["blender","-b","{blend}","-o","{out}","-f","{frame}"]},
    "python":         {"argv": ["python3","{script}"]},
    "pytest":         {"argv": ["python3","-m","pytest","{target}"]},
    "npm_run":        {"argv": ["npm","run","{script}"]},
    "ffmpeg":         {"argv": ["ffmpeg","-y","{args}"]}
  },
  "tunnel": {"mode": "quick"}
}
json.dump(cfg, open(sys.argv[1], "w"), indent=2)
EOF
  echo "Created config.json."
fi

echo ""
echo "Next steps:"
echo "  1. Edit allowed folders in: $AGENT_DIR/config.json  ('roots')"
echo "  2. Run:  python3 start.py   (from the agent folder)"
echo "  3. Paste the generated pairing.txt into any Muse chat."
