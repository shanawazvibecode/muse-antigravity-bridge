"""Atomically claim new inbox jobs for the cloud AI worker.

Lists jobs/inbox/*.json (excluding .keep). For each job without a live
claim marker in jobs/processing/<job_id>.claim (markers older than 15
minutes count as stale and are reclaimed), creates the marker atomically
and reports the job as claimed. Prints one JSON line: {"claimed": [...]}.
"""
import json
import os
import time
from pathlib import Path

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
