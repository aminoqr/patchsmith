"""A local OpenAI-compatible provider with scripted answers, for CLI tests.

    python tests/fixtures/scripted_provider.py --port 8123 --mode solve

Modes:
  solve  one reply that solves MBPP task 11 in a single step
  prose  a reply with no code block, forever (exercises the feedback path)
  slow   sleeps, so a run can be interrupted while waiting on the provider
  down   always answers 500, to exercise retries and the error path
  swebench  fixes examples/durations_repo in three steps (find, edit, submit)
  retyped-patch  same fix, but get_patch() is not printed and a wrong diff is typed by hand
  submit-empty  calls final_answer(get_patch()) without editing anything
"""
import argparse
import json
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

ANSWER = (
    "def remove_Occ(s, ch):\n"
    "    first = s.find(ch)\n"
    "    if first != -1:\n"
    "        s = s[:first] + s[first + 1:]\n"
    "    last = s.rfind(ch)\n"
    "    if last != -1:\n"
    "        s = s[:last] + s[last + 1:]\n"
    "    return s"
)

SOLVE_REPLY = (
    "Thought: Write the function as a string, test it, submit it if the tests pass.\n"
    "```python\n"
    "import json\n"
    f"solution = {ANSWER!r}\n"
    "report = json.loads(run_tests(solution, test_list))\n"
    "print(report)\n"
    'if report["success"]:\n'
    "    final_answer(solution)\n"
    "```<end_code>"
)

PROSE_REPLY = "I would solve this with a loop, but I am not going to write any code right now."

SWEBENCH_REPLIES = [
    "Thought: Find where format_duration is defined.\n```python\n"
    'print(search_function_or_class_definition_in_code("format_duration"))\n```<end_code>',
    "Thought: A value equal to the unit is skipped, so compare with >=.\n```python\n"
    'print(edit_file("durations/core.py", "if seconds > size:", "if seconds >= size:"))\n```<end_code>',
    "Thought: Check the tests, then submit the patch.\n```python\n"
    "print(run_tests())\nfinal_answer(get_patch())\n```<end_code>",
]
#: A diff that applies cleanly and changes nothing: the fixed line is typed back unfixed.
WRONG_DIFF = """diff --git a/durations/core.py b/durations/core.py
--- a/durations/core.py
+++ b/durations/core.py
@@ -13,1 +13,1 @@ def format_duration(seconds):
-        if seconds > size:
+        if seconds > size:
"""
RETYPED_PATCH_REPLIES = [
    SWEBENCH_REPLIES[1],
    "Thought: Look at the patch.\n```python\nget_patch()\n```<end_code>",
    f"Thought: Submit it.\n```python\nfinal_answer({WRONG_DIFF!r})\n```<end_code>",
]
SUBMIT_EMPTY_REPLY = "Thought: Submit.\n```python\nfinal_answer(get_patch())\n```<end_code>"


def reply_for(mode: str, body: dict) -> str:
    """Scripted modes pick their answer from how many steps have happened."""
    if mode == "solve":
        return SOLVE_REPLY
    if mode in ("swebench", "retyped-patch"):
        replies = SWEBENCH_REPLIES if mode == "swebench" else RETYPED_PATCH_REPLIES
        done = sum(1 for message in body.get("messages", []) if message.get("role") == "assistant")
        return replies[min(done, len(replies) - 1)]
    if mode == "submit-empty":
        return SUBMIT_EMPTY_REPLY
    return PROSE_REPLY


def build_handler(mode: str):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("content-length", 0))
            body = json.loads(self.rfile.read(length) or b"{}")
            if mode == "slow":
                time.sleep(30)
            if mode == "down":
                self.send_response(500)
                self.end_headers()
                self.wfile.write(b"overloaded")
                return
            content = reply_for(mode, body)
            answer = {
                "model": body.get("model"),
                "choices": [
                    {"message": {"role": "assistant", "content": content}, "finish_reason": "stop"}
                ],
                "usage": {"prompt_tokens": 620, "completion_tokens": 180},
            }
            payload = json.dumps(answer).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_args):
            pass

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--mode", default="solve", choices=["solve", "prose", "slow", "down", "swebench", "retyped-patch", "submit-empty"])
    args = parser.parse_args()
    HTTPServer(("127.0.0.1", args.port), build_handler(args.mode)).serve_forever()


if __name__ == "__main__":
    main()
