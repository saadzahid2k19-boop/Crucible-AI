import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

import service


@pytest.fixture
def ask():
    server = ThreadingHTTPServer(("127.0.0.1", 0), service.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def send(path, body=None):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}{path}", body, timeout=5) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)
    yield send
    server.shutdown()
    server.server_close()


def test_the_example_is_flagged(ask):
    example = ask("/")[1]["example"]
    status, reply = ask("/check", json.dumps(example).encode())
    assert status == 200 and reply["findings"][0]["kind"] == "wrong_meaning"
    example["answer"] = "RM9,489.75 is on hold."
    assert ask("/check", json.dumps(example).encode())[1]["flagged"] is False


@pytest.mark.parametrize("body", [b"{", b"[]", b'{"question": "a"}', b'{"question": "a", "answer": 5}',
                                  b'{"question": "a", "answer": "b", "evidence": [1]}', b"[" * 200000,
                                  b'{"question": "a", "answer": "b", "evidence": [{"tool": "t", "args": 3, "result": 1}]}'])
def test_bad_requests_get_a_clear_answer(ask, body):
    status, reply = ask("/check", body)
    assert status == 400 and reply["error"]


def test_health_and_unknown_pages(ask):
    assert ask("/healthz")[0] == 200 and ask("/config.json")[0] == 404
