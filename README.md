# Crucible AI

**Tests AI agents, grades their answers, and then checks how often the graders themselves are wrong.**

[Live site](https://saadzahid2k19-boop.github.io/Crucible-AI/) (try to beat the grader)

![The Crucible AI website: a drop of liquid metal in shifting colours, with a wrong answer being rejected](docs/screenshot.png)

An AI agent can sound sure and be wrong. The usual fix is to let a second AI grade the answers, but then someone has to check the grader. Crucible does both. It runs two agents I built earlier, [Nova AI](https://github.com/saadzahid2k19-boop/Nova-AI) (orders food for a grocery store) and [Quant AI](https://github.com/saadzahid2k19-boop/Quant-AI) (handles a shop's bills), and records every step they take. Then it grades the answers in several ways and compares each grader with answers that were checked against the data.

It's inspired by Humanloop, an evaluation platform that shut down in September 2025.

## Results

**The second fair test.** 60 new questions, harder than the first set. The grader's instructions were locked first, and every answer was checked against the agents' data before any grader had seen it. 38 were right, 16 were wrong, and 6 could be argued either way and are left out.

| Grader | Mistakes caught | Right answers called wrong | Seconds per answer | Requests per answer | Cost per 1,000 answers (paid price) |
|---|---|---|---|---|---|
| **New: works out its own answer first** | **15 of 16** | **2 of 38** | 11.7 | 3.3 | about RM35 |
| Old: reads what the agent looked up | 8 of 16 | 2 of 38 | 1.4 | 1 | about RM6 |
| Failure detectors (plain code) | 6 of 16 | 5 of 38 | instant | 0 | free |

- **The new grader caught seven more mistakes and missed none that the old one caught.** With 16 mistakes in the test, its true rate could be anywhere from about 72% to 99%.
- **Two things changed at once:** the method and the model (Gemini 3.5 Flash-Lite with more thinking, instead of 3.1 Flash-Lite). I haven't measured how much each one adds.
- **It took two tries.** The first version saw the agent's answer from the start and mostly agreed with it. In practice it caught 5 of 11 mistakes with 7 false alarms in 54, worse than the old grader (6 and 1).
- **The one it missed:** "25% more Eggplant, but only for Friday". Nova raised every day and didn't say so.

**The first fair test** (40 questions, 5 wrong answers) is why the grader was rebuilt:

| Grader | Mistakes caught | Right answers called wrong |
|---|---|---|
| Failure detectors | 1 of 5 | 5 of 32 |
| Qwen3.5 4B on my laptop | 2 of 5 | 9 of 32 |
| Gemini 3.1 Flash-Lite (the old grader) | 2 of 5 | 1 of 32 |
| Two steps: Qwen first, Gemini only for what it flags | 2 of 5 | 1 of 32 |

- **The two-step grader matched Gemini with 70% fewer Gemini requests** (12 instead of 40).
- **Every grader missed more than half of the mistakes,** because it only saw what the agent had looked up. If the agent looked in the wrong place, nothing showed it.
- **Practice scores were misleading.** On the 50 saved answers Gemini caught 19 of 19 mistakes, but 18 of those had been put in on purpose and were easier to spot.

**Speed and cost** of the old grading method on 122 answers, one at a time:

| | Seconds per answer | Cost per 1,000 answers | Most answers per minute |
|---|---|---|---|
| Gemini 3.1 Flash-Lite | 1.5 | RM2.23 (paid price) | not measured |
| Qwen3 8B, RTX 5060 laptop | 1.3 | about RM0.01 (graphics card electricity) | 82 |
| Qwen3.5 4B, RTX 5060 laptop | 1.1 | about RM0.01 (graphics card electricity) | 93 |

**What it found in my own agents.** These are real mistakes, left in on purpose:

- Quant leaves the bills on hold out of "what do we owe in total?": RM23,168.96 instead of RM32,658.71.
- Asked what RM5,000 can pay, Quant says 14 bills but lists 11.
- Quant sees the first 15 bills of a longer list and treats them as all of them. It added up 4 bills over RM1,000; there are 10.
- Nova mixes up what it orders (which includes spare stock) and what it expects to sell.
- Asked what's on promotion tomorrow, Nova says nothing is. Its own forecast lists 59 products.

## How it works

1. **Record.** `live.py` runs the agents with their own code and saves every model request and tool call as an [OpenTelemetry](https://opentelemetry.io/) trace.
2. **Check for free.** Plain code looks for skipped tools, ignored errors, numbers that aren't in the data, real numbers used for the wrong thing, and wrong tools (`crucible/detectors.py`).
3. **Grade with AI.** A model reads the question, the data and the answer, and gives a reason before its verdict (`crucible/judge.py`). A small model on the laptop goes first; Gemini has the last word on what it flags (`crucible/two_step.py`).
4. **Or let the grader do the work itself.** It sees only the question, picks its own lookups, and answers from a fresh copy of the agent's data that it can only read. Then it compares its answer with the agent's and lists the differences. Plain code turns that list into the verdict (`crucible/investigate.py`).
5. **Grade the graders.** Agreement beyond luck (Cohen's kappa), 95% ranges, and an exact McNemar test for comparing two versions of an agent's instructions.
6. **Guard every change.** `gate.py` compares the scores with the accepted ones and fails if one drops. Old verdicts don't count once the grading rules change.

### The gate, Docker and Kubernetes

GitHub Actions runs the tests and the gate for every change, repeats them in a Docker container without internet, and then starts a throwaway Kubernetes cluster (`k8s/try.sh`). There, every new copy of the web service has to pass the gate before it starts. The script tries to roll out a version with one detector switched off. It only passes if that version is refused and the good one never misses a request.

## Run it

The tests, the gate and the web service need no key and no agents (Python 3.12 or newer):

```
pip install -r requirements.txt
python -m pytest
python gate.py
python service.py     # then POST an answer to http://localhost:8080/check
```

Or with Docker: `docker build -t crucible-ai .` and `docker run --rm crucible-ai`

Asking the agents again needs Windows, Nova and Quant next to this folder, and a free Gemini key in `config.json`. The small models need [Ollama](https://ollama.com). The `.bat` files start each part.

## Limits, said openly

- 18 of the 50 saved answers were altered on purpose, because nearly all the real ones were right.
- I marked 20 answers blind. They lean towards short ones, and Gemini agreed with 15 of them at first (75%, kappa 0.44). After I improved its instructions it agreed with 14, because it now catches a mistake I had missed.
- The live answers and both fair tests were checked by Claude, which also wrote the graders, and not by several people. Only the two fair tests were checked blind.
- The old grader was improved on the 50 saved and 72 live answers, and the new one also on the first fair test. Only the second fair test is a fair score for the new one.
- After the last practice round one bug was fixed without practising again: a lookup with a list as its setting came back empty. That was before the second test.
- The questions in the second test were made hard on purpose, so 16 wrong of 60 isn't how often the agents are wrong in normal use.
- The new grader needs read-only access to the same data as the agent.
- The detectors flag sums, averages and percentages that an agent worked out correctly.
- Gemini graded many answers written by Gemini models and may be kind to them.
- The gate reruns the plain-code checks, but uses the AI graders' saved verdicts, so it needs no key on GitHub.
- Quant works on a made-up sample business. Nova uses public sales data with invented product names.

## Built with

Python, Gemini, Ollama (Qwen3, Qwen3.5), OpenTelemetry trace format, pytest, Docker, Kubernetes (kind), GitHub Actions, WebGL. The code was written with Claude; I chose the project, the features and the trade-offs, marked answers and ran the tests.

Licence: MIT. The font in `docs/fonts` (DM Sans) uses the SIL Open Font Licence.
