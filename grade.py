"""Grades the 50 answers with the AI grader and the automatic checks. Safe to stop and run again: it carries on.

Verdicts are not printed, so running this before you finish marking can't influence your marks.
Run:  python grade.py [model]      (or "Grade answers.bat")
"""
import sys
import time

from crucible import checks, gemini, judge
from crucible.config import DATA, RESULTS, gemini_key, load, save

MODEL = "gemini-3.1-flash-lite"


def main():
    model = sys.argv[1] if len(sys.argv) > 1 else MODEL
    cases = load(DATA / "cases.json")
    save(RESULTS / "checks.json", {c["id"]: checks.check(c) for c in cases})
    print("Automatic checks done.\n")
    if not gemini_key():
        raise SystemExit("No Gemini key found. Paste it into config.json, or keep Lumen-AI on the Desktop.")
    out = RESULTS / f"judge_{model}.json"
    now = {c["id"]: judge.fingerprint(c) for c in cases}
    done = {i: v for i, v in load(out, {}).items() if v.get("prompt") == now.get(i)}
    print(f"{len(done)} of {len(cases)} already graded.")
    waits = 0
    for n, case in enumerate(cases, 1):
        while case["id"] not in done:
            try:
                done[case["id"]] = judge.grade(case, model)
                save(out, done)
                waits = 0
                print(f"   {n:2} of {len(cases)}  graded in {done[case['id']]['seconds']:.1f}s")
                time.sleep(4)  # stays inside the free limit per minute
            except (gemini.GeminiError, ValueError) as problem:
                waits += 1
                if waits > 4:
                    raise SystemExit(f"\nStopped after {len(done)} of {len(cases)}: {problem}\n"
                                     "What's done is saved. Run this again later to finish.")
                print(f"   {n:2} of {len(cases)}  {str(problem)[:90]}\n      waiting 60 seconds, then trying again")
                time.sleep(60)
    print(f"\nDone. All {len(done)} answers graded by {model}.")


if __name__ == "__main__":
    main()
