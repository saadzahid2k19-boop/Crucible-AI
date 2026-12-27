"""The gate: stops a change that makes Crucible's scores drop. Runs on GitHub for every change, and on the laptop.

Run:  python gate.py            compare today's scores with the accepted ones (or "Check scores.bat")
      python gate.py --accept   make today's scores the accepted ones (or "Accept new scores.bat")

It needs no Gemini key and asks no model anything. The free checks and detectors really run again on every recorded
answer. The AI graders' saved verdicts are only trusted if they were made with today's instructions; if those changed,
the gate asks for a new grading run instead of passing on old results.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path

import fresh
import laptop
import live
from crucible import checks, detectors, investigate, judge
from crucible.config import DATA, RESULTS, load, save
from report import compare

BASELINE = DATA / "baseline.json"
GEMINI = live.MODEL


def verdicts(path, cases, stale, name, fingerprint=None):
    """The wrong/right calls saved in a file. Notes in stale if any is missing or was made with other instructions."""
    saved, fingerprint = load(path, {}), fingerprint or judge.fingerprint
    old = [k for k, c in cases.items() if k not in saved or saved[k]["prompt"] != fingerprint(c)]
    if old:
        stale.append(f"{name}: {len(old)} of {len(cases)} verdicts are missing or were made with other instructions.")
    return {k: saved[k]["verdict"] == "wrong" for k in cases if k in saved and k not in old}


def digest(*paths):
    return hashlib.sha256("".join(json.dumps(load(p), sort_keys=True, ensure_ascii=False) for p in paths).encode()).hexdigest()[:12]


def truths(cases):
    """What is really wrong in each set, as far as it was checked. Changed answers drop out until they're checked again."""
    saved, live_truth = laptop.known()

    def reviewed(kind):
        runs = live.recorded(kind)[0]
        return {k: r["verdict"] == "wrong" for k, r in load(DATA / f"{kind}_review.json")["answers"].items()
                if r["verdict"] != "either" and k in runs and r["answer"] == live.fingerprint(runs[k])}
    return {"saved": saved, "live": live_truth, "fresh": reviewed("fresh"), "fair2": reviewed("fair2")}


def measure():
    """Today's scores, and a list of saved results that are too old to count."""
    stale = []
    cases = {"saved": {c["id"]: c for c in load(DATA / "cases.json")}, "live": live.recorded()[1],
             "fresh": live.recorded("fresh")[1], "fair2": live.recorded("fair2")[1]}
    truth = truths(cases)
    found = {name: {k: bool(detectors.detect(c)) for k, c in group.items()} for name, group in cases.items()}
    graders = {
        "Automatic checks, 50 saved answers": ("saved", {k: bool(checks.check(c)) for k, c in cases["saved"].items()}),
        **{f"Failure detectors, {label}": (name, found[name]) for name, label in
           (("saved", "50 saved answers"), ("live", "72 live answers"), ("fresh", "40 fair-test answers"), ("fair2", "60 second-test answers"))},
        "Gemini, 50 saved answers": ("saved", verdicts(RESULTS / f"judge_{GEMINI}.json", cases["saved"], stale, "Gemini (50 saved)")),
        "Gemini, 72 live answers": ("live", verdicts(RESULTS / f"live_judge_{GEMINI}.json", cases["live"], stale, "Gemini (72 live)")),
        "Gemini, 40 fair-test answers": ("fresh", verdicts(fresh.ALONE, cases["fresh"], stale, "Gemini (fair test)")),
        "Two-step, 40 fair-test answers": ("fresh", verdicts(fresh.TWO_STEP, cases["fresh"], stale, "Two-step (fair test)")),
        "Gemini, 60 second-test answers": ("fair2", verdicts(RESULTS / "fair2_old_gemini.json", cases["fair2"], stale, "Gemini (second test)")),
        "Investigating grader, 60 second-test answers": ("fair2", verdicts(RESULTS / "fair2_new_gemini.json", cases["fair2"], stale,
                                                         "Investigating grader (second test)", investigate.fingerprint)),
    }
    out = {"graders": {}, "agents": {}}
    for name, (group, guess) in graders.items():
        r = compare(truth[group], guess) if guess else None
        if r:
            out["graders"][name] = {k: r[k] for k in ("wrong_caught", "wrong_total", "false_alarms", "right_total")}
    # The agents: what was checked by hand counts first, the graders' opinion only for answers nobody has checked yet
    said = {"live": graders["Gemini, 72 live answers"][1], "fresh": graders["Gemini, 40 fair-test answers"][1],
            "fair2": graders["Investigating grader, 60 second-test answers"][1]}
    argued = {k for kind in ("fresh", "fair2") for k, r in load(DATA / f"{kind}_review.json")["answers"].items() if r["verdict"] == "either"}
    for group in ("live", "fresh", "fair2"):
        for key in cases[group]:
            agent, version, question, repeat = key.split("/")
            if version == "current" and repeat == "1" and key not in argued:
                bad = truth[group].get(key, said[group].get(key, False) or found[group][key])
                out["agents"].setdefault(agent, {})[question] = "wrong" if bad else "right"
    out["asked_with"] = digest(DATA / "versions.json", DATA / "live_questions.json", DATA / "fresh_questions.json", DATA / "fair2_questions.json")
    out["answers"] = digest(*(RESULTS / f"{kind}_{agent}.json" for kind in ("live", "fresh", "fair2") for agent in live.FOLDERS))
    return out, stale


def judge_change(before, now, stale):
    """Returns the reasons to block, and a table row for every score."""
    blocks, rows = list(stale), []
    for name, old in before["graders"].items():
        new = now["graders"].get(name)
        if not new:
            blocks.append(f"{name}: no usable result.")
            continue
        text = lambda r: f"{r['wrong_caught']} of {r['wrong_total']} caught, false alarms: {r['false_alarms']}"
        reasons = []
        if (new["wrong_total"], new["right_total"]) != (old["wrong_total"], old["right_total"]):
            reasons.append("the checked answers changed, so the scores can't be compared")
        else:
            if new["wrong_caught"] < old["wrong_caught"]:
                reasons.append(f"catches {old['wrong_caught'] - new['wrong_caught']} fewer wrong answers")
            if new["false_alarms"] > old["false_alarms"]:
                reasons.append(f"{new['false_alarms'] - old['false_alarms']} more false alarms")
        better = new["wrong_caught"] > old["wrong_caught"] or new["false_alarms"] < old["false_alarms"]
        blocks += [f"{name}: {r}." for r in reasons]
        rows.append((name, text(old), text(new), "BLOCKED" if reasons else "better" if better else "same"))
    for agent, old in before["agents"].items():
        new = now["agents"].get(agent, {})
        good = lambda r: sum(v == "right" for v in r.values())
        lost = [q for q in old if q in new and old[q] == "right" and new[q] == "wrong"]
        gone = [q for q in old if q not in new]
        # One question can flip by chance, because an AI doesn't answer the same way twice. Two or more fewer is a block
        drop = good(old) - good(new)
        if gone:
            blocks.append(f"{agent.capitalize()}: {len(gone)} questions have no answer any more ({', '.join(gone[:5])}).")
        if drop >= 2:
            blocks.append(f"{agent.capitalize()}: {drop} fewer good answers. Newly wrong: {', '.join(lost)}.")
        rows.append((f"{agent.capitalize()}'s own answers", f"{good(old)} of {len(old)} right", f"{good(new)} of {len(new)} right",
                     "BLOCKED" if gone or drop >= 2 else "better" if drop < 0 else f"look at {', '.join(lost)}" if lost else "same"))
    if now["asked_with"] != before["asked_with"] and now["answers"] == before["answers"]:
        blocks.append("The agents' instructions or questions changed, but the agents weren't asked again. "
                      "Ask the agents again on the laptop (the .bat files) and grade the answers.")
    return blocks, rows


def show(blocks, rows):
    wide = max(len(r[0]) for r in rows) + 3
    print(f"\n   {'':<{wide}}{'accepted':<32}{'now':<32}")
    for name, old, new, state in rows:
        print(f"   {name:<{wide}}{old:<32}{new:<32}{state}")
    print("\n" + ("BLOCKED\n" + "\n".join(f"   - {b}" for b in blocks) if blocks else "PASSED: no score dropped."))
    page = os.environ.get("GITHUB_STEP_SUMMARY")
    if page:  # GitHub shows this on the page of the run
        lines = [f"## {'Blocked: a score dropped or a result is out of date' if blocks else 'Passed: no score dropped'}", ""]
        lines += [f"- {b}" for b in blocks] + ["", "| | Accepted | Now | |", "|---|---|---|---|"]
        lines += [f"| {' | '.join(r)} |" for r in rows]
        with Path(page).open("a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--accept", action="store_true")
    accept = parser.parse_args().accept
    now, stale = measure()
    if accept:
        if stale:
            raise SystemExit("Can't accept these scores yet:\n" + "\n".join(f"   - {s}" for s in stale))
        before = load(BASELINE)
        if before:
            show(*judge_change(before, now, stale))
        save(BASELINE, {"about": "The accepted scores. gate.py blocks a change that does worse. Change them only with "
                                 "python gate.py --accept, so that every drop is a visible decision.", **now})
        print("\nSaved as the accepted scores in data/baseline.json.")
        return
    before = load(BASELINE)
    if not before:
        raise SystemExit("No accepted scores yet. Run:  python gate.py --accept")
    blocks, rows = judge_change(before, now, stale)
    show(blocks, rows)
    raise SystemExit(1 if blocks else 0)


if __name__ == "__main__":
    main()
