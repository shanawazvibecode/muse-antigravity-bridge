#!/usr/bin/env python3
"""Test the MCP server over Streamable HTTP (remote transport).

Start the server first in another terminal:
    .venv/bin/python server.py --http
Then run:
    .venv/bin/python test_http.py

Note: on the Muse cloud VM, the sandbox proxy env vars break httpx
for localhost — run with proxies unset:
    env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY \
        -u ALL_PROXY -u all_proxy .venv/bin/python test_http.py
On your PC there is no such proxy, so plain `python test_http.py` works.
"""
import asyncio
from mcp.client.streamable_http import streamablehttp_client
from mcp import ClientSession


async def main():
    async with streamablehttp_client("http://127.0.0.1:8765/mcp") as (read, write, _):
        async with ClientSession(read, write) as s:
            await s.initialize()
            tools = await s.list_tools()
            print("HTTP TOOLS:", [t.name for t in tools.tools])
            st = await s.call_tool("get_job_status", {"job_id": "mcp_test_6652b7a8"})
            print("HTTP STATUS:", st.content[0].text[:400])
            print("HTTP TEST: PASS")


if __name__ == "__main__":
    asyncio.run(main())
