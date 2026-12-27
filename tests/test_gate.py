import copy

import gate
from crucible import checks, detectors, judge
from crucible.config import load


def check():
    now, stale = gate.measure()
    return gate.judge_change(load(gate.BASELINE), now, stale)[0]


def test_nothing_changed_passes():
    assert check() == []


def test_a_broken_detector_is_blocked(monkeypatch):
    monkeypatch.setattr(detectors, "wrong_meanings", lambda case: [])
    assert any("Failure detectors, 72 live answers: catches" in b for b in check())


def test_a_jumpy_check_is_blocked(monkeypatch):
    monkeypatch.setattr(checks, "check", lambda case: ["always wrong"])
    assert any("Automatic checks" in b and "more false alarms" in b for b in check())


def test_new_grading_rules_need_a_new_grading_run(monkeypatch):
    monkeypatch.setattr(judge, "SYSTEM", judge.SYSTEM + "\nBe kind.")
    blocks = check()
    assert any("made with other instructions" in b for b in blocks) and any("no usable result" in b for b in blocks)


def change(edit):
    before = load(gate.BASELINE)
    now = copy.deepcopy(before)
    edit(now)
    return gate.judge_change(before, now, [])[0]


def test_one_flipped_question_is_shown_but_two_are_blocked():
    good = [q for q, v in load(gate.BASELINE)["agents"]["nova"].items() if v == "right"]
    flip = lambda n: lambda now: now["agents"]["nova"].update({q: "wrong" for q in good[:n]})
    assert change(flip(1)) == []
    assert "2 fewer good answers" in change(flip(2))[0]


def test_new_instructions_without_asking_the_agents_again_are_blocked():
    assert "weren't asked again" in change(lambda now: now.update(asked_with="new"))[0]
    assert change(lambda now: now.update(asked_with="new", answers="new")) == []


def test_an_answer_that_disappears_is_blocked():
    assert "no answer any more" in change(lambda now: now["agents"]["quant"].pop("q01"))[0]
