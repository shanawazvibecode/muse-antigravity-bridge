"""Atomically claim new inbox jobs for the cloud AI worker.

Lists jobs/inbox/*.json (excluding .keep). For each job without a live
claim marker in jobs/processing/<job_id>.claim (markers older than 15
minutes count as stale and are reclaimed), creates the marker atomically
and reports the job as claimed. Prints one JSON line: {"claimed": [...]}.
"""
import argparse
import json
import os
import time
from pathlib import Path

parser = argparse.ArgumentParser(description="Claim inbox jobs (optionally filtered by niche).")
parser.add_argument("--niche", default="", help="Only claim jobs matching this project_id/niche prefix.")
args, _ = parser.parse_known_args()
NICHE = args.niche.strip().lower()

BASE = Path(__file__).resolve().parent.parent / "jobs"
INBOX = BASE / "inbox"
PROC = BASE / "processing"
PROC.mkdir(parents=True, exist_ok=True)
STALE_S = 15 * 60
MAX_CLAIM = 6

now = time.time()
claimed = []
for jf in sorted(INBOX.glob("*.json")):
    if len(claimed) >= MAX_CLAIM:
        break
    if jf.name == ".keep":
        continue
    if NICHE:
        try:
            job_meta = json.loads(jf.read_text(encoding="utf-8"))
            proj = str(job_meta.get("project_id", "")).strip().lower()
        except Exception:
            proj = ""
        if proj != NICHE and not jf.stem.lower().startswith(f"{NICHE}_"):
            continue
    job_id = jf.stem
    marker = PROC / f"{job_id}.claim"
    made = False
    try:
        fd = os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        made = True
    except FileExistsError:
        try:
            age = now - marker.stat().st_mtime
        except OSError:
            continue
        if age > STALE_S:
            try:
                marker.unlink()
            except OSError:
                continue
            try:
                fd = os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                made = True
            except FileExistsError:
                continue
    if made:
        with os.fdopen(fd, "w") as f:
            f.write(json.dumps({"claimed_at": now, "by": "cloud_ai_worker"}))
        claimed.append(job_id)
print(json.dumps({"claimed": claimed}))
