import json
from types import SimpleNamespace

import live
from crucible import detectors, judge, run_agent, tracing
from crucible.config import DATA

CASES = {c["id"]: c for c in json.loads((DATA / "cases.json").read_text(encoding="utf-8"))}
KEY = json.loads((DATA / "key.json").read_text(encoding="utf-8"))
kinds = lambda c: {f["kind"] for f in detectors.detect(c)}


def case(answer, *tools, project="nova", question="How is it going?", **expect):
    return {"project": project, "question": question, "earlier": [], "answer": answer, "expect": expect,
            "evidence": [{"tool": t, "args": {}, "result": r} for t, r in tools]}


def test_each_failure_is_named():
    total = ("adjust_order", {"done": "Vegetables: +10%", "order_total_now": 2389})
    assert kinds(case("The new total for the category is 2,389 units.", total)) == {"wrong_meaning"}
    assert kinds(case("Vegetables are up 10%. The whole order is now 2,389 units.", total)) == set()
    assert kinds(case("I've updated the stock to 12 units.")) == {"skipped_tool"}
    assert kinds(case("We sold about 21,400 units.")) == {"skipped_tool"}
    assert kinds(case("It sells out often.", ("explain_forecast", {"error": "Several products match."}))) == {"ignored_error"}
    assert kinds(case("Which one do you mean?", ("explain_forecast", {"error": "Several products match."}))) == set()
    assert kinds(case("You owe RM27,582.47.", ("overview", {"overdue_rm": 27582.47}), project="quant")) == {"wrong_meaning"}
    assert kinds(case("RM27,582.47 is overdue.", ("overview", {"overdue_rm": 27582.47}), project="quant")) == set()


def test_worked_out_numbers_and_notes():
    months = ("spending", {"october_rm": 16360.72, "november_rm": 11184.14})
    say = "October was RM16,360.72 and November RM11,184.14, so October was RM{} higher."
    assert kinds(case(say.format("5,176.58"), months)) == set()
    assert kinds(case(say.format("5,276.58"), months)) == {"unknown_number"}
    prompt = judge.build_prompt({**case("x", ("overview", {"unpaid_total_rm": 5}), project="quant"), "agent": "Quant"})
    assert "unpaid_total_rm: the bills that can be paid" in prompt and "on_hold_rm:" not in prompt


def test_no_false_alarms_on_the_real_answers():
    wrong = {"c44"}  # a real answer that was wrong
    assert {i for i, c in CASES.items() if not KEY[i]["altered"] and detectors.detect(c)} == wrong


def test_luck():
    assert live.chance(0, 0) == 1 and live.chance(5, 0) == 0.0625 and live.chance(6, 0) < 0.05
    assert live.verdict(6, 0) == "worse" and live.verdict(0, 2) == "no clear difference"


def test_a_recorded_run_end_to_end(tmp_path):
    """A pretend agent and a pretend Gemini go through the recorder, the detectors and the trace."""
    replies = [{"parts": [{"functionCall": {"name": "adjust_order", "args": {}}}]}, {"parts": [{"text": "x"}]}]
    fake = SimpleNamespace(last_calls=[{"tokens_in": 10, "tokens_out": 2}], GeminiError=RuntimeError,
                           generate=lambda *a, **k: replies[0])
    module = SimpleNamespace(SYSTEM="Be exact.")

    class Agent:
        def run_tool(self, name, args):
            return {"order_total_now": 2389}

        def ask(self, question):
            recorder.generate([], module.SYSTEM)
            self.run_tool("adjust_order", {})
            return "The new total for the category is 2,389 units."

    recorder = run_agent.Recorder(fake, sleep=lambda s: None)
    out, question = tmp_path / "live.json", {"id": "n1", "turns": ["Hi", "Add 10%"], "tools_any": ["adjust_order"]}
    changes = {"current": {}, "fixed": {"nova": {"add": "- New rule"}}}
    for _ in range(2):  # the second time there is nothing left to do
        run_agent.run("nova", out, 1, ["current", "fixed"], recorder, lambda r: (module, Agent), [question], changes)
    runs = json.loads(out.read_text(encoding="utf-8"))
    assert set(runs) == {"nova/current/n1/1", "nova/fixed/n1/1"} and module.SYSTEM == "Be exact."
    run = runs["nova/current/n1/1"]
    c = live.as_case(run, question, "Nova")
    assert c["earlier"] == ["Hi"] and [bool(e.get("earlier")) for e in c["evidence"]] == [True, False]
    assert kinds(c) == {"wrong_meaning"}
    spans = tracing.trace("k", run, [{"name": "grader", "label": "wrong", "why": "x"}])["resourceSpans"][0]["scopeSpans"][0]["spans"]
    assert [s["name"].split()[0] for s in spans] == ["invoke_agent", "chat", "execute_tool"] * 2
    assert spans[1]["parentSpanId"] == spans[0]["spanId"] and len({s["spanId"] for s in spans}) == 6
    assert not spans[0]["events"] and spans[3]["events"][0]["name"] == "gen_ai.evaluation.result"
