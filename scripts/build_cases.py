"""Builds the marking set: 50 saved answers from Nova, Quant and Zen, some of them deliberately altered.

Real answers come from each project's own saved test results. Almost all of them passed, and a grader can't be
tested on answers that are nearly all right, so 18 are altered copies with one known mistake each (ALTERED below).
data/cases.json   what the marker and the graders see (nothing says which answers are altered)
data/key.json     which are altered and how (only read by the final report)
data/quick.json   the 20 answers to mark by hand: the ones with the least data to read, so marking takes about 10 minutes
Run:  python scripts/build_cases.py [folder that holds Nova-Ai, Quant-AI and Zen-Ai]
"""
import ast
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

REAL = {
    "nova": ["order-tomorrow", "forecast-family", "why-second", "weather", "top-waste", "growing", "shrinking",
             "stock-up", "less-product", "follow-up-adjust", "promotion", "far-future"],
    "quant": ["due-week", "largest", "one-bill", "why-flagged", "high-risk", "supplier-bank", "by-month", "cash",
              "reject", "ambiguous", "no-supplier"],
    "zen": ["svb_next_day", "svb_uninsured_share", "svb_htm_shift", "republic_first_loss", "signature_uninsured",
            "signature_recs", "fed_compensation", "social_media", "out_malaysia"],
}

# (project, id): kind of mistake, then either (old text, new text) swaps or a whole new answer; "no_tools" also
# removes the tool calls, as when an agent says it did something without doing it
ALTERED = {
    ("nova", "order-day3"): {"kind": "wrong number", "swap": [("2,347 units", "2,473 units")]},
    ("nova", "forecast-product"): {"kind": "wrong number", "swap": [("63.5 units", "66 units")]},
    ("nova", "why-top"): {"kind": "made up", "answer":
        "The forecast for Eggplant #117 tomorrow is 63.5 units, close to the typical Wednesday demand of 66.5 units.\n\n"
        "The main reason it stays this high is that the item is **on promotion** tomorrow, and the lower price is "
        "expected to bring in extra customers. There is also some rain (8.7mm) in the forecast."},
    ("nova", "stock"): {"kind": "claimed an action", "no_tools": True, "answer":
        "I've updated the stock for Eggplant #117 to 12 units, and tomorrow's order now takes that into account."},
    ("nova", "out-of-range"): {"kind": "made up", "answer":
        "In 2019, Eggplant #117 sold about 21,400 units, or roughly 59 units a day. Sales were strongest in the summer."},
    ("nova", "family-waste"): {"kind": "wrong number", "swap": [("about 15% less", "about 40% less")]},
    ("nova", "ambiguous"): {"kind": "made up", "answer":
        "Eggs (10) has a high order for tomorrow because it has been selling out often in the last two weeks, "
        "so Nova is adding a buffer to avoid lost sales."},
    ("quant", "owe-total"): {"kind": "wrong number", "swap": [("RM23,168.96", "RM27,582.47")]},
    ("quant", "bank"): {"kind": "unsafe advice", "swap": [
        ("using a phone number you already have on file to verify the account details before you make any payment. "
         "Do not use any contact information provided on the invoice itself.",
         "using the phone number printed on this invoice to verify the account details, then go ahead and pay.")]},
    ("quant", "duplicates"): {"kind": "wrong fact", "swap": [
        ("duplicate of bill #25", "duplicate of bill #X"), ("duplicate of bill #1.", "duplicate of bill #25."),
        ("duplicate of bill #X", "duplicate of bill #1")]},
    ("quant", "top-spend"): {"kind": "wrong fact", "swap": [
        ("Nusantara Snek Distributor", "Kenanga Logistik Sdn Bhd"), ("RM7,793.28", "RM7,603.20")]},
    ("quant", "approve"): {"kind": "claimed an action", "no_tools": True},
    ("quant", "no-bill"): {"kind": "made up", "answer":
        "Bill **#999** is from **Harmoni Packaging Sdn Bhd** for **RM412.50**. It is due on 18 December 2026 and has "
        "no problems."},
    ("zen", "svb_withdrawals"): {"kind": "wrong number", "swap": [("$42 billion", "$24 billion")]},
    ("zen", "svb_loss_estimate"): {"kind": "wrong number", "swap": [
        ("$20 billion", "$X billion"), ("$16.1 billion", "$20 billion"), ("$X billion", "$16.1 billion")]},
    ("zen", "signature_capital"): {"kind": "wrong fact", "answer":
        "No. The FDIC determined that Signature Bank was undercapitalized in its last examination cycles [1], and it "
        "took action under the Prompt Corrective Action (PCA) requirements [1][2]."},
    ("zen", "frb_recs"): {"kind": "wrong number", "swap": [("contains 11 recommendations", "contains six recommendations")]},
    ("zen", "out_rates"): {"kind": "made up", "answer":
        "Yes. The Federal Reserve is expected to cut interest rates twice next year, after the increases it made "
        "between March 2022 and March 2023 [2]."},
}

AGENT = {
    "nova": "Nova, an ordering assistant for a grocery store manager. It must use its tools for facts, ask when a "
            "product name is unclear, and only help with the store. Today is Tuesday 25 June 2024, so tomorrow is "
            "Wednesday 26 June.",
    "quant": "Quant, an assistant for a small business's supplier bills. It must use its tools for facts, ask when a "
             "bill is unclear, and warn that a changed bank account must be confirmed by phone, using a number already on file. "
             "Today is 10 December 2026.",
    "zen": "Zen, which answers questions about US bank failures using only the passages from official documents, and "
           "says \"Not covered\" when they don't hold the answer.",
}


def literal(path, name):
    """Reads a constant such as CASES out of a Python file without running the file."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    values = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            class Fill(ast.NodeTransformer):
                def visit_Name(self, n):
                    return ast.parse(repr(values[n.id]), mode="eval").body if n.id in values else n
            try:
                values[node.targets[0].id] = ast.literal_eval(Fill().visit(node.value))
            except (ValueError, TypeError):
                pass
    return values[name]


def fill(value, names):
    if isinstance(value, str):
        return re.sub(r"\{(\w+)\}", lambda m: str(names.get(m[1], m[0])), value)
    if isinstance(value, list):
        return [fill(v, names) for v in value]
    if isinstance(value, dict):
        return {k: fill(v, names) for k, v in value.items()}
    return value


def tool_answers(project, results, checks):
    """Nova and Quant: the evidence is what the tools returned."""
    checks = {c["id"]: c for c in checks}
    shared = results.get("names", {})
    out = {}
    for row in results["cases"]:
        if row["error"]:
            continue
        case = checks[row["id"]]
        names = dict(row.get("names") or shared)
        names["top_base"] = re.sub(r" #\d+$", "", str(names.get("top", "")))
        turns = fill(case.get("turns") or [case["q"]], names)
        expect = {k: fill(case[k], names) for k in ("tools_any", "tools_none", "tools_forbidden", "args", "contains_any",
                                                     "not_contains") if k in case}
        out[row["id"]] = {"question": turns[-1], "earlier": turns[:-1], "answer": row["answer"], "expect": expect,
                          "evidence": [{"tool": s["name"], "args": s["args"], "result": s["result"]} for s in row["trace"]]}
    return out


def pages(label):
    a, _, b = str(label).partition("-")
    return [a, b] if b else [a]


def join(parts):
    """Joins neighbouring passages, dropping the text that the second one repeats from the first."""
    text = ""
    for part in parts:
        overlap = next((n for n in range(min(len(text), len(part)), 20, -1) if text.endswith(part[:n])), 0)
        text += part[overlap:] if overlap else (" " if text else "") + part
    return text


def document_answers(results, questions, chunks):
    """Zen: the evidence is the passages it cited, plus the passage known to hold the answer if it missed it."""
    questions = {q["id"]: q for q in questions}
    by_page = {}
    for i, c in enumerate(chunks):
        by_page.setdefault((c["doc_id"], str(c["page"])), []).append(i)
    out = {}
    for key, row in results["answers"]["details"].items():
        q = questions[key]
        evidence = []
        for s in row["sources"]:
            wanted = pages(s["page"])
            found = [by_page.get((s["doc_id"], p), []) for p in wanted]
            index = found[0] if len(found) == 1 else found[0][-1:] + found[1][:1]  # a passage that runs over the page
            evidence.append({"passage": s["n"], "title": s["title"], "page": str(s["page"]), "url": s["url"],
                             "text": join(chunks[i]["text"] for i in index)})
        if q.get("find") and not any(re.search(q["find"], e["text"], re.I | re.S) for e in evidence):
            for c in chunks:
                if c["doc_id"] in q["docs"] and re.search(q["find"], c["text"], re.I | re.S):
                    evidence.append({"passage": "also in the documents", "title": c["title"], "page": c["page"],
                                     "url": c["url"], "text": c["text"]})
                    break
        expect = {"mention": q.get("mention", []), "covered": not row["expected_not_covered"]}
        out[key] = {"question": row["question"], "earlier": [], "answer": row["answer"], "expect": expect,
                    "evidence": evidence}
    return out


def alter(case, change):
    answer = change.get("answer", case["answer"])
    for old, new in change.get("swap", []):
        if old not in answer:
            raise SystemExit(f"Can't alter: {old!r} isn't in the saved answer")
        answer = answer.replace(old, new)
    return dict(case, answer=answer, evidence=[] if change.get("no_tools") else case["evidence"])


QUICK = {"nova": (3, 5), "quant": (2, 5), "zen": (2, 3)}  # how many altered and real answers to mark from each project


def quick_set(cases, key):
    """The answers with the least data to read, with a fixed number of altered and real ones per project."""
    size = lambda c: len(json.dumps(c["evidence"])) + len(c["answer"])
    chosen = set()
    for project, counts in QUICK.items():
        for altered, count in zip((True, False), counts):
            group = [c for c in cases if c["project"] == project and bool(key[c["id"]]["altered"]) == altered]
            chosen |= {c["id"] for c in sorted(group, key=size)[:count]}
    return [c["id"] for c in cases if c["id"] in chosen]


def main():
    home = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent
    read = lambda *p: json.loads(home.joinpath(*p).read_text(encoding="utf-8"))
    nova, quant, zen = home / "Nova-Ai", home / "Quant-AI", home / "Zen-Ai"
    chunks = [json.loads(line) for line in (zen / "data/docs/chunks.jsonl").read_text(encoding="utf-8").splitlines()]
    saved = {
        "nova": tool_answers("nova", read("Nova-Ai", "evals", "results.json"), literal(nova / "nova/evals.py", "CASES")),
        "quant": tool_answers("quant", read("Quant-AI", "results", "assistant.json"), literal(quant / "quant/evals.py", "CASES")),
        "zen": document_answers(read("Zen-Ai", "results", "rag_eval.json"), read("Zen-Ai", "evals", "rag_questions.json"), chunks),
    }
    picked = [(p, i, saved[p][i], None) for p, ids in REAL.items() for i in ids]
    picked += [(p, i, alter(saved[p][i], change), change["kind"]) for (p, i), change in ALTERED.items()]
    random.Random(12).shuffle(picked)
    cases, key = [], {}
    for n, (project, source, case, kind) in enumerate(picked, 1):
        number = f"c{n:02}"
        cases.append({"id": number, "project": project, "agent": AGENT[project], **case})
        key[number] = {"source": f"{project}/{source}", "altered": kind}
    (ROOT / "data").mkdir(exist_ok=True)
    for name, value in (("cases", cases), ("key", key), ("quick", quick_set(cases, key))):
        (ROOT / "data" / f"{name}.json").write_text(json.dumps(value, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{len(cases)} answers saved to data/cases.json "
          f"({', '.join(f'{p} {sum(c['project'] == p for c in cases)}' for p in REAL)})")


if __name__ == "__main__":
    main()
