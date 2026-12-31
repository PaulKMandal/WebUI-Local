#!/usr/bin/env python3
"""Stand-in for llama-server: asks for one tool, then answers. Logs each request to $FAKE_LOG."""
import json, os, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOG = os.environ["FAKE_LOG"]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, body, kind="application/json"):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.reply(b'{"status":"ok"}')

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        with open(LOG, "a") as f:
            f.write(json.dumps(request) + "\n")
        if not request.get("stream"):
            message = {"role": "assistant", "content": '{"title":"T"}'}
            return self.reply(json.dumps({"id": "a", "object": "chat.completion", "choices": [
                {"index": 0, "message": message, "finish_reason": "stop"}]}).encode())
        if request["messages"][-1]["role"] == "tool" or not request.get("tools"):
            delta, reason = {"content": "all done"}, "stop"
        else:
            delta, reason = {"tool_calls": [{"index": 0, "id": "call_1", "type": "function", "function": {
                "name": "get_current_timestamp", "arguments": "{}"}}]}, "tool_calls"
        chunks = [{"choices": [{"index": 0, "delta": delta, "finish_reason": None}]},
                  {"choices": [{"index": 0, "delta": {}, "finish_reason": reason}]}]
        # Like llama-server: token counts only when asked for, with its own timings beside them.
        if (request.get("stream_options") or {}).get("include_usage"):
            chunks.append({"choices": [], "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
                           "timings": {"prompt_ms": 250.0, "predicted_n": 20, "predicted_ms": 500.0, "predicted_per_second": 40.0}})
        body = "".join("data: " + json.dumps({"id": "a", "object": "chat.completion.chunk", **c}) + "\n\n" for c in chunks)
        self.reply((body + "data: [DONE]\n\n").encode(), "text/event-stream")


ThreadingHTTPServer(("127.0.0.1", int(sys.argv[sys.argv.index("--port") + 1])), Handler).serve_forever()
