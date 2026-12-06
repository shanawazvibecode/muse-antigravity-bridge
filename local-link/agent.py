"""
Muse Local Link - agent
Runs on the USER'S local PC. Exposes a small, authenticated HTTP API on
127.0.0.1 only; Cloudflare Tunnel (cloudflared) forwards it to the internet
so the cloud Muse instance can reach it.

SECURITY MODEL (read this):
  - Binds to 127.0.0.1 only. Never expose this port directly.
  - Every request needs:  Authorization: Bearer <token>
  - Files: only inside allowlisted ROOTS (no path traversal, no full-disk).
  - Commands: only allowlisted templates in COMMANDS. No raw shell.
  - Run as a normal (non-admin) user. Every job is logged to jobs.log.
"""
import fnmatch
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, UploadFile, File
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"

# ---------------- config ----------------

def load_config():
    if not CONFIG_PATH.exists():
        raise SystemExit(
            "config.json not found. Run the setup script first "
            "(setup_windows.ps1 / setup_linux_macos.sh)."
        )
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))

CONFIG = load_config()
TOKEN = CONFIG["token"]
PORT = int(CONFIG.get("port", 8787))
ROOTS = [Path(r).resolve() for r in CONFIG.get("roots", [])]
COMMANDS = CONFIG.get("commands", {})

if not ROOTS:
    raise SystemExit("config.json has no 'roots'. Add the folders Muse may access.")

app = FastAPI(title="Muse Local Link")
executor = ThreadPoolExecutor(max_workers=4)
JOBS = {}
JOBS_LOCK = threading.Lock()

# ---------------- helpers ----------------

def check_auth(authorization: str | None):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing bearer token")
    if not secrets.compare_digest(authorization[7:], TOKEN):
        raise HTTPException(status_code=403, detail="bad token")

def safe_path(raw: str) -> Path:
    """Resolve a user-supplied path and ensure it stays inside ROOTS."""
    p = Path(raw)
    if not p.is_absolute():
        # relative paths resolve against the first root
        p = ROOTS[0] / p
    p = p.resolve()
    if not any(p == r or p.is_relative_to(r) for r in ROOTS):
        raise HTTPException(status_code=403, detail="path outside allowed roots")
    return p

def log(msg: str):
    line = f"{datetime.now().isoformat()} {msg}\n"
    with open(BASE_DIR / "jobs.log", "a", encoding="utf-8") as f:
        f.write(line)

# ---------------- models ----------------

class PathReq(BaseModel):
    path: str

class WriteReq(BaseModel):
    path: str
    content: str

class SearchReq(BaseModel):
    root: str = ""
    name_pattern: str = "*"
    text_contains: str = ""
    max_results: int = 200

class RunReq(BaseModel):
    command_id: str
    args: dict = {}
    cwd: str = ""
    timeout: int = 600
    background: bool = False

# ---------------- endpoints ----------------

@app.get("/health")
def health():
    return {"ok": True, "time": datetime.now().isoformat()}

@app.post("/list")
def list_dir(req: PathReq, authorization: str | None = Header(default=None)):
    check_auth(authorization)
    p = safe_path(req.path)
    if not p.is_dir():
        raise HTTPException(status_code=404, detail="not a directory")
    items = []
    for child in sorted(p.iterdir()):
        items.append({
            "name": child.name,
            "path": str(child),
            "is_dir": child.is_dir(),
            "size": child.stat().st_size if child.is_file() else 0,
        })
    return {"path": str(p), "items": items}

@app.post("/read")
def read_file(req: PathReq, authorization: str | None = Header(default=None)):
    check_auth(authorization)
    p = safe_path(req.path)
    if not p.is_file():
        raise HTTPException(status_code=404, detail="not a file")
    if p.stat().st_size > 5_000_000:
        raise HTTPException(status_code=413, detail="file too large (>5MB)")
    try:
        text = p.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise HTTPException(status_code=415, detail="not a text file")
    return {"path": str(p), "content": text}

@app.post("/write")
def write_file(req: WriteReq, authorization: str | None = Header(default=None)):
    check_auth(authorization)
    p = safe_path(req.path)
    if p.exists() and p.is_dir():
        raise HTTPException(status_code=400, detail="path is a directory")
    existed = p.exists()
    old = p.read_text(encoding="utf-8") if existed and p.stat().st_size < 5_000_000 else ""
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(req.content, encoding="utf-8")
    log(f"WRITE {p} ({'updated' if existed else 'created'}, "
        f"{len(old)} -> {len(req.content)} chars)")
    return {"path": str(p), "updated": existed,
            "old_chars": len(old), "new_chars": len(req.content)}

@app.post("/search")
def search(req: SearchReq, authorization: str | None = Header(default=None)):
    """Find files by name pattern, optionally containing text. Scoped to ROOTS."""
    check_auth(authorization)
    root = safe_path(req.root) if req.root else ROOTS[0]
    if not root.is_dir():
        raise HTTPException(status_code=404, detail="root not a directory")
    results, scanned = [], 0
    for dirpath, dirnames, filenames in os.walk(root):
        # skip heavy dirs
        dirnames[:] = [d for d in dirnames
                       if d not in {".git", "node_modules", "__pycache__", ".venv", "venv"}]
        for name in filenames:
            scanned += 1
            if scanned > 20000:
                break
            if not fnmatch.fnmatch(name.lower(), req.name_pattern.lower()):
                continue
            fp = Path(dirpath) / name
            if req.text_contains:
                try:
                    if fp.stat().st_size > 1_000_000:
                        continue
                    if req.text_contains not in fp.read_text(encoding="utf-8",
                                                             errors="ignore"):
                        continue
                except OSError:
                    continue
            results.append(str(fp))
            if len(results) >= req.max_results:
                break
        if len(results) >= req.max_results or scanned > 20000:
            break
    log(f"SEARCH root={root} pattern={req.name_pattern} -> {len(results)} hits")
    return {"results": results, "scanned": scanned}

def _run_job(job_id: str, argv: list[str], cwd: str, timeout: int):
    with JOBS_LOCK:
        JOBS[job_id]["status"] = "running"
    try:
        proc = subprocess.run(argv, cwd=cwd or None, capture_output=True,
                              text=True, timeout=timeout)
        out = (proc.stdout or "") + (proc.stderr or "")
        status = "done" if proc.returncode == 0 else "failed"
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or "") + (e.stderr or "") + "\n[TIMEOUT]"
        status = "timeout"
    except Exception as e:  # noqa: BLE001
        out, status = f"[ERROR] {e}", "error"
    with JOBS_LOCK:
        JOBS[job_id].update({"status": status, "output": out[-20000:]})
    log(f"JOB {job_id} {status}: {' '.join(argv[:3])}...")

@app.post("/run")
def run_cmd(req: RunReq, authorization: str | None = Header(default=None)):
    """Run an allowlisted command template. Templates live in config.json."""
    check_auth(authorization)
    if req.command_id not in COMMANDS:
        raise HTTPException(status_code=403,
                            detail=f"unknown command_id. Allowed: {list(COMMANDS)}")
    template = COMMANDS[req.command_id]
    argv = [str(req.args.get(k.strip("{}"), k)) if k.startswith("{") and k.endswith("}")
            else k for k in template["argv"]]
    cwd = str(safe_path(req.cwd)) if req.cwd else str(ROOTS[0])
    job_id = uuid.uuid4().hex[:12]
    log(f"RUN {req.command_id} job={job_id} argv={argv}")
    if req.background:
        with JOBS_LOCK:
            JOBS[job_id] = {"status": "queued", "output": "", "command": req.command_id}
        executor.submit(_run_job, job_id, argv, cwd, req.timeout)
        return {"job_id": job_id, "status": "queued"}
    # foreground, short timeout
    with JOBS_LOCK:
        JOBS[job_id] = {"status": "queued", "output": "", "command": req.command_id}
    _run_job(job_id, argv, cwd, min(req.timeout, 120))
    with JOBS_LOCK:
        return {"job_id": job_id, **JOBS[job_id]}

@app.get("/job/{job_id}")
def job_status(job_id: str, authorization: str | None = Header(default=None)):
    check_auth(authorization)
    with JOBS_LOCK:
        job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="unknown job")
    return {"job_id": job_id, **job}

@app.post("/screenshot")
def screenshot(authorization: str | None = Header(default=None)):
    """Capture the PC screen and return PNG bytes (best effort)."""
    check_auth(authorization)
    try:
        from PIL import ImageGrab  # noqa: PLC0415
        import io  # noqa: PLC0415
        img = ImageGrab.grab()
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        log("SCREENSHOT ok")
        return Response(content=buf.getvalue(), media_type="image/png")
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=501, detail=f"screenshot unavailable: {e}")

@app.post("/upload")
def upload(path: str, file: UploadFile = File(...),
           authorization: str | None = Header(default=None)):
    """Save an uploaded file inside ROOTS (used to send code/media back)."""
    check_auth(authorization)
    p = safe_path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = file.file.read()
    if len(data) > 200_000_000:
        raise HTTPException(status_code=413, detail="file too large (>200MB)")
    p.write_bytes(data)
    log(f"UPLOAD {p} ({len(data)} bytes)")
    return {"path": str(p), "bytes": len(data)}

@app.get("/download")
def download(path: str, authorization: str | None = Header(default=None)):
    """Download a file from inside ROOTS (used to pull code up for editing)."""
    check_auth(authorization)
    p = safe_path(path)
    if not p.is_file():
        raise HTTPException(status_code=404, detail="not a file")
    log(f"DOWNLOAD {p}")
    return FileResponse(path=p, filename=p.name)

if __name__ == "__main__":
    import uvicorn
    print(f"Muse Local Link agent on 127.0.0.1:{PORT}")
    print(f"Allowed roots: {[str(r) for r in ROOTS]}")
    print(f"Allowed commands: {list(COMMANDS)}")
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
