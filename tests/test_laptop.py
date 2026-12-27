import json

import laptop
from crucible import judge, serve
from crucible.config import DATA

CASE = json.loads((DATA / "cases.json").read_text(encoding="utf-8"))[0]


def server(monkeypatch, content):
    s, sent = object.__new__(serve.Server), []
    s.context, s.url = 8192, "http://test"

    class Reply:
        status_code = 200

        def json(self):
            return {"message": {"content": content}, "eval_count": 80, "eval_duration": 2_000_000_000, "prompt_eval_count": 900}
    monkeypatch.setattr(serve.requests, "post", lambda url, json, timeout: sent.append(json) or Reply())
    return s, sent


def test_small_model_gets_the_same_prompt_as_gemini(monkeypatch):
    s, sent = server(monkeypatch, '{"reason": "ok", "verdict": "wrong", "kind": "made_up"}')
    v = s.grade(CASE, "m")
    assert (v["verdict"], v["speed"], v["prompt"]) == ("wrong", 40.0, judge.fingerprint(CASE))
    assert [m["content"] for m in sent[0]["messages"]] == [judge.SYSTEM, judge.build_prompt(CASE)]
    assert sent[0]["truncate"] is False and sent[0]["options"]["temperature"] == 0


def test_unreadable_reply_is_counted_not_hidden(monkeypatch):
    s, _ = server(monkeypatch, '{"reason": "cut o')
    assert s.grade(CASE, "m")["verdict"] == "none"


def test_known_answers_and_cost():
    saved, _ = laptop.known()
    assert len(saved) == 49 and sum(saved.values()) == 19 and "c17" not in saved
    prices = {"electricity_rm_per_kwh": 0.5, "rm_per_usd": 4, laptop.GEMINI: {"usd_per_million_in": 1, "usd_per_million_out": 2}}
    assert laptop.cost("m", [{"watts": 72, "seconds": 5}], prices) == 0.05
    assert laptop.cost(laptop.GEMINI, [{"tokens_in": 1000, "tokens_out": 500}], prices) == 8.0
