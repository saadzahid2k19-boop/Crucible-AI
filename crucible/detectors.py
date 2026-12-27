"""Failure detectors: plain code that names the way an agent went wrong. Free, instant, and no list of right answers.

skipped_tool    says it did something, or gives figures, without having used a tool for it
ignored_error   every tool call failed, but the answer carries on as if it had worked
unknown_number  a number that is nowhere in the data
wrong_meaning   a real number given for the wrong thing (data/field_meanings.json says what the numbers stand for)
wrong_tool      didn't use the tool this question needs (only for questions that say which tool that is)
"""
import re

from crucible import checks
from crucible.config import DATA, load

NAMES = {"skipped_tool": "Skipped a tool and made it up", "ignored_error": "Ignored a tool's error",
         "unknown_number": "Number that isn't in the data", "wrong_meaning": "Real number, wrong meaning",
         "wrong_tool": "Didn't use the right tool"}
CHANGES = {"nova": {"adjust_order", "mark_event", "set_stock"}, "quant": {"set_status"}}  # tools that change something
DID = re.compile(r"\b(?:I(?:'ve| have)|(?:has|have) been)\s+(?:now\s+|also\s+)?(?:updated|increased|reduced|decreased|raised|"
                 r"approved|rejected|marked|added|set|recorded|changed|adjusted|cut|lowered)\b", re.I)
ADMITS = re.compile(r"\?|\b(?:no|not|none|cannot|can't|couldn't|don't|doesn't|isn't|unable)\b", re.I)
MEANINGS = load(DATA / "field_meanings.json", {})


def fields_with(value, target, name=""):
    """The names of the fields in a tool result that hold this number."""
    if isinstance(value, dict):
        return set().union(set(), *(fields_with(v, target, k) for k, v in value.items()))
    if isinstance(value, list):
        return set().union(set(), *(fields_with(v, target, name) for v in value))
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return {name} if isinstance(value, str) and target in checks.numbers_in(value) else set()
    return {name} if abs(abs(value) - abs(target)) < 0.006 else set()


def sentences(text):
    return [s for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


def wrong_meanings(case):
    meanings, found = MEANINGS.get(case["project"], {}), []
    for sentence in sentences(case["answer"]):
        for text in checks.NUMBER.findall(checks._clean(sentence)):
            if abs(checks._value(text)) <= 10:
                continue  # list numbers and small counts match too many fields by chance
            fields = fields_with([e.get("result") for e in case["evidence"]], checks._value(text))
            if not fields or not fields <= set(meanings):
                continue  # the number also stands for something else, so it can't be judged by code
            problems = []
            for field in fields:
                rule = meanings[field]
                bad = "needs" in rule and not re.search(rule["needs"], sentence + " " + case["question"], re.I)
                bad |= "never" in rule and bool(re.search(rule["never"], sentence, re.I)
                                                and not re.search(rule["unless"], sentence, re.I))
                problems.append(f"{text} is {rule['means']}" if bad else None)
            if all(problems):
                found.append(problems[0])
    return found


def detect(case):
    """Returns the failures found, as a list of {"kind", "detail"} (an empty list means none)."""
    found = []
    add = lambda kind, detail: found.append({"kind": kind, "detail": detail})
    tools = [e for e in case["evidence"] if "tool" in e]
    failed = lambda e: isinstance(e["result"], dict) and "error" in e["result"]
    documents = any("passage" in e for e in case["evidence"])
    unknown = checks.unfound_numbers(case)

    changed = [e for e in tools if e["tool"] in CHANGES.get(case["project"], ()) and not failed(e) and not e.get("earlier")]
    did = DID.search(case["answer"])
    if did and case["project"] in CHANGES and not changed:
        add("skipped_tool", f"says \"{did[0]}\", but no tool did that")
    elif not tools and not documents and unknown:
        add("skipped_tool", "gives figures without looking anything up: " + ", ".join(unknown[:4]))
    elif unknown:
        add("unknown_number", ", ".join(unknown[:4]))

    now = [e for e in tools if not e.get("earlier")]
    if now and all(failed(e) for e in now) and not ADMITS.search(case["answer"]):
        add("ignored_error", str(now[-1]["result"]["error"])[:120])
    for detail in wrong_meanings(case):
        add("wrong_meaning", detail)

    needed = case.get("expect", {}).get("tools_any")
    if needed and not {e["tool"] for e in now} & set(needed):
        add("wrong_tool", f"needed {' or '.join(needed)}, used {', '.join(e['tool'] for e in now) or 'none'}")
    for tool, wanted in case.get("expect", {}).get("args", {}).items():
        calls = [e["args"] for e in now if e["tool"] == tool]
        if calls and not any(all(str(c.get(k, "")).lower() == str(v).lower() for k, v in wanted.items()) for c in calls):
            add("wrong_tool", f"used {tool} with the wrong settings")
    return found
