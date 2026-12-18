"""Checks the real SDK request bodies against a local fake API server (no key needed)."""
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
bodies = []


def msg(content, stop):
    return {"id": "msg_x", "type": "message", "role": "assistant", "model": "claude-sonnet-5-5",
            "content": content, "stop_reason": stop, "stop_sequence": None,
            "usage": {"input_tokens": 10, "output_tokens": 5}}


class H(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        body["_beta_header"] = self.headers.get("anthropic-beta")
        bodies.append(body)
        if len(bodies) == 1:
            out = msg([{"type": "thinking", "thinking": "", "signature": "sig"},
                       {"type": "tool_use", "id": "toolu_1", "name": "get_system_info", "input": {}},
                       {"type": "tool_use", "id": "toolu_2", "name": "list_timers", "input": {}}], "tool_use")
        else:
            out = msg([{"type": "text", "text": "Battery is full, sir."}], "end_turn")
        data = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


srv = HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["ANTHROPIC_BASE_URL"] = f"http://127.0.0.1:{srv.server_port}"
os.environ["ANTHROPIC_API_KEY"] = "test-key"
import config  # noqa: E402
config.ANTHROPIC_API_KEY = "test-key"
from brain.claude_client import Brain  # noqa: E402

b = Brain()
reply = b.ask("what's my battery")
print("reply:", reply)
first, second = bodies
print("model:", first["model"], "| effort:", first["output_config"], "| fallbacks:", first.get("fallbacks"),
      "| beta:", first["_beta_header"], "| cache_control:", first.get("cache_control"), "| tools:", len(first["tools"]))
asst, results = second["messages"][-2], second["messages"][-1]
print("assistant blocks replayed:", [c["type"] for c in asst["content"]])
print("tool results in one message:", [(r["type"], r["tool_use_id"]) for r in results["content"]])
assert [c["type"] for c in asst["content"]] == ["thinking", "tool_use", "tool_use"]
assert len(results["content"]) == 2 and reply == "Battery is full, sir."
b.ask("thanks")
third = bodies[-1]["messages"]
print("memory roles on next turn:", [m["role"] for m in third])
print("WIRE OK")
srv.shutdown()
