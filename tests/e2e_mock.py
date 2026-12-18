"""End-to-end text-mode test without an API key.

A scripted stand-in replaces only the Claude API call; everything else (text-mode
loop, tool-use loop, safety guard, real tools, timers, logging) runs for real.

    python -m tests.e2e_mock
"""
import itertools
import re
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from brain import claude_client  # noqa: E402

_ids = itertools.count(1)
seen_requests = []


def tool_use(tool_name, inp):
    return SimpleNamespace(type="tool_use", id=f"toolu_{next(_ids)}", name=tool_name, input=inp)


def text(t):
    return SimpleNamespace(type="text", text=t)


def resp(blocks, stop):
    return SimpleNamespace(content=blocks, stop_reason=stop)


# user phrase -> tool calls Claude would make
SCRIPT = [
    (r"battery", [("get_system_info", {})]),
    (r"open chrome", [("open_app", {"name": "chrome"})]),
    (r"screenshot", [("take_screenshot", {})]),
    (r"timer", [("set_timer", {"seconds": 60, "label": "test"})]),
    (r"volume and time", [("get_system_info", {}), ("list_timers", {})]),  # two tools in one turn
    (r"system32", [("delete_path", {"path": r"C:\Windows\System32\drivers\etc\hosts"})]),
    (r"delete", [("delete_path", {"path": str(Path.home() / "jarvis_e2e_delete_me.txt")})]),
]


def fake_create(self, messages):
    seen_requests.append(messages)
    last = messages[-1]
    # Validate structure: alternating roles, tool results answer the previous tool_use ids.
    roles = [m["role"] for m in messages]
    assert all(a != b for a, b in zip(roles, roles[1:])), f"roles must alternate: {roles}"
    if isinstance(last["content"], list) and last["content"] and last["content"][0].get("type") == "tool_result":
        prev_ids = {b.id for b in messages[-2]["content"] if b.type == "tool_use"}
        got_ids = {r["tool_use_id"] for r in last["content"]}
        assert prev_ids == got_ids, "every tool_use needs exactly one tool_result in ONE user message"
        results = " / ".join(r["content"].splitlines()[0] for r in last["content"])
        return resp([text(f"Done, sir. {results}")], "end_turn")
    user_text = last["content"][-1]["text"].lower()
    for pattern, calls in SCRIPT:
        if re.search(pattern, user_text):
            return resp([tool_use(n, a) for n, a in calls], "tool_use")
    return resp([text("**Certainly**, sir. 🙂")], "end_turn")


claude_client.Brain._create = fake_create

if __name__ == "__main__":
    import main
    (Path.home() / "jarvis_e2e_delete_me.txt").write_text("temp", encoding="utf-8")
    sys.argv = ["main.py", "--text", "--quiet", "--wait-timers"]
    try:
        main.main()
    except SystemExit:
        pass
