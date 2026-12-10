"""Local test harness for the Account Brief agent. Not deployed.

Serves local_test/index.html on http://localhost:8080 and forwards chat requests to the agent
backend on http://localhost:8000 (same origin, so no CORS setup is needed).

    uv run python local_test/serve.py --start-backend
"""

import argparse
import json
import subprocess
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).parent
BACKEND = "http://localhost:8000"
MAX_BODY = 1_000_000
REQUEST_TIMEOUT_S = 290


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # keep the console quiet
        pass

    def _send(self, code: int, body: bytes, ctype: str = "application/json") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, payload: dict) -> None:
        self._send(code, json.dumps(payload).encode("utf-8"))

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send(200, (ROOT / "index.html").read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/api/health":
            try:
                urllib.request.urlopen(f"{BACKEND}/docs", timeout=3).close()
                self._json(200, {"backend": True})
            except Exception:
                self._json(200, {"backend": False})
        else:
            self._json(404, {"detail": "Not found"})

    def do_POST(self):
        if self.path != "/api/invoke":
            self._json(404, {"detail": "Not found"})
            return
        length = int(self.headers.get("Content-Length", 0))
        if length <= 0 or length > MAX_BODY:
            self._json(400, {"detail": "Invalid request size"})
            return
        try:
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload.get("input"), list):
                raise ValueError("input must be a list")
        except ValueError as exc:
            self._json(400, {"detail": f"Invalid request: {exc}"})
            return
        request = urllib.request.Request(
            f"{BACKEND}/invocations",
            data=json.dumps({"input": payload["input"]}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_S) as resp:
                self._send(resp.status, resp.read())
        except urllib.error.HTTPError as exc:
            self._send(exc.code, exc.read())
        except Exception as exc:
            self._json(502, {"detail": f"Agent backend not reachable on {BACKEND}: {exc}"})


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument(
        "--start-backend", action="store_true", help="also start the agent backend (uv run start-server)"
    )
    args = parser.parse_args()

    backend = subprocess.Popen(["uv", "run", "start-server"]) if args.start_backend else None
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"Test page: http://localhost:{args.port}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        if backend:
            backend.terminate()


if __name__ == "__main__":
    main()
