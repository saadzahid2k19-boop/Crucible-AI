import json

from crucible import two_step
from crucible.config import DATA


def verdict(v):
    return lambda case: {"verdict": v, "reason": v, "kind": "none"}


def test_only_flagged_answers_reach_gemini():
    asked = []
    gemini = lambda case: asked.append(case) or {"verdict": "right"}
    assert two_step.grade("a", verdict("right"), gemini)["by"] == "laptop" and asked == []
    flagged = two_step.grade("b", verdict("wrong"), gemini)
    assert (flagged["verdict"], flagged["by"], flagged["laptop"]["verdict"]) == ("right", "gemini", "wrong")
    two_step.grade("c", verdict("none"), gemini)  # no usable verdict counts as flagged
    assert asked == ["b", "c"]


def test_fresh_questions_are_new():
    read = lambda name: json.loads((DATA / name).read_text(encoding="utf-8"))
    fresh = [q for group in read("fresh_questions.json").values() for q in group]
    old = {c["question"] for c in read("cases.json")} | {q["turns"][-1] for g in read("live_questions.json").values() for q in g}
    assert len({q["id"] for q in fresh}) == 40 and not old & {q["turns"][-1] for q in fresh}
