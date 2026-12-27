"""The fair test: 40 new questions that no grader was improved on, graded by the two-step grader and by Gemini alone.

Run:  python fresh.py            ask, then grade. Verdicts stay hidden, so that the answers can be checked blind
      python fresh.py --report   compare the graders with the checked answers (needs data/fresh_review.json)
Safe to stop and run again: it carries on where it was.
"""
import argparse
from statistics import median

import live
from crucible import detectors, judge, serve, two_step
from crucible.config import DATA, RESULTS, gemini_key, load, save
from report import compare

SMALL = "qwen3.5:4b"
TWO_STEP, ALONE = RESULTS / "fresh_two_step.json", RESULTS / "fresh_gemini.json"


def still_good(path, cases):
    return {k: v for k, v in load(path, {}).items() if k in cases and v["prompt"] == judge.fingerprint(cases[k])}


def grade(cases):
    done = still_good(TWO_STEP, cases)
    left = [k for k in cases if k not in done]
    if left:
        print(f"\nTwo-step grader: {len(left)} answers, {SMALL} first...", flush=True)
        card = serve.Card()
        with serve.Server(parallel=1, context=8192) as server:
            if server.load(SMALL) < 0.99:
                raise SystemExit(f"{SMALL} doesn't fit on the graphics card right now. Close heavy apps and run this again.")
            for n, key in enumerate(left, 1):
                card.rest()
                done[key] = two_step.grade(cases[key], lambda c: server.grade(c, SMALL), live.ask_gemini)
                save(TWO_STEP, done)
                if n % 10 == 0 or n == len(left):
                    print(f"   {n:3} of {len(left)} graded", flush=True)
    # Gemini alone, to compare with. What the two-step grader already asked it isn't asked again
    alone = {**{k: v for k, v in done.items() if v["by"] == "gemini"}, **still_good(ALONE, cases)}
    left = [k for k in cases if k not in alone]
    if left:
        print(f"\nGemini alone, for comparison: {len(left)} answers...", flush=True)
    for n, key in enumerate(left, 1):
        alone[key] = live.ask_gemini(cases[key])
        save(ALONE, alone)
        if n % 10 == 0 or n == len(left):
            print(f"   {n:3} of {len(left)} graded", flush=True)
    save(ALONE, alone)


def report():
    runs, cases = live.recorded("fresh")
    both, alone = still_good(TWO_STEP, cases), still_good(ALONE, cases)
    review = load(DATA / "fresh_review.json", {}).get("answers", {})
    truth = {k: r["verdict"] == "wrong" for k, r in review.items()
             if k in both and k in alone and r["verdict"] != "either" and r["answer"] == live.fingerprint(runs[k])}
    if not truth:
        raise SystemExit("The answers haven't been checked yet. Tell Claude \"done\" first.")
    code = {k: bool(detectors.detect(cases[k])) for k in cases}
    small = {k: v.get("laptop", v)["verdict"] != "right" for k, v in both.items()}
    two, gem = ({k: v["verdict"] == "wrong" for k, v in g.items()} for g in (both, alone))
    sent = sum(v["by"] == "gemini" for v in both.values())
    out = {"checked": len(truth), "wrong": sum(truth.values()), "sent_to_gemini": sent, "answers": len(both), "graders": {}}
    print(f"\n   {len(truth)} new answers, checked before any verdict was seen: {sum(truth.values())} wrong\n")
    print(f"   {'':<34}wrong caught     false alarms")
    rows = {"Failure detectors (free)": code, f"{SMALL} alone": small, "Gemini alone": gem, "Two-step": two}
    rows.update({f"{name} + detectors": {k: g[k] or code[k] for k in truth} for name, g in (("Gemini", gem), ("Two-step", two))})
    for name, guess in rows.items():
        r = out["graders"][name] = compare(truth, guess)
        print(f"   {name:<34}{r['wrong_caught']:>2} of {r['wrong_total']:<10}{r['false_alarms']:>2} of {r['right_total']}")
    print(f"\n   Gemini requests: {sent} instead of {len(both)} ({1 - sent / len(both):.0%} fewer)")
    seconds = [v["seconds"] + v.get("laptop", {}).get("seconds", 0) for v in both.values()]
    out["seconds"] = {"two_step": median(seconds), "gemini": median(v["seconds"] for v in alone.values())}
    print(f"   Typical time per answer: two-step {out['seconds']['two_step']:.1f}s, Gemini alone {out['seconds']['gemini']:.1f}s")
    print("\n   The wrong answers")
    for k in [k for k in truth if truth[k]]:
        caught = [n for n, g in (("detectors", code), ("small model", small), ("Gemini", gem), ("two-step", two)) if g[k]]
        print(f"   {k}: {runs[k]['turns'][-1]['question']}\n      {review[k]['why']}\n      caught by: {', '.join(caught) or 'nobody'}")
    save(RESULTS / "fresh_report.json", out)
    print("\nSaved to results/fresh_report.json")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", action="store_true")
    if parser.parse_args().report:
        return report()
    if not gemini_key():
        raise SystemExit("No Gemini key found. Paste it into config.json, or keep Lumen-AI on the Desktop.")
    RESULTS.mkdir(exist_ok=True)
    live.run_agents(1, ["current"], "fresh")
    try:
        grade(live.recorded("fresh")[1])
    except serve.ServeError as problem:
        raise SystemExit(f"\nStopped: {problem}\nWhat's done is saved.")
    print("\nDone. The verdicts are hidden on purpose: the answers get checked first, so that the test stays fair.\n"
          "Tell Claude \"done\".")


if __name__ == "__main__":
    main()
