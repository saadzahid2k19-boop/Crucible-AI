"""Can a small model on this laptop do Gemini's grading job? Compares them on right and wrong calls, speed and cost.

Run:  python laptop.py             grade the 122 answers with each small model, then the speed test, then the comparison
                                   (or "Grade on laptop.bat")
      python laptop.py --report    only show the comparison again
Safe to stop and run again: it carries on where it was. The agents aren't asked anything and Gemini isn't used.
"""
import argparse
import time
from concurrent.futures import ThreadPoolExecutor
from statistics import median

import live
from crucible import checks, detectors, judge, serve
from crucible.config import DATA, LABELS, RESULTS, load, save
from report import compare, kappa

MODELS = ["qwen3:8b", "qwen3.5:4b"]
GEMINI = live.MODEL
AT_ONCE = [1, 2, 4]


def file_for(model):
    return RESULTS / f"laptop_{model.replace(':', '-')}.json"


def all_cases():
    """The 50 saved answers and the live ones, under their own ids."""
    return {**{c["id"]: c for c in load(DATA / "cases.json")}, **live.recorded()[1]}


def run(model, cases, card):
    out = file_for(model)
    kept = load(out, {})
    done = {k: v for k, v in kept.get("verdicts", {}).items() if k in cases and v["prompt"] == judge.fingerprint(cases[k])}
    left = [k for k in cases if k not in done]
    result = {**kept, "model": model, "verdicts": done}
    print(f"\n{model}: {len(done)} of {len(cases)} already graded.", flush=True)
    if left:
        with serve.Server(parallel=1, context=8192) as server:
            share = server.load(model)
            print(f"   Loaded, {share:.0%} on the graphics card (Ollama {server.version}).", flush=True)
            if share < 0.99:
                print("   Skipped: it doesn't fit on the card, so it would be slow and heat up the processor.\n"
                      "   Close games, browsers and other heavy apps, then run this again.")
                return
            result.update(ollama=server.version)
            for n, key in enumerate(left, 1):
                card.rest()
                started = time.time()
                verdict = server.grade(cases[key], model)
                watts, heat = card.since(started)
                done[key] = {**verdict, "watts": watts, "heat": heat}
                save(out, result)
                if n % 10 == 0 or n == len(left):
                    print(f"   {n:3} of {len(left)}   about {median(v['seconds'] for v in done.values()):.1f}s each"
                          + (f"   card {heat:.0f}°C" if heat else ""), flush=True)
    if "at_once" not in result:
        result["at_once"] = speed_test(model, cases, card)
        save(out, result)


def speed_test(model, cases, card):
    """The same 12 shorter answers, sent 1, 2 and 4 at a time: how many can the laptop grade in a minute?"""
    short = sorted((k for k in cases), key=lambda k: len(judge.build_prompt(cases[k])))[:len(cases) // 2]
    chosen = [cases[k] for k in short[::max(1, len(short) // 12)][:12]]
    print("   Speed test: grading several at once...", flush=True)
    rows = []
    with serve.Server(parallel=max(AT_ONCE), context=4096) as server:
        share = server.load(model)
        if share < 0.99:
            print("   Skipped: four at once don't fit on the card.")
            return rows
        server.grade(chosen[0], model)  # warm up, so the first round isn't slower for that reason alone
        for at_once in AT_ONCE:
            card.rest()
            started = time.time()
            with ThreadPoolExecutor(at_once) as pool:
                waits = [v["seconds"] for v in pool.map(lambda c: server.grade(c, model), chosen)]
            took = time.time() - started
            rows.append({"at_once": at_once, "per_minute": round(60 * len(chosen) / took, 1), "wait": round(median(waits), 1)})
            print(f"      {at_once} at a time: {rows[-1]['per_minute']:.0f} a minute", flush=True)
    return rows


def known():
    """What is really right (False) and wrong (True), as far as it was checked. Returns the 50 and the live answers."""
    key, review = load(DATA / "key.json"), load(DATA / "review.json", {})
    saved = {i: bool(k["altered"]) or review.get(i, {}).get("verdict") == "wrong" for i, k in key.items()
             if review.get(i, {}).get("verdict") != "either"}
    runs = live.recorded()[0]
    checked = load(DATA / "live_review.json", {}).get("answers", {})
    return saved, {k: r["verdict"] == "wrong" for k, r in checked.items()
                   if k in runs and r["answer"] == live.fingerprint(runs[k])}


def cost(model, verdicts, prices):
    """RM for 1,000 answers: Gemini's paid price, or the electricity the graphics card used."""
    n = len(verdicts)
    if model == GEMINI:
        p = prices[GEMINI]
        usd = sum(v["tokens_in"] * p["usd_per_million_in"] + v["tokens_out"] * p["usd_per_million_out"] for v in verdicts) / 1e6
        return usd / n * 1000 * prices["rm_per_usd"]
    used = [v["watts"] * v["seconds"] for v in verdicts if v.get("watts")]
    return sum(used) / len(used) * 1000 / 3.6e6 * prices["electricity_rm_per_kwh"] if used else None


def report():
    cases = all_cases()
    gemini = {**load(RESULTS / f"judge_{GEMINI}.json", {}), **load(RESULTS / f"live_judge_{GEMINI}.json", {})}
    graders = {GEMINI: gemini, **{m: load(file_for(m), {}).get("verdicts", {}) for m in MODELS}}
    graders = {m: {k: v for k, v in g.items() if k in cases} for m, g in graders.items()}
    for m, g in graders.items():
        if g and len(g) < len(cases):
            print(f"   {m} has graded only {len(g)} of {len(cases)}, so it's left out. Run \"Grade on laptop.bat\" again.")
    graders = {m: g for m, g in graders.items() if len(g) == len(cases)}
    if len(graders) < 2:
        raise SystemExit("Nothing to compare yet. Run \"Grade on laptop.bat\" first.")
    # "none" means the model gave no usable verdict: not a catch, and never counted as agreeing
    wrong = {m: {k: v["verdict"] == "wrong" for k, v in g.items()} for m, g in graders.items()}
    code = {k: bool(detectors.detect(c) or (k in load(DATA / "key.json") and checks.check(c))) for k, c in cases.items()}
    saved, fresh = known()
    you = {i: v["verdict"] == "wrong" for i, v in load(LABELS, {}).items() if v["verdict"] in ("right", "wrong")}
    prices, out = load(DATA / "prices.json"), {}

    print(f"\n   {'':<24}{'50 saved answers':<30}{'72 live answers' if len(fresh) == 72 else 'live answers'}")
    print(f"   {'grader':<24}{'caught':<14}{'false alarms':<16}{'caught':<14}{'false alarms':<16}same verdict as Gemini")
    for m, g in graders.items():
        a, b = compare(saved, wrong[m]), compare(fresh, wrong[m])
        both = [(wrong[GEMINI][k], wrong[m][k]) for k in cases if g[k]["verdict"] != "none"]
        same = sum(x == y for x, y in both)
        out[m] = {"saved": a, "live": b, "same_as_gemini": same, "kappa_gemini": kappa(both), "answers": len(cases),
                  "no_verdict": sum(v["verdict"] == "none" for v in g.values()), "you": compare(you, wrong[m]) if you else None,
                  "live_with_code": compare(fresh, {k: wrong[m][k] or code[k] for k in fresh}),
                  "seconds": median(v["seconds"] for v in g.values()), "rm_per_1000": cost(m, list(g.values()), prices)}
        agree = "" if m == GEMINI else f"{same} of {len(cases)} (kappa {out[m]['kappa_gemini']:.2f})"
        print(f"   {m:<24}{a['wrong_caught']:>2} of {a['wrong_total']:<8}{a['false_alarms']:>2} of {a['right_total']:<10}"
              f"{b['wrong_caught']:>2} of {b['wrong_total']:<8}{b['false_alarms']:>2} of {b['right_total']:<10}{agree}")
    print("\n   Together with the free failure detectors, on the live answers")
    for m in graders:
        c = out[m]["live_with_code"]
        print(f"   {m:<24}{c['wrong_caught']:>2} of {c['wrong_total']} caught, {c['false_alarms']} false alarms")
    if you:
        print(f"\n   Agreement with your {len(you)} blind marks")
        for m in graders:
            y = out[m]["you"]
            print(f"   {m:<24}{y['agree']:>2} of {y['answers']}   kappa {y['kappa']:.2f}")
    print("\n   Speed and cost\n   " + f"{'grader':<24}{'one answer':<14}{'1,000 answers':<18}no usable verdict")
    for m in graders:
        rm = out[m]["rm_per_1000"]
        print(f"   {m:<24}{out[m]['seconds']:>5.1f}s        {'RM' + format(rm, '.2f') if rm is not None else 'not measured':<18}"
              f"{out[m]['no_verdict']}")
    print("   Gemini at its paid price (you use the free tier); the laptop as electricity for the graphics card only.")
    print("\n   Answers graded per minute, sent several at once")
    for m in graders:
        rows = [] if m == GEMINI else load(file_for(m)).get("at_once", [])
        out[m]["at_once"] = rows
        if rows:
            print(f"   {m:<24}" + "     ".join(f"{r['at_once']} at once: {r['per_minute']:.0f}" for r in rows))
    heat = [v["heat"] for m in graders if m != GEMINI for v in graders[m].values() if v.get("heat")]
    if heat:
        out["hottest"] = max(heat)
        print(f"\n   Hottest the graphics card got: {max(heat):.0f}°C")
    save(RESULTS / "laptop_report.json", out)
    print("\nSaved to results/laptop_report.json")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", action="store_true")
    if not parser.parse_args().report:
        cases, card = all_cases(), serve.Card()
        for model in MODELS:
            try:
                run(model, cases, card)
            except serve.ServeError as problem:
                print(f"\n   {model} stopped: {problem}\n   What's done is saved.")
    report()


if __name__ == "__main__":
    main()
