"""Runs your agents live, records every step, grades the answers and compares the versions of their instructions.

Run:  python live.py                    all versions in data/versions.json, once each   (or "Run agents live.bat")
      python live.py --repeats 2        ask everything twice, for a surer answer
      python live.py --report           only show the comparison again
Safe to stop and run again: it carries on where it was.
"""
import argparse
import hashlib
import math
import os
import subprocess
import textwrap
import time
from statistics import median

from crucible import detectors, gemini, judge, tracing
from crucible.config import DATA, RESULTS, ROOT, gemini_key, load, save

MODEL = "gemini-3.1-flash-lite"
FOLDERS = {"nova": "Nova-Ai", "quant": "Quant-AI"}


def as_case(run, question, agent):
    """A recorded run in the same shape as the 50 answers, so the same graders can read it."""
    evidence = [{"tool": s["tool"], "args": s["args"], "result": s["result"], **({} if last else {"earlier": True})}
                for n, t in enumerate(run["turns"]) for last in [n == len(run["turns"]) - 1]
                for s in t["steps"] if s["type"] == "tool"]
    return {"project": run["agent"], "agent": agent, "question": run["turns"][-1]["question"],
            "earlier": [t["question"] for t in run["turns"][:-1]], "answer": run["turns"][-1]["answer"],
            "expect": {k: question[k] for k in ("tools_any", "args") if k in question}, "evidence": evidence}


def recorded(kind="live"):
    """Every recorded answer of one kind ("live" or "fresh"), and the same answers in the shape the graders read."""
    runs = {k: v for which in FOLDERS for k, v in load(RESULTS / f"{kind}_{which}.json", {}).items()}
    about = {c["project"]: c["agent"] for c in load(DATA / "cases.json")}
    by_id = {q["id"]: q for group in load(DATA / f"{kind}_questions.json").values() for q in group}
    return runs, {k: as_case(r, by_id[r["question"]], about[r["agent"]]) for k, r in runs.items()}


def run_agents(repeats, versions, kind="live"):
    for which, folder in FOLDERS.items():
        project = ROOT.parent / folder
        python = project / ".venv" / "Scripts" / "python.exe"
        if not python.exists():
            raise SystemExit(f"Can't find {python}. Crucible needs {folder} next to it on the Desktop.")
        print(f"\nAsking {which.capitalize()} ({len(versions)} version{"s" * (len(versions) > 1)} of its instructions)...", flush=True)
        result = subprocess.run([str(python), str(ROOT / "crucible" / "run_agent.py"), which, str(project),
                                 str(RESULTS / f"{kind}_{which}.json"), f"{kind}_questions.json", str(repeats), *versions],
                                cwd=project, env={**os.environ, "PYTHONUTF8": "1"})
        if result.returncode:
            raise SystemExit(f"\n{which.capitalize()} didn't finish. Send Claude a screenshot of this window.")


def ask_gemini(case):
    """One verdict from Gemini, at a steady pace, waiting when it's busy or the free limit is reached."""
    for attempt in range(5):
        try:
            verdict = judge.grade(case, MODEL)
            time.sleep(3)
            return verdict
        except (gemini.GeminiError, ValueError) as problem:
            if attempt == 4:
                raise SystemExit(f"\nStopped: {problem}\nWhat's done is saved. Run this again later to finish.")
            print(f"      {str(problem)[:80]}\n      waiting 60 seconds, then trying again", flush=True)
            time.sleep(60)


def grade(cases):
    out = RESULTS / f"live_judge_{MODEL}.json"
    done = {k: v for k, v in load(out, {}).items() if k in cases and v["prompt"] == judge.fingerprint(cases[k])}
    left = [k for k in cases if k not in done]
    if left:
        print(f"\nGrading {len(left)} answers...", flush=True)
    for n, key in enumerate(left, 1):
        done[key] = ask_gemini(cases[key])
        save(out, done)
        print(f"   {n:3} of {len(left)} graded", flush=True)
    return done


def chance(worse, better):
    """How often a split at least this uneven would happen by luck alone (exact McNemar test)."""
    n = worse + better
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(min(worse, better) + 1)) / 2 ** n) if n else 1.0


def verdict(worse, better):
    if chance(worse, better) >= 0.05:
        return "no clear difference"
    return "worse" if worse > better else "better"


def summarise(runs, cases, grades):
    """Per agent and version: how many answers were wrong, why, and what they cost."""
    rows = {}
    for key, run in runs.items():
        found = detectors.detect(cases[key])
        steps = [s for t in run["turns"] for s in t["steps"]]
        rows[key] = {"agent": run["agent"], "version": run["version"], "pair": f"{run['question']}/{run['repeat']}",
                     "judge": grades[key]["verdict"], "reason": grades[key]["reason"], "found": found,
                     "bad": grades[key]["verdict"] == "wrong" or bool(found),
                     "seconds": sum(s["end"] - s["start"] for s in steps), "tools": sum(s["type"] == "tool" for s in steps),
                     "tokens": sum(s.get("tokens_in", 0) + s.get("tokens_out", 0) for s in steps)}
    return rows


def compare(rows, before, after, agent=None):
    side = lambda v: {(r["agent"], r["pair"]): r["bad"] for r in rows.values()
                      if r["version"] == v and agent in (None, r["agent"])}
    a, b = side(before), side(after)
    both = a.keys() & b.keys()
    worse, better = sum(b[k] and not a[k] for k in both), sum(a[k] and not b[k] for k in both)
    return {"questions": len(both), "newly_wrong": worse, "newly_right": better, "luck": chance(worse, better),
            "verdict": verdict(worse, better)}


def show(rows, versions):
    out = {"versions": {}, "comparisons": {}}
    print("\n   version    agent    good answers   grader: wrong   detectors   seconds   tokens   tools")
    for version in versions:
        for agent in FOLDERS:
            r = [x for x in rows.values() if x["version"] == version and x["agent"] == agent]
            if not r:
                continue
            s = {"answers": len(r), "good": sum(not x["bad"] for x in r), "judge_wrong": sum(x["judge"] == "wrong" for x in r),
                 "detected": sum(bool(x["found"]) for x in r), "seconds": round(median(x["seconds"] for x in r), 1),
                 "tokens": round(median(x["tokens"] for x in r)), "tools": round(sum(x["tools"] for x in r) / len(r), 1)}
            out["versions"][f"{version}/{agent}"] = s
            print(f"   {version:<10} {agent:<8} {s['good']:>3} of {s['answers']:<3}     {s['judge_wrong']:>6}        {s['detected']:>6}"
                  f"      {s['seconds']:>5}    {s['tokens']:>6}   {s['tools']:>4}")
    kinds = {}
    for x in rows.values():
        for kind in {f["kind"] for f in x["found"]}:
            kinds.setdefault(kind, {}).setdefault(x["version"], 0)
            kinds[kind][x["version"]] += 1
    out["detectors"] = kinds
    print("\n   What the detectors found")
    for kind, counts in sorted(kinds.items()):
        print(f"   {detectors.NAMES[kind]:<32} " + "   ".join(f"{v}: {counts.get(v, 0)}" for v in versions))
    print("\n   Compared with today's instructions")
    for version in versions[1:]:
        c = out["comparisons"][version] = compare(rows, versions[0], version)
        print(f"   {version:<10} {c['verdict']}: {c['newly_wrong']} answers got worse, {c['newly_right']} got better, "
              f"of {c['questions']} (chance of that by luck: {c['luck']:.0%})")
    print("\n   Answers that failed")
    for key, x in rows.items():
        if x["bad"]:
            why = [f"{detectors.NAMES[f['kind']]}: {f['detail']}" for f in x["found"]]
            why += [f"grader: {x['reason']}"] if x["judge"] == "wrong" else []
            print(f"   {key}")
            for w in why:
                print(textwrap.fill(w, 100, initial_indent="      ", subsequent_indent="         "))
    return out


def check_graders(runs, rows):
    """How the grader and the detectors did on recorded answers that were checked by hand (data/live_review.json)."""
    review = load(DATA / "live_review.json", {}).get("answers", {})
    checked = {k: r for k, r in review.items() if k in rows and r["answer"] == fingerprint(runs[k])}
    if not checked:
        return None
    wrong = {k for k, r in checked.items() if r["verdict"] == "wrong"}
    out = {"checked": len(checked), "wrong": len(wrong)}
    print(f"\n   The graders against {len(checked)} answers checked by hand ({len(wrong)} of them wrong)")
    for name, flagged in {"Grader": {k for k in checked if rows[k]["judge"] == "wrong"},
                          "Detectors": {k for k in checked if rows[k]["found"]},
                          "Both": {k for k in checked if rows[k]["bad"]}}.items():
        out[name] = {"caught": len(flagged & wrong), "false_alarms": len(flagged - wrong)}
        print(f"   {name:<12} caught {len(flagged & wrong)} of {len(wrong)}, false alarms {len(flagged - wrong)}")
    return out


def fingerprint(run):
    return hashlib.sha256(run["turns"][-1]["answer"].encode()).hexdigest()[:12]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--report", action="store_true")
    options = parser.parse_args()
    versions = list(load(DATA / "versions.json"))
    if not options.report:
        if not gemini_key():
            raise SystemExit("No Gemini key found. Paste it into config.json, or keep Lumen-AI on the Desktop.")
        RESULTS.mkdir(exist_ok=True)
        run_agents(options.repeats, versions)
    runs, cases = recorded()
    if not runs:
        raise SystemExit("Nothing recorded yet. Run \"Run agents live.bat\" first.")
    grades = load(RESULTS / f"live_judge_{MODEL}.json", {}) if options.report else grade(cases)
    runs = {k: r for k, r in runs.items() if k in grades}
    rows = summarise(runs, cases, grades)
    out = show(rows, versions)
    out["graders"] = check_graders(runs, rows)
    save(RESULTS / "live_report.json", {**out, "answers": rows})
    tracing.export([tracing.trace(k, r, [{"name": "grader", "label": rows[k]["judge"], "why": rows[k]["reason"]}]
                                  + [{"name": f["kind"], "label": "failed", "why": f["detail"]} for f in rows[k]["found"]])
                    for k, r in runs.items()], RESULTS / "traces.jsonl")
    print("\nSaved to results/live_report.json, with every step in results/traces.jsonl")


if __name__ == "__main__":
    main()
