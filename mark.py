"""Opens the marking page in the browser and saves every mark straight away to data/labels_quick.json.

Run:  python mark.py      (or "Mark answers.bat")
"""
import json
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from crucible.config import DATA, LABELS, load, save
from crucible.rubric import IGNORE, KINDS, RULES

PORT = 8123
PAGE = Path(__file__).parent / "crucible" / "mark.html"


def marking_set():
    quick = set(load(DATA / "quick.json"))
    return [c for c in load(DATA / "cases.json") if c["id"] in quick]


class Handler(BaseHTTPRequestHandler):
    def reply(self, body, kind="application/json", status=200):
        body = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/":
            self.reply(PAGE.read_bytes(), "text/html")
        elif self.path == "/state":
            hidden = {"expect"}  # what the automatic checks look for would give hints
            cases = [{k: v for k, v in c.items() if k not in hidden} for c in marking_set()]
            self.reply({"cases": cases, "labels": load(LABELS, {}), "rules": RULES, "ignore": IGNORE, "kinds": KINDS})
        else:
            self.reply({}, status=404)

    def do_POST(self):
        # Only this page may save marks: another website open in the browser can't send JSON here
        if self.path != "/mark" or self.headers.get("Content-Type") != "application/json":
            return self.reply({}, status=404)
        mark = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        known = {c["id"] for c in marking_set()}
        if mark.get("id") not in known or mark.get("verdict") not in ("right", "wrong", "unsure"):
            return self.reply({"error": "unknown mark"}, status=400)
        labels = load(LABELS, {})
        labels[mark["id"]] = {"verdict": mark["verdict"],
                              "kind": mark.get("kind") if mark["verdict"] == "wrong" and mark.get("kind") in KINDS else None}
        save(LABELS, labels)
        self.reply({"saved": len(labels)})

    def log_message(self, *_):
        pass


def main():
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"The marking page is open at http://localhost:{PORT}\nKeep this window open while you mark. Close it when you're done.")
    webbrowser.open(f"http://localhost:{PORT}")
    server.serve_forever()


if __name__ == "__main__":
    main()
