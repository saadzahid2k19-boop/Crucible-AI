"""Crucible as a small web service: send it an agent's answer with the data behind it, get back what looks wrong.

Run:  python service.py        then open http://localhost:8080
Only the free part (plain-code checks and failure detectors) runs here, so it needs no key and no internet.
"""
import json
import os
import signal
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from crucible import checks, detectors

LIMIT = 1_000_000  # bytes in one request
VERSION = os.environ.get("CRUCIBLE_VERSION", "dev")
EXAMPLE = {"project": "quant", "question": "How much is on hold?", "answer": "RM7,993.70 is on hold.",
           "evidence": [{"tool": "overview", "args": {}, "result": {"on_hold_rm": 9489.75, "money_at_risk_rm": 7993.7}}]}


def inspect(body):
    """Returns the findings for one answer. Raises ValueError, in plain words, if something is missing."""
    if not isinstance(body, dict):
        raise ValueError("Send a JSON object.")
    for field in ("question", "answer"):
        if not isinstance(body.get(field), str) or not body[field].strip():
            raise ValueError(f'"{field}" has to be a text.')
    evidence = body.get("evidence", [])
    if not isinstance(evidence, list) or not all(
            isinstance(e, dict) and isinstance(e.get("tool"), str) and isinstance(e.get("args", {}), dict) and "result" in e
            for e in evidence):
        raise ValueError('"evidence" has to be a list of tool calls, each with "tool", "args" and "result".')
    case = {"project": str(body.get("project", "")), "question": body["question"], "answer": body["answer"], "earlier": [],
            "expect": {}, "evidence": [{"args": {}, **e} for e in evidence]}
    found = detectors.detect(case)
    return {"flagged": bool(found), "findings": [{**f, "name": detectors.NAMES[f["kind"]]} for f in found],
            "numbers_not_in_the_data": checks.unfound_numbers(case), "version": VERSION}


class Handler(BaseHTTPRequestHandler):
    timeout = 15

    def reply(self, status, value):
        body = json.dumps(value, ensure_ascii=False, indent=1).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/healthz":
            return self.reply(200, {"ok": True, "version": VERSION})
        if self.path == "/":
            return self.reply(200, {"service": "Crucible AI", "version": VERSION, "use": "POST /check", "example": EXAMPLE})
        self.reply(404, {"error": "Not found. Use POST /check."})

    def do_POST(self):
        if self.path != "/check":
            return self.reply(404, {"error": "Not found. Use POST /check."})
        try:
            size = int(self.headers.get("Content-Length", ""))
        except ValueError:
            size = -1
        if not 0 < size <= LIMIT:
            self.close_connection = True
            return self.reply(413 if size > LIMIT else 400, {"error": f"Send between 1 and {LIMIT:,} bytes of JSON."})
        try:
            self.reply(200, inspect(json.loads(self.rfile.read(size))))
        except (ValueError, RecursionError) as problem:
            self.reply(400, {"error": "That isn't valid JSON." if isinstance(problem, (json.JSONDecodeError, RecursionError))
                             else str(problem)})

    def log_message(self, form, *args):
        if self.path != "/healthz":  # Kubernetes asks that every few seconds
            print(self.address_string(), form % args, flush=True)


def main():
    server = ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", 8080))), Handler)
    # Kubernetes says SIGTERM before it stops a container: finish what's running, then leave
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.shutdown).start())
    print(f"Crucible {VERSION} is listening on port {server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    server.server_close()


if __name__ == "__main__":
    main()
