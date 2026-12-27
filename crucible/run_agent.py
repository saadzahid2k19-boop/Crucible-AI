"""Runs Nova or Quant on a list of questions and records every step. Started by live.py with the project's own Python.

usage: python crucible/run_agent.py nova|quant <project folder> <file to save to> <questions file> <repeats> <version> [<version> ...]

Nothing in Nova or Quant is changed: their code is imported, their instructions are swapped in memory only, and Quant
works on a throwaway copy of its made-up sample business. Every request goes to one fixed Gemini model, so that a
difference between two versions comes from the instructions and not from another model stepping in.
"""
import hashlib
import json
import shutil
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODEL = "gemini-3.1-flash-lite"
GAP = 4.5  # seconds between requests, to stay inside the free limit per minute


def instructions(original, change):
    """The agent's instructions in one version."""
    if "replace_all" in change:
        return change["replace_all"]
    return original + ("\n" + change["add"] if change.get("add") else "")


class Recorder:
    """Stands in for the agent's own generate(): one fixed model, a steady pace, and a note of every request."""

    def __init__(self, gemini, sleep=time.sleep):
        self.gemini, self.sleep, self.steps, self.last = gemini, sleep, [], 0.0

    def generate(self, contents, system="", tools=None, thinking=None, **_):
        for attempt in range(5):
            self.sleep(max(0.0, self.last + GAP - time.time()))
            self.last = started = time.time()
            try:
                reply = self.gemini.generate(contents, system, tools, models=[MODEL], thinking=thinking)
            except self.gemini.GeminiError as problem:
                if attempt == 4 or "refused" in str(problem) or "needs a free" in str(problem):
                    raise
                print(f"      {str(problem)[:80]}\n      waiting 60 seconds, then trying again", flush=True)
                self.sleep(60)
                continue
            call = self.gemini.last_calls[-1]
            self.steps.append({"type": "chat", "start": started, "end": time.time(), "model": MODEL,
                               "tokens_in": call.get("tokens_in", 0), "tokens_out": call.get("tokens_out", 0)})
            return reply

    def watch(self, helper):
        """Notes every tool the agent runs, with its settings, its result and how long it took."""
        real = helper.run_tool

        def run_tool(name, args):
            started = time.time()
            result = real(name, args)
            self.steps.append({"type": "tool", "start": started, "end": time.time(), "tool": name, "args": args, "result": result})
            return result
        helper.run_tool = run_tool
        return helper


def nova(recorder):
    from nova import agent, forecast as fc
    from nova.data import load_sales
    from nova.ordering import load_waste_test
    sales, future, saved, waste = load_sales(), fc.load_future(), fc.load_model(), load_waste_test()
    store = int(sorted(sales.loc[sales["shown"], "store_nbr"].unique())[0])
    agent.generate = recorder.generate
    return agent, lambda: agent.Planner(sales, future, saved["model"], store, waste)


def quant(recorder):
    from quant import assistant, evals, store
    original = evals.build_test_business()
    assistant.generate = recorder.generate

    def make():
        copy = original.with_name("case.db")
        shutil.copy(original, copy)  # approving or paying a bill changes the data: every question starts afresh
        store.DATABASE = copy
        return assistant.Assistant(today=date(2026, 12, 10))  # the day the sample business was made for
    return assistant, make


def run(which, out, repeats, versions, recorder, setup, questions, changes, prepare=None):
    module, make = setup(recorder)
    original = module.SYSTEM
    done = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
    jobs = [(n, q, v) for n in range(1, repeats + 1) for q in questions for v in versions]
    for number, (repeat, question, version) in enumerate(jobs, 1):
        module.SYSTEM = instructions(original, changes[version].get(which, {}))
        print_of = hashlib.sha256((module.SYSTEM + json.dumps(question)).encode()).hexdigest()[:12]
        key = f"{which}/{version}/{question['id']}/{repeat}"
        if done.get(key, {}).get("prompt") == print_of:
            continue
        recorder.steps = []
        helper, turns, answer = recorder.watch(make()), [], ""
        for turn in question["turns"]:
            first = len(recorder.steps)
            answer = helper.ask(turn)
            turns.append({"question": turn, "answer": answer, "steps": recorder.steps[first:]})
        done[key] = {"agent": which, "version": version, "question": question["id"], "repeat": repeat, "prompt": print_of,
                     "turns": turns}
        temporary = out.with_suffix(".tmp")
        temporary.write_text(json.dumps(done, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
        temporary.replace(out)
        tools = ", ".join(s["tool"] for t in turns for s in t["steps"] if s["type"] == "tool") or "no tools"
        print(f"   {number:3} of {len(jobs)}  {question['id']}  {version:<8} {tools}", flush=True)
    module.SYSTEM = original


def main():
    which, project, out, questions, repeats, *versions = sys.argv[1:]
    sys.path[0] = project           # the project's own folder first, Crucible's last
    sys.path.append(str(ROOT))
    from crucible import gemini
    read = lambda name: json.loads((ROOT / "data" / name).read_text(encoding="utf-8"))
    try:
        run(which, Path(out), int(repeats), versions, Recorder(gemini), {"nova": nova, "quant": quant}[which],
            read(questions)[which], read("versions.json"))
    except gemini.GeminiError as problem:
        raise SystemExit(f"\nStopped: {problem}\nWhat's done is saved. Run this again later to finish.")


if __name__ == "__main__":
    main()
