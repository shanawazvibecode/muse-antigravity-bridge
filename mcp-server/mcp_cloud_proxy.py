#!/usr/bin/env python3
"""Token-guarded front door for the MCP server (cloud access via Cloudflare).

Plain words: the MCP server on port 8765 has no password, so it must never
face the internet directly. This small proxy listens on 127.0.0.1:8766 and
checks every request for `Authorization: Bearer <token>` first. Only a
request with the right token is passed through to the MCP server on 8765.
Everything else gets 401 and never reaches the server.

- Token lives in mcp_cloud_token.txt next to this file (generated on the PC,
  never printed, never committed). The proxy re-reads the file when it
  changes, so rotating the token is just: write a new token file.
- Only the /mcp path is proxied; GET /files/<job_id> downloads a finished
  job's file from jobs/outbox/ (same token required); anything else gets 404.
- Responses stream through (the MCP transport uses server-sent events), so
  long sessions are not buffered.
- Local apps keep using http://127.0.0.1:8765/mcp directly (no token needed
  on localhost). Only the cloud address goes through this proxy.

Run:  python mcp_cloud_proxy.py   (stdlib only; logs to mcp-cloud-proxy.log)
"""
import hashlib
import hmac
import http.client
import json
import mimetypes
import os
import re
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

HERE = Path(__file__).resolve().parent
TOKEN_FILE = HERE / "mcp_cloud_token.txt"
LOG_FILE = HERE / "mcp-cloud-proxy.log"
OUTBOX = HERE / "jobs" / "outbox"
UPSTREAM_HOST = "127.0.0.1"
UPSTREAM_PORT = 8765
LISTEN_HOST = "127.0.0.1"
LISTEN_PORT = 8766
JOB_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}")

HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailer", "transfer-encoding", "upgrade",
}

_token_cache = {"mtime": 0, "token": ""}


def load_token():
    try:
        mtime = TOKEN_FILE.stat().st_mtime
    except OSError:
        return ""
    if mtime != _token_cache["mtime"]:
        try:
            _token_cache["token"] = TOKEN_FILE.read_text(
                encoding="utf-8").strip()
            _token_cache["mtime"] = mtime
        except OSError:
            return ""
    return _token_cache["token"]


def log(line):
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    msg = f"[{stamp}] {line}\n"
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(msg)
    except OSError:
        pass
    print(msg, end="", flush=True)


class ProxyHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "McpCloudProxy/1.0"

    def log_message(self, *args):  # keep stdout clean; we log ourselves
        pass

    def _unauthorized(self):
        body = b'{"error": "unauthorized: valid Bearer token required"}\n'
        self.send_response(401)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        log(f"401 {self.command} {self.path} (no/bad token)")

    def _json_error(self, status, message):
        body = json.dumps({"error": message}).encode() + b"\n"
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _serve_file(self, job_id):
        """GET /files/<job_id> — download a finished job's media file.

        The job must be ready: jobs/outbox/<job_id>.result.json names the
        output file, which must be a plain file inside jobs/outbox/.
        job_id and output_file are both validated so no path can escape
        the outbox (no '/', '\\', '..' or hidden files).
        """
        if not JOB_ID_RE.fullmatch(job_id or ""):
            self._json_error(400, "invalid job_id")
            log(f"400 GET /files/{job_id!r} (bad job_id)")
            return
        result_path = OUTBOX / f"{job_id}.result.json"
        if not result_path.is_file():
            self._json_error(404, "not ready or not found")
            log(f"404 GET /files/{job_id} (no result yet)")
            return
        try:
            result = json.loads(result_path.read_text(encoding="utf-8"))
        except Exception:
            self._json_error(500, "bad result file")
            return
        output_file = result.get("output_file", "")
        if (not output_file or "/" in output_file or "\\" in output_file
                or output_file.startswith(".")):
            self._json_error(500, "bad output file")
            return
        path = OUTBOX / output_file
        if not path.is_file():
            self._json_error(404, "output file missing")
            return
        size = path.stat().st_size
        ctype, _ = mimetypes.guess_type(output_file)
        self.send_response(200)
        self.send_header("Content-Type", ctype or "application/octet-stream")
        self.send_header("Content-Length", str(size))
        self.send_header(
            "Content-Disposition", f'attachment; filename="{output_file}"')
        self.end_headers()
        try:
            with open(path, "rb") as f:
                while True:
                    chunk = f.read(65536)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        log(f"200 GET /files/{job_id} ({output_file}, {size} bytes)")

    def _handle(self):
        token = load_token()
        auth = self.headers.get("Authorization", "")
        if not token or not auth.startswith("Bearer "):
            self._unauthorized()
            return
        presented = auth[len("Bearer "):].strip()
        if not hmac.compare_digest(presented, token):
            self._unauthorized()
            return
        path_only = self.path.split("?", 1)[0]
        if path_only.startswith("/files/"):
            if self.command != "GET":
                self._json_error(405, "only GET is allowed here")
                return
            self._serve_file(unquote(path_only[len("/files/"):]))
            return
        if path_only != "/mcp":
            self._json_error(404, "not found")
            return

        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length > 0 else None
        fwd = {}
        for key, value in self.headers.items():
            low = key.lower()
            if low in HOP_BY_HOP or low == "authorization":
                continue
            if low in ("content-type", "accept", "mcp-session-id",
                       "mcp-protocol-version") or low.startswith("mcp-"):
                fwd[key] = value
        conn = http.client.HTTPConnection(
            UPSTREAM_HOST, UPSTREAM_PORT, timeout=300)
        try:
            conn.request(self.command, self.path, body=body, headers=fwd)
            resp = conn.getresponse()
            headers = [(k, v) for k, v in resp.getheaders()
                       if k.lower() not in HOP_BY_HOP]
            has_length = any(k.lower() == "content-length"
                             for k, _ in headers)
            self.send_response(resp.status)
            for k, v in headers:
                self.send_header(k, v)
            if not has_length:
                # Streaming (SSE) response: read until the server closes.
                self.send_header("Connection", "close")
            self.end_headers()
            while True:
                chunk = resp.read(8192)
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    break
            log(f"{resp.status} {self.command} {self.path}")
        except Exception as exc:  # noqa: BLE001 - report, don't crash
            log(f"502 {self.command} {self.path}: {exc!r}")
            try:
                body = b'{"error": "upstream unavailable"}\n'
                self.send_response(502)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass
        finally:
            conn.close()

    do_GET = _handle
    do_POST = _handle
    do_DELETE = _handle
    do_PUT = _handle
    do_PATCH = _handle


def main():
    if not TOKEN_FILE.exists():
        print(f"ERROR: token file not found: {TOKEN_FILE}", file=sys.stderr)
        print("Create it first, e.g.:", file=sys.stderr)
        print("  python -c \"import secrets; "
              "open('mcp_cloud_token.txt','w').write(secrets.token_urlsafe(32))\"",
              file=sys.stderr)
        sys.exit(1)
    server = ThreadingHTTPServer((LISTEN_HOST, LISTEN_PORT), ProxyHandler)
    server.daemon_threads = True
    log(f"listening on http://{LISTEN_HOST}:{LISTEN_PORT}/mcp "
        f"-> http://{UPSTREAM_HOST}:{UPSTREAM_PORT}/mcp (token required); "
        f"GET /files/<job_id> serves finished files from jobs/outbox/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
