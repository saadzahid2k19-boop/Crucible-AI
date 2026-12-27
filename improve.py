"""Tries out the grader that looks things up itself (crucible/investigate.py).

Run:  python improve.py            grade answers whose truth is known, then let Nova and Quant answer 60 new questions
                                   (or "Improve grader.bat"). The new answers are only recorded, not graded yet
      python improve.py --report   show the practice scores again
      python improve.py --fair     the second fair test: grade the 60 new answers with the old and the new grader,
                                   without showing the verdicts (or "Second fair test.bat")
      python improve.py --compare   the result of the second fair test, against the marks in data/fair2_review.json
Safe to stop and run again: it carries on where it was.
"""
import argparse
import json
import time
from statistics import median

import gate
import live
from crucible import gemini, investigate, judge
from crucible.config import DATA, RESULTS, gemini_key, load, save
from report import compare

GEMINI = live.MODEL
NEW = "gemini-3.5-flash-lite"  # another model than the one that wrote the answers, with its own free limit of 500 requests a day
PACE = 4.3  # seconds from one request to the next, to stay under 15 a minute
last = [0.0]


def ask_gemini(system, prompt, schema):
    """One JSON reply from Gemini, at a steady pace, waiting when it's busy or the free limit is reached."""
    for attempt in range(5):
        time.sleep(max(0, last[0] + PACE - time.time()))
        started = last[0] = time.time()
        try:
            reply = gemini.generate([{"role": "user", "parts": [{"text": prompt}]}], system, json_schema=schema, temperature=0, models=[NEW],
                                    thinking={"thinkingLevel": "medium"}, timeout=150)
            value, call = json.loads(gemini.text_of(reply)), gemini.last_calls[-1]
            value.update(seconds=time.time() - started, tokens_in=call["tokens_in"], tokens_out=call["tokens_out"])
            return value
        except (gemini.GeminiError, ValueError) as problem:
            if attempt == 4:
                raise SystemExit(f"\nStopped: {problem}\nWhat's done is saved. Run this again later to finish.")
            print(f"      {str(problem)[:80]}\n      waiting 60 seconds, then trying again", flush=True)
            time.sleep(60)


def keep(path, cases, fingerprint):
    return {k: v for k, v in load(path, {}).items() if k in cases and v["prompt"] == fingerprint(cases[k])}


def run(path, cases, fingerprint, grade, name):
    """Grades what isn't graded yet with one grader, saving after every answer."""
    done = keep(path, cases, fingerprint)
    left = [k for k in cases if k not in done]
    if left:
        print(f"\n{name}: {len(left)} answers...", flush=True)
    for n, key in enumerate(left, 1):
        done[key] = grade(cases[key])
        save(path, done)
        if n % 10 == 0 or n == len(left):
            print(f"   {n:3} of {len(left)}", flush=True)
    return done


def investigate_all(kind, cases):
    with investigate.Lookups() as lookups:
        run(RESULTS / f"{kind}_new_gemini.json", cases, investigate.fingerprint, lambda c: investigate.grade(c, ask_gemini, lookups), "New grader")


def practice():
    """32 answers whose truth is known: all 11 wrong ones, and 21 right ones, among them those a grader got wrong before."""
    truth = gate.truths(None)
    known = {**truth["fresh"], **{k: t for k, t in truth["live"].items() if t or "/current/" in k}}
    cases = {**live.recorded("fresh")[1], **live.recorded()[1]}
    hard = [f"{a}/current/{q}/1" for a, q in (("quant", "fq03"), ("quant", "fq11"), ("quant", "fq14"), ("quant", "fq17"), ("nova", "n06"),
                                              ("nova", "n07"), ("nova", "n11"), ("nova", "fn09"))]
    others = [k for k in known if not known[k] and k not in hard]
    chosen = [k for k in known if known[k]] + hard + others[::len(others) // 13][:13]
    return {k: known[k] for k in chosen}, {k: cases[k] for k in chosen}


def report():
    truth, cases = practice()
    old = {**load(RESULTS / "fresh_gemini.json", {}), **load(RESULTS / f"live_judge_{GEMINI}.json", {})}
    new = keep(RESULTS / "practice_new_gemini.json", cases, investigate.fingerprint)
    print(f"\n   Practice: {len(truth)} answers that were checked before, {sum(truth.values())} of them wrong\n")
    print(f"   {'':<16}mistakes caught   false alarms")
    for name, g in (("Old grader", old), ("New grader", new)):
        if all(k in g for k in truth):
            r = compare(truth, {k: g[k]["verdict"] != "right" for k in truth})
            print(f"   {name:<16}{r['wrong_caught']:>2} of {r['wrong_total']:<12}{r['false_alarms']:>2} of {r['right_total']}")
    print("\n   This is practice: the new grader was made because of these answers. The second fair test decides.")


def compare_fair():
    """Old and new grader on the 60 new answers, against marks that were saved before any verdict existed."""
    runs, cases = live.recorded("fair2")
    old = keep(RESULTS / "fair2_old_gemini.json", cases, judge.fingerprint)
    new = keep(RESULTS / "fair2_new_gemini.json", cases, investigate.fingerprint)
    review = load(DATA / "fair2_review.json", {}).get("answers", {})
    if not (len(old) == len(new) == len(cases) == len(review)) or any(r["answer"] != live.fingerprint(runs[k]) for k, r in review.items()):
        raise SystemExit("Not everything has been graded or checked yet. Run \"Second fair test.bat\" first.")
    truth = {k: r["verdict"] == "wrong" for k, r in review.items() if r["verdict"] != "either"}
    out = {"answers": len(cases), "checked": len(truth), "wrong": sum(truth.values()), "graders": {}}
    print(f"\n   Second fair test: {len(truth)} new answers, {out['wrong']} of them wrong ({len(cases) - len(truth)} arguable ones left out)\n")
    print(f"   {'':<16}mistakes caught   false alarms   seconds   requests")
    flags = {}
    for name, g in (("Old grader", old), ("New grader", new)):
        flags[name] = {k: g[k]["verdict"] != "right" for k in truth}
        r = out["graders"][name] = {**compare(truth, flags[name]), "seconds": median(v["seconds"] for v in g.values()),
                                    "requests": sum(v.get("requests", 1) for v in g.values())}
        print(f"   {name:<16}{r['wrong_caught']:>2} of {r['wrong_total']:<12}{r['false_alarms']:>2} of {r['right_total']:<8}{r['seconds']:>6.1f}{r['requests']:>11}")
    print("\n   Where a grader and the check disagree")
    for k, bad in truth.items():
        missed = [n for n, f in flags.items() if f[k] != bad]
        if missed:
            print(f"   {k} ({'wrong' if bad else 'right'}), not seen by: {', '.join(missed)}\n      {cases[k]['question']}")
    save(RESULTS / "fair2_report.json", out)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", action="store_true")
    parser.add_argument("--fair", action="store_true")
    parser.add_argument("--compare", action="store_true")
    options = parser.parse_args()
    if options.report:
        return report()
    if options.compare:
        return compare_fair()
    if not gemini_key():
        raise SystemExit("No Gemini key found. Paste it into config.json, or keep Lumen-AI on the Desktop.")
    if options.fair:
        cases = live.recorded("fair2")[1]
        if len(cases) < 60:
            raise SystemExit("The 60 new answers aren't complete yet. Run \"Improve grader.bat\" first.")
        run(RESULTS / "fair2_old_gemini.json", cases, judge.fingerprint, live.ask_gemini, "Old grader, Gemini")
        investigate_all("fair2", cases)
        print("\nDone. The verdicts are hidden on purpose: the answers get checked first, so that the test stays fair.\nTell Claude \"done\".")
    else:
        investigate_all("practice", practice()[1])
        report()
        if len(live.recorded("fair2")[1]) < 60:
            print("\nNow the new questions. Their answers are only recorded.")
            live.run_agents(1, ["current"], "fair2")
        print("\nDone. Tell Claude \"done\".")


if __name__ == "__main__":
    main()
