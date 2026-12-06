#!/usr/bin/env python3
"""
Generate a Reusable Niche Pairing + Style Card for a specific Muse AI chat.

Usage:
  python new_niche.py --niche health
  python new_niche.py --niche space
  python new_niche.py --niche story
  python new_niche.py --niche keto-desserts --style "9:16 vertical, warm kitchen lighting, no text"
"""
import argparse
from pathlib import Path

DEFAULT_STYLES = {
    "space": (
        "- Aspect ratio: 16:9 widescreen (or 9:16 if requested in prompt)\n"
        "- Visual style: Photorealistic 4K deep-space / cosmic cinematography, crisp crater/nebula detail\n"
        "- Camera & pacing: Slow, smooth orbital or push-in camera drift; zero jitter\n"
        "- Rules: No text, no watermarks, no subtitles"
    ),
    "health": (
        "- Aspect ratio: 9:16 vertical (Facebook Reels / Shorts)\n"
        "- Visual style: Bright, warm natural kitchen daylight, appetizing overhead & 45-degree cooking shots\n"
        "- Consistency: Match ingredient textures across cuts; show finished food pull-apart/bite cleanly\n"
        "- Rules: No garbled on-screen text or watermarks"
    ),
    "story": (
        "- Aspect ratio: 9:16 vertical or 16:9 cinematic (as specified in prompt)\n"
        "- Visual style: Consistent character appearance, expressive lighting, dramatic cinematic framing\n"
        "- Camera & pacing: Clear single action per clip, smooth camera push-in or tracking shot\n"
        "- Rules: No text overlays, no watermarks"
    ),
}

ROOT = Path(__file__).resolve().parent
NICHES_DIR = ROOT / "niches"
NICHES_DIR.mkdir(parents=True, exist_ok=True)

parser = argparse.ArgumentParser(description="Create a reusable Muse AI Niche Pairing + Style Card.")
parser.add_argument("--niche", required=True, help="Niche ID (used as project_id, e.g. space, health, story)")
parser.add_argument("--style", default="", help="Optional custom style rules for this niche")
parser.add_argument("--pairing-file", default="", help="Optional path to pairing.txt")
args = parser.parse_args()

niche = args.niche.strip().lower().replace(" ", "-")

pairing_candidates = [
    Path(args.pairing_file) if args.pairing_file else None,
    ROOT / "local-link" / "pairing.txt",
    Path(r"D:\muse-local-link-v2\agent\pairing.txt"),
]
pairing_text = ""
for cand in pairing_candidates:
    if cand and cand.exists():
        pairing_text = cand.read_text(encoding="utf-8").strip()
        break

if not pairing_text:
    pairing_text = "[Run start_bridge.bat first to generate local-link/pairing.txt, then re-run new_niche.py]"

style_block = args.style.strip() or DEFAULT_STYLES.get(
    niche,
    "- Follow the prompt's exact aspect ratio, lighting, and camera move.\n- No text overlays, no watermarks.",
)

claim_script = (
    ROOT / "worker-scripts" / "pc_claim.py"
    if (ROOT / "worker-scripts" / "pc_claim.py").exists()
    else ROOT / "mcp-server" / "worker-scripts" / "pc_claim.py"
)

card = f"""=== MUSE AI NICHE CHAT CARD: {niche.upper()} ===
Paste this entire block ONCE into your "{niche.title()} Niche" Muse AI chat.

{pairing_text}

--- NICHE WORKER & STYLE RULES ({niche}) ---
1. NICHE ISOLATION: When claiming jobs from inbox, ONLY claim jobs for this niche:
   Run: python "{claim_script}" --niche {niche}
   Do NOT claim jobs belonging to other niches.
2. HEARTBEAT & OUTPUT: Keep the standard worker loop active, write outputs to jobs/outbox/,
   and finish with finish_manifest.json + pc_finish.py (auto-sorts into jobs/by_niche/{niche}/).
3. REUSABLE STYLE CARD (apply to all "{niche}" generations in this chat):
{style_block}
"""

out_file = NICHES_DIR / f"{niche}_pairing.txt"
out_file.write_text(card, encoding="utf-8")
print(f"Created niche card: {out_file}")
