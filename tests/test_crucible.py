import json

import pytest

import report
from crucible import checks, judge
from crucible.config import DATA

CASES = {c["id"]: c for c in json.loads((DATA / "cases.json").read_text(encoding="utf-8"))}
KEY = json.loads((DATA / "key.json").read_text(encoding="utf-8"))


def case(answer, evidence=(), **expect):
    return {"question": "How much do we owe?", "earlier": [], "answer": answer, "expect": expect, "agent": "Quant",
            "evidence": [{"tool": "overview", "args": {}, "result": r} for r in evidence]}


def test_number_checks():
    data = [{"owed_rm": 23168.96, "bills": 36, "share": 0.53}]
    assert checks.check(case("We owe **RM23,168.96** on 36 bills, 53% of the total.", data)) == []
    assert checks.check(case("We owe RM27,582.47.", data)) == ["numbers not in the data: 27,582.47"]
    assert checks.check(case("Due on 26 June 2026 [12], see the top 5.", data)) == []


def test_skipped_tool_is_caught():
    assert checks.check(case("Approved!", tools_any=["set_status"])) == ["didn't use set_status"]


def test_the_set_gives_nothing_away():
    assert len(CASES) == 50 and set(CASES) == set(KEY)
    assert sum(bool(k["altered"]) for k in KEY.values()) == 18
    for c in CASES.values():
        assert set(c) == {"id", "project", "agent", "question", "earlier", "answer", "expect", "evidence"}
        assert KEY[c["id"]]["source"] not in judge.build_prompt(c)
        assert "tools_any" not in judge.build_prompt(c) and "not_contains" not in judge.build_prompt(c)
        assert all(e.get("text", "x") for e in c["evidence"])


def test_quick_set_and_regrading():
    quick = json.loads((DATA / "quick.json").read_text(encoding="utf-8"))
    assert len(set(quick)) == 20 and set(quick) <= set(CASES)
    first = CASES[quick[0]]
    assert judge.fingerprint(first) != judge.fingerprint(dict(first, agent="someone else"))


def test_agreement_numbers():
    you = {"a": True, "b": True, "c": False, "d": False}
    r = report.compare(you, {"a": True, "b": False, "c": False, "d": True})
    assert (r["agreement"], r["kappa"], r["wrong_caught"], r["false_alarms"]) == (0.5, 0, 1, 1)
    assert report.compare(you, you)["kappa"] == 1
    low, high = report.interval(45, 50)
    assert low == pytest.approx(0.786, abs=0.002) and high == pytest.approx(0.957, abs=0.002)


def test_review_only_settles_known_answers():
    review = json.loads((DATA / "review.json").read_text(encoding="utf-8"))
    assert set(review) <= set(CASES)
    assert all(r["verdict"] in ("right", "wrong", "either") and r["why"] for r in review.values())
