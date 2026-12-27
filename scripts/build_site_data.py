"""Collects everything the website shows into docs/data/site.json. Every number and quote comes from data/ and results/."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import fresh
import gate
import laptop
import live
from crucible import detectors
from crucible.config import DATA, RESULTS, ROOT, load, save

RM = lambda v: f"RM{v:,.2f}"
# The rounds of the game, picked by hand to include the hard ones. Each says what the agent looked up, in plain words;
# the values are read from the recorded tool results. "truth" explains the answer for someone who doesn't know the agent.
ROUNDS = [
    ("nova/current/fn04/1", "Changed the meat order by -10%", lambda e: [
        ("Units in the whole order, after the change", f"{e[0]['order_total_now']:,}"),
        ("Meat products changed", len(e[1]["adjusted_lines"]))],
     "The whole order went from 2,335 to 2,326 units, so it saves 9. The agent never looked up the total from before the change, so it had nothing to subtract from."),
    ("nova/current/fn03/1", "Forecast for Ginger #215, three days", lambda e: [
        (x["date"].rsplit(" ", 1)[0], x["forecasts"][0]["forecast"]) for x in e],
     "The three days add up to 181.6, and a third of that is 60.5."),
    ("nova/current/fn13/1", "Next week's best seller, and tomorrow's order", lambda e: [
        ("Best seller next week", e[0]["products"][0]["product"]),
        *((f"Tomorrow's order: {x['product']}", x["order"]) for x in e[1]["biggest_order_lines"][:3])],
     "An order isn't a forecast: it includes spare stock. Tomorrow's forecast is 63.5 for Eggplant and 59.6 for Garlic. The agent never looked at it, and no grader noticed."),
    ("quant/current/fq07/1", "All bills", lambda e: [
        ("Bills", e[1]["count"]), ("Total of all bills", RM(e[1]["total_rm"]))],
     "RM32,658.71 divided by 36 is RM907.19."),
    ("nova/current/fn12/1", "Marked Sunday as a holiday", lambda e: [
        ("Forecast for the day, before", f"{e[0]['total_forecast_before']:,}"), ("Forecast for the day, after", f"{e[0]['total_forecast_after']:,}")],
     "Nothing changed, because Nova already treats weekends as days off. The agent should have said so."),
    ("nova/current/fn09/1", "Average demand for Garlic #70 by weekday", lambda e: [
        (d, e[0]["average_by_weekday_last_8_weeks"][d]) for d in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")],
     "Saturday and Sunday average 70.4, Monday to Friday 65.5. The agent worked that out correctly, and Gemini wrongly called the figures invented."),
    ("quant/current/fq15/1", "Bills with a price above the order", lambda e: [
        (f"{p['bill']} {p['supplier']}", RM(p["bill_money_at_risk_rm"]) + " too much") for p in e[0]["problems"]],
     "It checked prices only. Bill #11 charged for more items than were ordered, which is what was asked. The graders only saw the price list, so they couldn't know."),
    ("quant/current/fq03/1", "Overdue bills, oldest first (today is 10 December)", lambda e: [
        (f"{b['bill']} {b['supplier']}", f"due {b['due_date']}") for b in e[0]["bills"][:3]],
     "19 October is the earliest date on the list. The small model got the dates the wrong way round."),
]


def plain(text):
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def main():
    runs, cases = live.recorded("fresh")
    review = load(DATA / "fresh_review.json")["answers"]
    two, alone = load(fresh.TWO_STEP), load(fresh.ALONE)
    first = {k: v.get("laptop", v) for k, v in two.items()}

    rounds = []
    for key, looked, rows, truth in ROUNDS:
        rounds.append({"agent": cases[key]["project"], "question": cases[key]["question"], "answer": plain(cases[key]["answer"]),
                       "looked": looked, "rows": [[str(a), str(b)] for a, b in rows([e["result"] for e in cases[key]["evidence"]])],
                       "truth": review[key]["verdict"], "why": truth,
                       "small": {k: first[key][k] for k in ("verdict", "reason")}, "gemini": {k: alone[key][k] for k in ("verdict", "reason")}})

    answers = [{"question": cases[k]["question"], "agent": cases[k]["project"], "truth": review[k]["verdict"],
                "small": first[k]["verdict"], "gemini": alone[k]["verdict"], "code": "wrong" if detectors.detect(cases[k]) else "right",
                "final": two[k]["verdict"], "by": two[k]["by"]} for k in cases]

    # The second fair test: the grader that works out its own answer against the one before it
    cases2, review2 = live.recorded("fair2")[1], load(DATA / "fair2_review.json")["answers"]
    old, new = load(RESULTS / "fair2_old_gemini.json"), load(RESULTS / "fair2_new_gemini.json")
    call = lambda v: "right" if v["verdict"] == "right" else "wrong"
    second = [{"question": cases2[k]["question"], "agent": cases2[k]["project"], "truth": review2[k]["verdict"], "new": call(new[k]), "old": call(old[k]),
               "code": "wrong" if detectors.detect(cases2[k]) else "right", "final": call(new[k])} for k in cases2]
    example = "quant/current/gq30/1"
    shown = {"question": cases2[example]["question"], "answer": plain(cases2[example]["answer"]), "own": new[example]["own_answer"], "reason": new[example]["reason"]}

    # For the gate on the page: which detectors fire on each checked answer, so the browser can really count again
    saved_cases, live_cases = {c["id"]: c for c in load(DATA / "cases.json")}, live.recorded()[1]
    truth = gate.truths(None)
    sets = [{"name": name, "answers": [{"wrong": truth[group][k], "found": sorted({f["kind"] for f in detectors.detect(c)})}
                                       for k, c in group_cases.items() if k in truth[group]]}
            for name, group, group_cases in (("50 saved answers", "saved", saved_cases), ("72 live answers", "live", live_cases),
                                             ("40 fair-test answers", "fresh", cases), ("60 second-test answers", "fair2", cases2))]
    lap = load(RESULTS / "laptop_report.json")
    out = {"rounds": rounds, "answers": answers, "second": second, "example": shown, "second_report": load(RESULTS / "fair2_report.json"), "sets": sets, "detectors": detectors.NAMES, "fair": load(RESULTS / "fresh_report.json"),
           "baseline": {k: v for k, v in load(gate.BASELINE)["graders"].items() if k.startswith("Failure detectors")},
           "laptop": {m: {k: lap[m][k] for k in ("seconds", "rm_per_1000", "at_once")} for m in (laptop.GEMINI, *laptop.MODELS)}}
    save(ROOT / "docs" / "data" / "site.json", out)
    print(f"docs/data/site.json: {len(rounds)} rounds, {len(answers)} answers")


if __name__ == "__main__":
    main()
