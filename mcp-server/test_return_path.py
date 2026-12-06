#!/usr/bin/env python3
"""Test Side B (return path): Muse -> outbox -> MCP -> app.

Run AFTER Muse has generated the media for the jobs in
jobs/test_job_ids.json and written <job_id>.mp4/.png +
<job_id>.result.json into jobs/outbox/ (and moved job JSONs to jobs/done/).

This script asks the MCP server for each job's status + result and
verifies the output file actually exists on disk with a real size.
That is what your local app will do to show the media.
"""
import asyncio
import json
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path(__file__).resolve().parent
VENV_PY = HERE / ".venv" / "bin" / "python"
SERVER = HERE / "server.py"


async def main():
    ids = json.loads((HERE / "jobs" / "test_job_ids.json").read_text())
    params = StdioServerParameters(command=str(VENV_PY), args=[str(SERVER)])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            ok = True
            for label, jid in ids.items():
                st = await session.call_tool("get_job_status", {"job_id": jid})
                print(f"STATUS {label} {jid}:", st.content[0].text)
                res = await session.call_tool("get_result", {"job_id": jid})
                text = res.content[0].text
                print(f"RESULT {label}:", text)
                data = json.loads(text)
                if data.get("status") != "ready" or not data.get("output_exists"):
                    ok = False
                    print(f"  -> FAIL: {label} not ready / file missing")
                else:
                    print(f"  -> OK: {data['output_bytes']} bytes at {data['output_path']}")
            print("\nSIDE B TEST:", "PASS — both jobs ready via MCP, files exist."
                  if ok else "FAIL — see above.")
            return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
