"""Compares the AI grader and the automatic checks with your marks.  Run:  python report.py  (or "Show results.bat")"""
import math
import textwrap

from crucible.config import DATA, LABELS, RESULTS, load, save
from crucible.rubric import KINDS


def kappa(pairs):
    """Agreement beyond luck: 0 is what guessing would give, 1 is perfect."""
    n = len(pairs)
    same = sum(a == b for a, b in pairs) / n
    p, q = sum(a for a, _ in pairs) / n, sum(b for _, b in pairs) / n
    luck = p * q + (1 - p) * (1 - q)
    return 1.0 if luck == 1 else round((same - luck) / (1 - luck), 4) + 0.0


def interval(k, n, z=1.96):
    """The range the true rate probably lies in (Wilson, 95%)."""
    middle, spread = (k / n + z * z / (2 * n)), z * math.sqrt(k / n * (1 - k / n) / n + z * z / (4 * n * n))
    return (middle - spread) / (1 + z * z / n), (middle + spread) / (1 + z * z / n)


def compare(truth, guess):
    """Both map an answer's id to True if it is wrong. Counts only the answers that both have."""
    ids = [i for i in truth if i in guess]
    pairs = [(truth[i], guess[i]) for i in ids]
    agree, wrong = sum(a == b for a, b in pairs), [g for t, g in pairs if t]
    right = [g for t, g in pairs if not t]
    return {"answers": len(ids), "agree": agree, "agreement": agree / len(ids), "range": interval(agree, len(ids)),
            "kappa": kappa(pairs), "wrong_caught": sum(wrong), "wrong_total": len(wrong),
            "false_alarms": sum(right), "right_total": len(right)}


def line(name, r):
    return (f"   {name:<28}{r['agree']:>3} of {r['answers']:<4}{r['agreement']:>5.0%}   {r['kappa']:>5.2f}     "
            f"{r['wrong_caught']:>2} of {r['wrong_total']:<5}  {r['false_alarms']:>2} of {r['right_total']}")


def main():
    cases, key = load(DATA / "cases.json"), load(DATA / "key.json")
    quick = load(DATA / "quick.json")
    labels = load(LABELS, {})
    you = {i: v["verdict"] == "wrong" for i, v in labels.items() if v["verdict"] in ("right", "wrong")}
    if len(labels) < len(quick):
        raise SystemExit(f"You've marked {len(labels)} of {len(quick)} answers. Finish with \"Mark answers.bat\" first.")
    if len(you) < 0.75 * len(quick):
        raise SystemExit(f"{len(labels) - len(you)} of your {len(quick)} marks are \"not sure\", which leaves too few to compare. "
                         "Open \"Mark answers.bat\" and change the ones you can.")
    found = load(RESULTS / "checks.json", {})
    graders = {p.stem.removeprefix("judge_"): load(p) for p in sorted(RESULTS.glob("judge_*.json"))}
    if not found or not graders:
        raise SystemExit("Run \"Grade answers.bat\" first.")
    code = {i: bool(p) for i, p in found.items()}
    out = {"marked": len(you), "not_sure": len(labels) - len(you), "wrong": sum(you.values()), "graders": {}}
    print(f"You marked {len(you)} answers: {len(you) - sum(you.values())} right, {sum(you.values())} wrong"
          + (f" ({out['not_sure']} not sure, left out)" if out["not_sure"] else "") + ".\n")
    print("   Compared with your marks    agrees          beyond    wrong answers  false")
    print("                                               luck      caught         alarms")
    rows = {"Automatic checks": code}
    for model, verdicts in graders.items():
        rows[model] = {i: v["verdict"] == "wrong" for i, v in verdicts.items()}
        rows["   with the checks"] = {i: w or code[i] for i, w in rows[model].items()}
    for name, guess in rows.items():
        out["graders"][name.strip()] = compare(you, guess)
        print(line(name, out["graders"][name.strip()]))

    altered = [i for i, k in key.items() if k["altered"]]
    # After the blind marking: planted mistakes are known to be wrong, and data/review.json holds what was decided on
    # the answers looked at again. This is reported separately and never replaces the blind agreement above.
    review = load(DATA / "review.json", {})
    settled = {**you, **{i: True for i in altered if i in you},
               **{i: r["verdict"] == "wrong" for i, r in review.items() if i in you}}
    settled = {i: w for i, w in settled.items() if review.get(i, {}).get("verdict") != "either"}
    print(f"\n   After review ({len(settled)} answers; {len(you) - len(settled)} could be either, left out)")
    out["after_review"] = {}
    for name, guess in {"Your first marks": you, **rows}.items():
        out["after_review"][name.strip()] = compare(settled, guess)
        print(line(name, out["after_review"][name.strip()]))

    seen = [i for i in altered if i in quick]
    out["altered"] = {"total": len(altered), "you": sum(you.get(i, False) for i in seen), "you_saw": len(seen),
                      **{name.strip(): sum(g.get(i, False) for i in altered) for name, g in rows.items()}}
    print(f"\n   Mistakes put in on purpose. You caught {out['altered']['you']} of the {len(seen)} you were shown.")
    for name in rows:
        print(f"   {name:<28}{out['altered'][name.strip()]:>3} of {len(altered)}")

    by_id = {c["id"]: c for c in cases}
    out["disagreements"] = []
    for model, verdicts in graders.items():
        for i, v in verdicts.items():
            if i in you and (v["verdict"] == "wrong") != you[i]:
                out["disagreements"].append({"id": i, "source": key[i]["source"], "altered": key[i]["altered"], "grader": model,
                                             "question": by_id[i]["question"], "you": labels[i], "judge": v, "checks": found[i]})
    print(f"\n   You and the grader disagree on {len(out['disagreements'])}:")
    for d in out["disagreements"]:
        why = KINDS.get(d["you"].get("kind"), "")
        print(f"\n   {d['id']}  {d['question']}\n      you: {d['you']['verdict']}{f' ({why.lower()})' if why else ''}")
        print(textwrap.fill(f"grader: {d['judge']['verdict']}. {d['judge']['reason']}", 95, initial_indent=" " * 6,
                            subsequent_indent=" " * 14))
    save(RESULTS / "report.json", out)
    print("\nSaved to results/report.json")


if __name__ == "__main__":
    main()
