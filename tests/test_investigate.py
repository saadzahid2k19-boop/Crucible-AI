import json

from crucible import investigate, lookup
from crucible.config import DATA

CASE = {"project": "quant", "agent": "Quant", "question": "Which bills charged us more than we ordered?", "answer": "Bill #10.", "earlier": [],
        "evidence": [{"tool": "problems", "args": {"kind": "PRICE_ABOVE_ORDER"}, "result": {"problems": ["#10"]}}]}


class Fake:
    def __init__(self):
        self.asked = []

    def run(self, case, tool, args):
        self.asked.append((tool, args))
        return {"result": {"bill": "#11"}}


def model(prompts, differences, more=()):
    def ask(system, prompt, schema):
        prompts.append(prompt)
        reply = {id(investigate.LOOKUPS): {"wanted": "w", "lookups": [{"tool": "problems", "args": '{"kind": "QUANTITY_ABOVE_ORDER"}'},
                                                                      {"tool": "problems", "args": "{broken"}]},
                 id(investigate.OWN): {"working": "", "own_answer": "#11", "more": list(more)},
                 id(investigate.FINAL): {"check": "", "reason": "r", **({} if differences is None else {"differences": differences})}}[id(schema)]
        return {**reply, "tokens_in": 1, "tokens_out": 1, "seconds": 1}
    return ask


def test_it_answers_before_it_sees_the_agents_answer():
    prompts, lookups = [], Fake()
    out = investigate.grade(CASE, model(prompts, [{"assistant_says": "#10", "truth": "#11", "matters": True}]), lookups)
    assert out["verdict"] == "wrong" and out["requests"] == 3 and lookups.asked == [("problems", {"kind": "QUANTITY_ABOVE_ORDER"})]
    assert "Bill #10" not in prompts[0] + prompts[1] and "PRICE_ABOVE_ORDER\"}" not in prompts[1]
    assert "Bill #10" in prompts[2] and "#11" in prompts[2]


def test_the_code_decides_from_the_differences():
    say = lambda differences: investigate.grade(CASE, model([], differences), Fake())["verdict"]
    assert say([]) == "right" and say([{"matters": False}]) == "right" and say([{"matters": False}, {"matters": True}]) == "wrong"
    assert say(None) == "none"


def test_one_more_round_of_lookups():
    lookups = Fake()
    out = investigate.grade(CASE, model([], [], more=[{"tool": "overview", "args": "{}"}]), lookups)
    assert out["requests"] == 4 and len(lookups.asked) == 2


def test_tables_and_counts():
    rows = [{"bill": f"#{i}", "rm": i} for i in range(5)]
    assert investigate.compact({"bills": rows}).splitlines()[1:3] == ["bill | rm", "#0 | 0"]
    assert "names 2 different # numbers and has 2 list lines" in investigate.counted("3 bills:\n* #1 A\n* #2 B")


class Agent:
    def __init__(self):
        self.total = 10

    def run_tool(self, name, args):
        if name == "set_status":
            self.total -= 3
        return self.total


def test_lookups_only_read_and_show_before_and_after():
    ask = lambda tool, steps: lookup.answer(Agent, "quant", {"tool": tool, "args": {}, "steps": steps})
    assert "error" in ask("set_status", []) and ask("overview", []) == {"result": 10}
    both = ask("overview", [{"tool": "set_status", "args": {}}, {"tool": "find_bills", "args": {}}])
    assert list(both.values()) == [10, 7]


def test_the_grader_is_never_offered_a_tool_that_changes_something():
    tools = json.loads((DATA / "tools.json").read_text(encoding="utf-8"))
    for which, allowed in lookup.READS.items():
        assert {t["name"] for t in tools[which]} == allowed


def test_a_list_of_settings_is_refused_instead_of_finding_nothing():
    seen = []

    class Tool:
        def run_tool(self, name, args):
            seen.append(args)
            return "ok"
    ask = lambda args: lookup.answer(Tool, "quant", {"tool": "problems", "args": args, "steps": []})
    assert "one value" in ask({"kind": ["A", "B"]})["error"] and ask({"kind": ["A"]}) == {"result": "ok"} and seen == [{"kind": "A"}]
