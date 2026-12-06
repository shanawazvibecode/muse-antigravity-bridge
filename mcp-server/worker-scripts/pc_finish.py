"""Move finished inbox jobs to done/ or failed/ per a manifest.

Reads jobs/processing/finish_manifest.json: a list of
{"job_id": "...", "dest": "done"|"failed"}. For each entry: move the
inbox job file to the dest folder (if still present) and remove its
claim marker. Prints one JSON line: {"moved": [...], "errors": [...]}.
"""
import json
import shutil
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent / "jobs"
INBOX = BASE / "inbox"
PROC = BASE / "processing"
MANIFEST = PROC / "finish_manifest.json"

moved, errors = [], []
try:
    entries = json.loads(MANIFEST.read_text(encoding="utf-8"))
except Exception as e:
    print(json.dumps({"moved": [], "errors": [f"manifest unreadable: {e}"]}))
    raise SystemExit(0)

for e in entries:
    job_id = e.get("job_id", "")
    dest = e.get("dest", "")
    if not job_id or dest not in ("done", "failed"):
        errors.append(f"{job_id}: bad entry")
        continue
    try:
        src = INBOX / f"{job_id}.json"
        if src.exists():
            shutil.move(str(src), str(BASE / dest / f"{job_id}.json"))
        marker = PROC / f"{job_id}.claim"
        if marker.exists():
            marker.unlink()
        moved.append(job_id)
    except Exception as ex:
        errors.append(f"{job_id}: {ex}")
print(json.dumps({"moved": moved, "errors": errors}))
