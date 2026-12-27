"""Lets the grader look something up with an agent's own tools. Started by crucible/investigate.py with the project's
own Python, and kept open: one JSON request per line in, one JSON answer per line out.

Only tools that read are allowed. Every lookup gets a fresh copy of the agent. If the agent changed something before it
answered, the lookup is done twice: as things were before, and after the same changes.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
READS = {"nova": {"list_products", "get_forecast", "draft_order", "explain_forecast", "rank_products", "morning_briefing", "stock_suggestions"},
         "quant": {"overview", "find_bills", "get_bill", "problems", "supplier_summary", "payment_plan", "spending"}}
CHANGES = {"adjust_order", "mark_event", "set_stock", "set_status"}


def answer(make, which, request):
    if request["tool"] not in READS[which]:
        return {"error": "This tool can't be used for checking."}
    if not isinstance(request["args"], dict):
        return {"error": "The settings weren't readable."}
    # a setting takes one value; with a list the tools would silently find nothing
    request["args"] = {k: v[0] if isinstance(v, list) and len(v) == 1 else v for k, v in request["args"].items()}
    if any(isinstance(v, list) for v in request["args"].values()):
        return {"error": "Each setting takes one value. Use a separate lookup for each value."}
    # a number written as text is still that number for these settings
    args = {k: float(v) if k in ("cash", "amount") and isinstance(v, str) and v.replace(".", "", 1).isdigit() else v
            for k, v in request["args"].items() if v not in ("", None)}
    changes = [s for s in request["steps"] if s["tool"] in CHANGES]
    out = {}
    for name, first in ((("result", []),) if not changes else (("before the agent's changes", []), ("after the agent's changes", changes))):
        helper = make()
        for step in first:
            helper.run_tool(step["tool"], step["args"])
        out[name] = helper.run_tool(request["tool"], args)
    return out


def main():
    which, project = sys.argv[1:]
    talk, sys.stdout = sys.stdout, sys.stderr  # anything the project prints must not end up between the answers
    sys.path[0] = project
    sys.path.append(str(ROOT))
    from crucible import run_agent

    class NoModel:
        generate = None
    make = {"nova": run_agent.nova, "quant": run_agent.quant}[which](NoModel)[1]
    print("ready", file=talk, flush=True)
    for line in sys.stdin:
        try:
            reply = answer(make, which, json.loads(line))
        except Exception as problem:  # one bad lookup must not end the whole run
            reply = {"error": f"{type(problem).__name__}: {problem}"[:200]}
        print(json.dumps(reply, ensure_ascii=False, default=str), file=talk, flush=True)


if __name__ == "__main__":
    main()
