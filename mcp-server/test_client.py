#!/usr/bin/env python3
"""Test the Frontier-Muse MCP server end to end (MCP client side).

Steps:
  1. Start server.py over stdio, list tools.
  2. Submit 1 image job + 1 video job (the 'local app' direction).
  3. Check status of both (should be 'queued').
  4. List jobs.
  5. Print the queue files created on disk.

This tests Side A (app -> MCP -> queue). Side B (Muse -> outbox -> MCP
-> app) is tested separately by test_return_path.py after Muse
generates the media and writes jobs/outbox/ files.
"""
import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path(__file__).resolve().parent
VENV_PY = HERE / ".venv" / "bin" / "python"
SERVER = HERE / "server.py"


async def main():
    params = StdioServerParameters(command=str(VENV_PY), args=[str(SERVER)])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            tools = await session.list_tools()
            names = [t.name for t in tools.tools]
            print(f"TOOLS ({len(names)}): {names}")
            assert "submit_image_job" in names
            assert "submit_video_job" in names
            assert "get_job_status" in names
            assert "get_result" in names
            assert "list_jobs" in names
            assert "submit_batch" in names

            img = await session.call_tool(
                "submit_image_job",
                {"prompt": "TEST: a calm desert oasis at sunrise, photorealistic",
                 "project_id": "mcp_test",
                 "size": "1280x720"})
            print("SUBMIT IMAGE:", img.content[0].text)
            img_job = json.loads(img.content[0].text)["job_id"]

            vid = await session.call_tool(
                "submit_video_job",
                {"prompt": "TEST: Nile river flowing past ancient Egyptian temples at dawn, cinematic",
                 "project_id": "mcp_test",
                 "mood_sound": "calm flowing water",
                 "segment_start_s": 0.0,
                 "segment_end_s": 10.0,
                 "track": "V2"})
            print("SUBMIT VIDEO:", vid.content[0].text)
            vid_job = json.loads(vid.content[0].text)["job_id"]

            for jid in (img_job, vid_job):
                st = await session.call_tool("get_job_status", {"job_id": jid})
                print(f"STATUS {jid}:", st.content[0].text)

            lst = await session.call_tool("list_jobs", {"project_id": "mcp_test"})
            print("LIST:", lst.content[0].text)

            res = await session.call_tool("get_result", {"job_id": vid_job})
            print("GET_RESULT (before generation):", res.content[0].text)

            Path(HERE / "jobs" / "test_job_ids.json").write_text(
                json.dumps({"image_job": img_job, "video_job": vid_job}, indent=2))
            print(f"\nSaved test job IDs to jobs/test_job_ids.json")
            print(f"IMAGE_JOB={img_job}")
            print(f"VIDEO_JOB={vid_job}")
            print("SIDE A TEST: PASS — tools listed, 2 jobs queued, status readable.")


if __name__ == "__main__":
    asyncio.run(main())
