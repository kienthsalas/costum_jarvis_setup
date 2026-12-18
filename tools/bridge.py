"""Local tool server so an external agent (Claude Code via mcp_server.py) can use Jarvis's tools.

Listens on 127.0.0.1 only, on a random port, and requires a random token. Every call still goes
through registry.dispatch, so the safety guard, voice confirmation and actions.log all apply.
"""
from __future__ import annotations

import json
import logging
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from safety.guard import ConfirmIO
from tools import registry

log = logging.getLogger("jarvis.bridge")


class ToolBridge:
    def __init__(self, io: ConfirmIO | None):
        self.io = io
        self.token = secrets.token_urlsafe(24)
        self._lock = threading.Lock()  # one tool at a time (confirmations use the mic)
        bridge = self

        class Handler(BaseHTTPRequestHandler):
            def _reply(self, code: int, payload: dict) -> None:
                data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _authorized(self) -> bool:
                if secrets.compare_digest(self.headers.get("X-Jarvis-Token", ""), bridge.token):
                    return True
                self._reply(403, {"error": "forbidden"})
                return False

            def do_GET(self):
                if not self._authorized():
                    return
                if self.path == "/tools":
                    self._reply(200, {"tools": registry.schemas()})
                else:
                    self._reply(404, {"error": "not found"})

            def do_POST(self):
                if not self._authorized():
                    return
                if self.path != "/call":
                    self._reply(404, {"error": "not found"})
                    return
                try:
                    body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                    name, args = body.get("name", ""), body.get("arguments") or {}
                except Exception as e:
                    self._reply(400, {"error": str(e)})
                    return
                log.info("tool %s %s", name, json.dumps(args, ensure_ascii=False)[:300])
                with bridge._lock:
                    result, is_error = registry.dispatch(name, args, bridge.io)
                log.info(" -> %s", result[:300].replace("\n", " | "))
                bridge.calls.append(f"{name}({json.dumps(args, ensure_ascii=False)[:120]}) -> {result[:160]}".replace("\n", " "))
                self._reply(200, {"result": result, "is_error": is_error})

            def log_message(self, *args):
                pass

        self.calls: list[str] = []
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, name="tool-bridge", daemon=True).start()

    def stop(self) -> None:
        self.server.shutdown()
