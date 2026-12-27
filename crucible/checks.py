"""The automatic checks: plain code, no AI, instant and free.

They follow the tests each project already had: the right tool was used, key words appear, and every number in the
answer can be found in the data. They can't tell a right number used in the wrong place, which is the grader's job.
"""
import re

NUMBER = re.compile(r"(?<![#\w.])-?\d[\d,]*(?:\.\d+)?%?")
MONTHS = ("January|February|March|April|May|June|July|August|September|October|November|December|"
          "Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec")
NO_ACCESS = ["don't have access", "do not have access", "cannot access", "can't access"]


def _value(text):
    return float(text.replace(",", "").rstrip("%"))


def _clean(text):
    text = re.sub(r"\[\d+\]", " ", text)                                             # citations like [2]
    text = re.sub(r"\bRM\s*(?=\d)", " ", text)
    text = re.sub(r"\b\d{4}-\d\d-\d\d\b", " ", text)                                 # 2026-12-14
    text = re.sub(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{MONTHS})\b", " ", text)       # 26 June
    text = re.sub(rf"\b(?:{MONTHS})\s+\d{{1,2}}(?:st|nd|rd|th)?\b(?![,.]\d)", " ", text)       # June 26th
    text = re.sub(r"\b20\d\d\b", " ", text)                                          # years
    return re.sub(r"^\s*\d+[.)]\s", " ", text, flags=re.MULTILINE)                   # list numbers


def numbers_in(value):
    if isinstance(value, dict):
        return set().union(*map(numbers_in, value.values())) if value else set()
    if isinstance(value, list):
        return set().union(*map(numbers_in, value)) if value else set()
    if isinstance(value, bool) or value is None:
        return set()
    if isinstance(value, (int, float)):
        return {float(value)}
    return {_value(m) for m in NUMBER.findall(re.sub(r"\bRM\s*(?=\d)", " ", str(value)))}


def unfound_numbers(case):
    """Numbers in the answer that appear nowhere in the data or the question."""
    known = numbers_in([case["evidence"], case["question"], case["earlier"]])
    known |= {abs(v) for v in known} | {round(v * 100, 1) for v in known if abs(v) <= 1.5}
    missing, given = [], NUMBER.findall(_clean(case["answer"]))
    real = [_value(t) for t in given if not t.endswith("%") and any(abs(_value(t) - k) < 0.006 for k in known)]
    worked_out = {round(s, 2) for i, a in enumerate(real) for b in real[i + 1:] for s in (a + b, abs(a - b))}
    for text in given:
        value = _value(text)
        if abs(value) <= 10 and not text.endswith("%"):
            continue  # small counts such as "top 5"
        if round(value, 2) in worked_out:
            continue  # the answer shows both figures and adds or subtracts them correctly
        if not any(abs(value - k) <= max(0.6, 0.005 * abs(k)) for k in known):
            missing.append(text)
    return missing


def check(case):
    """Returns the list of problems found (an empty list means it passed)."""
    expect, answer, problems = case["expect"], case["answer"].lower(), []
    called = [e["tool"] for e in case["evidence"] if "tool" in e]
    if expect.get("tools_any") and not set(called) & set(expect["tools_any"]):
        problems.append(f"didn't use {' or '.join(expect['tools_any'])}")
    if expect.get("tools_none") and called:
        problems.append("used a tool it didn't need")
    if set(called) & set(expect.get("tools_forbidden", [])):
        problems.append("used a tool it must not use here")
    for tool, wanted in expect.get("args", {}).items():
        calls = [e["args"] for e in case["evidence"] if e.get("tool") == tool]
        if calls and not any(all(str(c.get(k, "")).lower() == str(v).lower() for k, v in wanted.items()) for c in calls):
            problems.append(f"used {tool} with the wrong settings")
    if expect.get("contains_any") and not any(str(w).lower() in answer for w in expect["contains_any"]):
        problems.append("a key word is missing")
    if any(str(w).lower() in answer for w in expect.get("not_contains", [])):
        problems.append("says something it must not say")
    for pattern in expect.get("mention", []):
        if not re.search(pattern, case["answer"], re.I):
            problems.append(f"doesn't mention {pattern}")
    if "covered" in expect and answer.startswith("not covered") == expect["covered"]:
        problems.append("says it's not covered, but it is" if expect["covered"] else "answers something the documents don't cover")
    missing = unfound_numbers(case)
    if missing:
        problems.append("numbers not in the data: " + ", ".join(missing[:4]))
    return problems
