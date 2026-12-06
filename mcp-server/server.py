#!/usr/bin/env python3
"""
Frontier <-> Muse MCP Server — two-way bridge.

What this is (plain words):
  Your local app (Frontier) talks MCP to this server.
  This server does NOT generate images/videos itself.
  It writes each request as a job file into jobs/inbox/.
  Muse (me, in chat / on a scheduled run) is the worker:
  I read jobs/inbox/, generate with my built-in image/video models,
  and write the finished file + result JSON into jobs/outbox/.
  Your app then asks this same server "is my job ready?" /
  "give me the result" and gets the file path back.
  That is the two-way flow: prompt in via MCP, media out via MCP.

Why this shape:
  Muse is not an API or a public server — there is no address where
  another program can call Muse directly and get a video back.
  So the MCP server is the mailbox, and Muse is the worker who
  empties the mailbox. Same design as the Frontier AI queue spec
  (../ai_video_queue/QUEUE_SPEC.md) — this server is the MCP front
  door onto that exact queue.

Transports:
  stdio           — local MCP clients (Claude Code, Antigravity, Frontier local)
                    python server.py
  streamable-http — remote, over a tunnel / LAN (port 8765)
                    python server.py --http   (then http://127.0.0.1:8765/mcp)

Hard limits (from Muse's video/image models, not negotiable):
  - max 4 images per Muse run, max 6 video clips (~10s each) per Muse run.
    5-10 clips = 2 runs. A batch is queued, not generated instantly.
  - No audio-file input for video. Sound is synthesised from mood_sound text.
  - Exact scripted words in a video voiceover cannot be guaranteed.

Job folders (all under this folder / jobs/):
  inbox/   app -> Muse (job JSONs waiting)
  outbox/  Muse -> app (finished file + <job_id>.result.json)
  done/    job JSONs moved here after success
  failed/  job JSONs moved here after failure (+ error note)
"""

import argparse
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

from mcp.server.fastmcp import FastMCP

BASE_DIR = Path(__file__).resolve().parent
JOBS_DIR = BASE_DIR / "jobs"
INBOX = JOBS_DIR / "inbox"
OUTBOX = JOBS_DIR / "outbox"
DONE = JOBS_DIR / "done"
FAILED = JOBS_DIR / "failed"

for d in (INBOX, OUTBOX, DONE, FAILED):
    d.mkdir(parents=True, exist_ok=True)

mcp = FastMCP("frontier-muse-bridge")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_job_id(project_id: str) -> str:
    return f"{project_id}_{uuid.uuid4().hex[:8]}"


def _write_job(job: dict) -> Path:
    path = INBOX / f"{job['job_id']}.json"
    path.write_text(json.dumps(job, indent=2), encoding="utf-8")
    return path


def _find_job(job_id: str):
    """Return (status, job_dict_or_None, result_dict_or_None)."""
    result_path = OUTBOX / f"{job_id}.result.json"
    if result_path.exists():
        result = json.loads(result_path.read_text(encoding="utf-8"))
        job_path = DONE / f"{job_id}.json"
        job = json.loads(job_path.read_text(encoding="utf-8")) if job_path.exists() else None
        return ("ready", job, result)
    failed_path = FAILED / f"{job_id}.json"
    if failed_path.exists():
        job = json.loads(failed_path.read_text(encoding="utf-8"))
        return ("failed", job, {"job_id": job_id, "status": "failed",
                                "error": job.get("error", "unknown error")})
    inbox_path = INBOX / f"{job_id}.json"
    if inbox_path.exists():
        job = json.loads(inbox_path.read_text(encoding="utf-8"))
        status = job.get("status", "queued")
        return (status, job, None)
    done_path = DONE / f"{job_id}.json"
    if done_path.exists():
        job = json.loads(done_path.read_text(encoding="utf-8"))
        return ("done", job, None)
    return ("not_found", None, None)


@mcp.tool()
def submit_image_job(
    prompt: str,
    project_id: str = "default",
    reference_image: str = "",
    referral_image: str = "",
    size: str = "1280x720",
    style: str = "",
) -> dict:
    """Queue one AI image job for Muse to generate.

    prompt: what to generate, visual and concrete.
    reference_image / referral_image: optional local path to a character /
        object reference image (same thing — 'referral' is treated as
        'reference'). Muse passes it to the image model so the subject
        stays on-model.
    Returns job_id + status 'queued'. Poll get_job_status for the result.
    """
    ref = reference_image or referral_image or ""
    job_id = _new_job_id(project_id)
    job = {
        "job_id": job_id,
        "project_id": project_id,
        "kind": "image",
        "prompt": prompt,
        "reference_image": ref,
        "size": size,
        "style": style,
        "status": "queued",
        "created_at": _now_iso(),
    }
    _write_job(job)
    return {"job_id": job_id, "status": "queued",
            "message": "Image job queued. Muse generates max 4 images per run."}


@mcp.tool()
def submit_video_job(
    prompt: str,
    project_id: str = "default",
    reference_image: str = "",
    referral_image: str = "",
    mood_sound: str = "",
    segment_start_s: float = 0.0,
    segment_end_s: float = 10.0,
    track: str = "V2",
) -> dict:
    """Queue one AI video job for Muse to generate (~10 seconds per clip).

    prompt: what to generate, visual and concrete.
    reference_image / referral_image: optional local path to a character
        reference image (same thing). Muse passes it to the video model.
    mood_sound: short text for synthesised sound, e.g. 'tense quiet piano'.
        No audio-file input is supported.
    segment_start_s / track: where Frontier places the clip on the timeline.
    Returns job_id + status 'queued'. Poll get_job_status for the result.
    """
    ref = reference_image or referral_image or ""
    job_id = _new_job_id(project_id)
    job = {
        "job_id": job_id,
        "project_id": project_id,
        "kind": "video",
        "prompt": prompt,
        "reference_image": ref,
        "mood_sound": mood_sound,
        "segment_start_s": segment_start_s,
        "segment_end_s": segment_end_s,
        "track": track,
        "status": "queued",
        "created_at": _now_iso(),
    }
    _write_job(job)
    return {"job_id": job_id, "status": "queued",
            "message": "Video job queued. Muse generates max 6 clips (~10s each) per run."}


@mcp.tool()
def submit_batch(jobs_json: str) -> dict:
    """Queue many jobs at once. jobs_json is a JSON list, each item with
    kind ('image' or 'video'), prompt, and optional project_id,
    reference_image, mood_sound, segment_start_s, track.
    Returns the list of job_ids created."""
    try:
        items = json.loads(jobs_json)
    except json.JSONDecodeError as e:
        return {"status": "error", "error": f"jobs_json is not valid JSON: {e}"}
    if not isinstance(items, list):
        return {"status": "error", "error": "jobs_json must be a JSON list"}
    created = []
    for item in items:
        kind = (item.get("kind") or "").lower()
        prompt = item.get("prompt", "")
        project_id = item.get("project_id", "default")
        if not prompt:
            continue
        if kind == "video":
            r = submit_video_job(
                prompt=prompt, project_id=project_id,
                reference_image=item.get("reference_image", "") or item.get("referral_image", ""),
                mood_sound=item.get("mood_sound", ""),
                segment_start_s=float(item.get("segment_start_s", 0.0)),
                segment_end_s=float(item.get("segment_end_s", 10.0)),
                track=item.get("track", "V2"),
            )
        else:
            r = submit_image_job(
                prompt=prompt, project_id=project_id,
                reference_image=item.get("reference_image", "") or item.get("referral_image", ""),
                size=item.get("size", "1280x720"),
                style=item.get("style", ""),
            )
        created.append(r["job_id"])
    return {"status": "queued", "job_ids": created, "count": len(created)}


@mcp.tool()
def get_job_status(job_id: str) -> dict:
    """Check one job: queued / processing / ready / failed / not_found.
    When ready, includes the output file path and result details."""
    status, job, result = _find_job(job_id)
    out = {"job_id": job_id, "status": status}
    if job:
        out["kind"] = job.get("kind")
        out["project_id"] = job.get("project_id")
        out["prompt"] = job.get("prompt")
    if result:
        out["result"] = result
        output_file = result.get("output_file", "")
        if output_file:
            p = OUTBOX / output_file
            out["output_path"] = str(p)
            out["output_exists"] = p.exists()
            if p.exists():
                out["output_bytes"] = p.stat().st_size
    if status == "failed" and job:
        out["error"] = job.get("error")
    return out


@mcp.tool()
def get_result(job_id: str) -> dict:
    """Return the finished file for a job (same info as get_job_status
    when ready, plus an explicit not-ready message otherwise).
    The file itself lives in jobs/outbox/ — on the same machine the
    local app reads it from that path; over HTTP the app downloads it
    from the path the server reports."""
    status, job, result = _find_job(job_id)
    if status != "ready" or not result:
        return {"job_id": job_id, "status": status,
                "message": "Not ready yet. Poll get_job_status again after Muse's next run."}
    output_file = result.get("output_file", "")
    p = OUTBOX / output_file if output_file else None
    return {
        "job_id": job_id,
        "status": "ready",
        "kind": job.get("kind") if job else result.get("kind"),
        "project_id": job.get("project_id") if job else result.get("project_id"),
        "output_file": output_file,
        "output_path": str(p) if p else "",
        "output_exists": bool(p and p.exists()),
        "output_bytes": p.stat().st_size if p and p.exists() else 0,
        "segment_start_s": result.get("segment_start_s"),
        "track": result.get("track"),
        "note": result.get("note", ""),
    }


@mcp.tool()
def list_jobs(project_id: str = "", status: str = "") -> dict:
    """List jobs across inbox / outbox / done / failed.
    Filter by project_id and/or status if given."""
    rows = []
    for folder, st in ((INBOX, "queued"), (OUTBOX, "ready"), (DONE, "done"), (FAILED, "failed")):
        for path in sorted(folder.glob("*.json")):
            if path.name.endswith(".result.json"):
                continue
            try:
                job = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            job_id = job.get("job_id", path.stem)
            real_status, _, result = _find_job(job_id)
            if project_id and job.get("project_id") != project_id:
                continue
            if status and real_status != status:
                continue
            rows.append({"job_id": job_id, "kind": job.get("kind"),
                         "project_id": job.get("project_id"),
                         "status": real_status,
                         "prompt": (job.get("prompt") or "")[:120],
                         "created_at": job.get("created_at")})
    return {"count": len(rows), "jobs": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Frontier <-> Muse MCP server")
    parser.add_argument("--http", action="store_true",
                        help="Run Streamable HTTP on 127.0.0.1:8765 instead of stdio")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    if args.http:
        os.environ.setdefault("FASTMCP_PORT", str(args.port))
        os.environ.setdefault("FASTMCP_HOST", args.host)
        mcp.settings.port = args.port
        mcp.settings.host = args.host
        print(f"Frontier-Muse MCP server on http://{args.host}:{args.port}/mcp", flush=True)
        mcp.run(transport="streamable-http")
    else:
        mcp.run(transport="stdio")
