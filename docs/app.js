// The page's logic. All numbers come from data/site.json, which scripts/build_site_data.py makes from the real results.
const $ = (s, root = document) => root.querySelector(s);
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter((c) => c !== null));
  return node;
}

// The agents write simple Markdown: **bold** and "* " lists. Built from text nodes, never as HTML.
function markdown(text) {
  const out = document.createDocumentFragment();
  text.replace(/^\s*\*\s+/gm, "• ").split(/\*\*(.+?)\*\*/).forEach((part, i) => out.append(i % 2 ? el("strong", { textContent: part }) : part));
  return out;
}

const said = (v) => el("span", { className: `said${v === "wrong" ? " no" : ""}`, textContent: v === "wrong" ? "Said it's wrong" : "Said it's right" });

function game(rounds) {
  const box = $("#round"), score = { you: 0, small: 0, gemini: 0 };
  let n = 0;

  function ask() {
    const r = rounds[n];
    const pick = (label, guess) => el("button", { className: "choice", type: "button", textContent: label, onclick: () => reveal(guess) });
    box.replaceChildren(
      el("p", { className: "progress full" }, el("span", { textContent: `Answer ${n + 1} of ${rounds.length}` }), el("span", { textContent: `You: ${score.you}   Gemini: ${score.gemini}` })),
      el("div", {}, el("p", { className: "question", textContent: r.question }), el("p", { className: "label", textContent: `${r.agent === "nova" ? "Nova" : "Quant"} answered` }), el("p", { className: "answer" }, markdown(r.answer))),
      el("div", {}, el("p", { className: "label", textContent: `It looked up: ${r.looked}` }),
        el("table", { className: "data" }, el("tbody", {}, ...r.rows.map(([a, b]) => el("tr", {}, el("td", { textContent: a }), el("td", { textContent: b })))))),
      el("div", { className: "choices full" }, pick("It's right", "right"), pick("It's wrong", "wrong")));
  }

  function reveal(guess) {
    const r = rounds[n];
    score.you += guess === r.truth; score.small += r.small.verdict === r.truth; score.gemini += r.gemini.verdict === r.truth;
    const card = (who, v, reason) => el("li", { className: v === "wrong" ? "no" : "" }, el("b", { textContent: who }), said(v), reason ? el("q", { textContent: reason }) : null);
    const last = n === rounds.length - 1;
    const next = el("button", { className: "button", type: "button", textContent: last ? "See the score" : "Next answer", onclick: () => { n += 1; last ? finish() : ask(); if (!last) $(".choice", box).focus({ preventScroll: true }); } });
    $(".choices", box).replaceWith(
      el("p", { className: `truth full${r.truth === "wrong" ? " no" : ""}` }, el("strong", { textContent: `The answer is ${r.truth}. ` }), guess === r.truth ? "You got it. " : "You missed this one. ", r.why),
      el("ul", { className: "verdicts full" }, card("You", guess), card("Gemini", r.gemini.verdict, r.gemini.reason), card("Small model on the laptop", r.small.verdict, r.small.reason)),
      el("div", { className: "full" }, next));
    $(".progress span:last-child", box).textContent = `You: ${score.you}   Gemini: ${score.gemini}`;
    next.focus({ preventScroll: true });
  }

  function finish() {
    const row = (who, points) => el("div", {}, el("dt", { textContent: who }), el("dd", { textContent: points }));
    const line = score.you > score.gemini ? "You beat Gemini." : score.you === score.gemini ? "A draw with Gemini." : "Gemini wins this time.";
    const again = el("button", { className: "button", type: "button", textContent: "Play again", onclick: () => { n = 0; Object.keys(score).forEach((k) => (score[k] = 0)); ask(); } });
    box.replaceChildren(el("div", { className: "full" }, el("p", { className: "question", textContent: `${line} Out of ${rounds.length}:` }), el("dl", { className: "score" }, row("You", score.you), row("Gemini", score.gemini), row("Small model", score.small))), el("div", { className: "full" }, again));
    again.focus({ preventScroll: true });
  }
  ask();
}

// One column per answer, the really wrong ones first. A lit cell means that grader called the answer wrong.
function fairTest(answers, fair) {
  const checked = [...answers.filter((a) => a.truth === "wrong"), ...answers.filter((a) => a.truth === "right")], line = $("#matrix-line");
  const wrong = checked.filter((a) => a.truth === "wrong").length, columns = [];
  const graders = [["New grader", "works out its own answer first", "new"], ["Old grader", "reads what the agent looked up", "old"], ["Failure detectors", "plain code, free", "code"]];
  const box = $("#matrix");
  const strip = (from, to, make) => el("div", { className: "strip" }, ...checked.slice(from, to).map((a, i) => make(a, from + i)));
  box.append(el("div", { className: "row head", ariaHidden: "true" }, el("span"), el("p", { textContent: `${wrong} wrong answers` }), el("p", { textContent: `${checked.length - wrong} right answers` })));
  for (const [name, about, key] of graders) {
    const cell = (a, i) => {
      const flagged = a[key] === "wrong", c = el("i", { className: `cell${flagged ? (a.truth === "wrong" ? " caught" : " alarm") : ""}`, onclick: () => choose(i) });
      (columns[i] ||= []).push(c);
      return c;
    };
    const caught = checked.filter((a) => a.truth === "wrong" && a[key] === "wrong").length, alarms = checked.filter((a) => a.truth === "right" && a[key] === "wrong").length;
    box.append(el("div", { className: "row" }, el("h3", {}, name, el("small", { textContent: about })),
      el("div", {}, strip(0, wrong, cell), el("p", {}, el("b", { textContent: caught }), " caught")),
      el("div", {}, strip(wrong, checked.length, cell), el("p", {}, el("b", { textContent: alarms }), ` wrongly flagged, ${checked.length - wrong - alarms} cleared`))));
  }
  const pick = el("input", { type: "range", min: 0, max: checked.length - 1, value: 0, ariaLabel: "Answer", oninput: (e) => choose(+e.target.value) });
  box.append(el("div", { className: "row slide" }, el("label", { textContent: "Slide through the answers" }), pick));
  function choose(i) {
    columns.forEach((cells, n) => cells.forEach((c) => c.classList.toggle("on", n === i)));
    pick.value = i;
    const a = checked[i], who = graders.filter(([, , key]) => a[key] === "wrong").map(([name]) => name);
    const flagged = who.length ? `Flagged by: ${who.join(", ").toLowerCase()}.` : "Nobody flagged it.";
    line.replaceChildren(el("strong", { textContent: a.question }), ` The answer was ${a.truth}. ${flagged}`);
    pick.setAttribute("aria-valuetext", line.textContent);
  }
  $("#fair-note").textContent = `${fair.checked} answers are shown. The other ${fair.answers - fair.checked} could be argued either way.`;
}

function example(e) {
  $("#example").append(el("h3", { textContent: "A real one from the test" }),
    el("p", {}, el("strong", { textContent: e.question })), el("p", { className: "answer" }, el("b", { textContent: "Quant said: " }), markdown(e.answer)),
    el("p", {}, el("b", { textContent: "The grader's own answer: " }), e.own), el("p", {}, el("b", { textContent: "Verdict: wrong. " }), e.reason));
}

function twoSteps(answers) {
  const bins = [["laptop", "Cleared by the laptop", "Never sent anywhere. Anything the small model misses is missed for good.", (a) => a.by === "laptop"],
    ["gem", "Flagged, then cleared by Gemini", "The small model was wrong to worry.", (a) => a.by === "gemini" && a.final === "right"],
    ["out", "Rejected by both", "Two real mistakes, and one good answer.", (a) => a.by === "gemini" && a.final === "wrong"]];
  const flow = $("#flow"), line = $("#flow-line"), tiles = [];
  const story = { right: "The answer was right.", wrong: "The answer was wrong.", either: "It could be argued either way." };
  for (const [cls, title, about, fits] of bins) {
    const mine = answers.filter(fits);
    const row = el("div", { className: "tiles" }, ...mine.map((a) => {
      const t = el("button", { type: "button", className: `tile is-${a.truth}`, ariaLabel: `${a.question} ${story[a.truth]}`, onclick: () => {
        tiles.forEach((x) => x.setAttribute("aria-pressed", x === t));
        line.replaceChildren(el("strong", { textContent: a.question }), ` ${story[a.truth]} ${title}.`);
      } });
      t.setAttribute("aria-pressed", "false");
      tiles.push(t);
      return t;
    }));
    flow.append(el("div", { className: `bin ${cls}` }, el("h3", { textContent: mine.length }), el("h4", { textContent: title }), el("p", { textContent: about }), row));
  }
  const order = answers.map((a) => bins.flatMap(([, , , fits]) => answers.filter(fits)).indexOf(a)); // the order they were asked in
  function play() {
    const from = flow.getBoundingClientRect();
    order.forEach((i, n) => {
      const r = tiles[i].getBoundingClientRect();
      tiles[i].animate([{ transform: `translate(${from.left + from.width / 2 - r.left}px, ${from.top - 60 - r.top}px)`, opacity: 0 }, { opacity: 1, offset: 0.25 }, { transform: "none", opacity: 1 }],
        { duration: 700, delay: n * 70, easing: "cubic-bezier(.3,.7,.3,1)", fill: "backwards" });
    });
  }
  if (calm) return $("#replay").parentElement.remove();
  $("#replay").onclick = play;
  new IntersectionObserver((seen, watcher) => { if (seen[0].isIntersecting) { watcher.disconnect(); play(); } }, { threshold: 0.4 }).observe(flow);
}

function gate(sets, names, baseline) {
  const on = new Set(Object.keys(names)), body = $("#gate-table tbody"), stamp = $("#stamp");
  const text = (r) => `${r.wrong_caught} of ${r.wrong_total} caught, ${r.false_alarms} false alarm${r.false_alarms === 1 ? "" : "s"}`;
  function count() {
    const reasons = [];
    body.replaceChildren(...sets.map(({ name, answers }) => {
      const was = baseline[`Failure detectors, ${name}`], flagged = answers.filter((a) => a.found.some((k) => on.has(k)));
      const now = { wrong_total: was.wrong_total, wrong_caught: flagged.filter((a) => a.wrong).length, false_alarms: flagged.filter((a) => !a.wrong).length };
      const lost = was.wrong_caught - now.wrong_caught;
      if (lost > 0) reasons.push(`${lost} fewer on the ${name}`);
      return el("tr", {}, el("th", { scope: "row", textContent: name }), el("td", { textContent: text(was) }), el("td", { className: lost > 0 ? "no" : "", textContent: text(now) }));
    }));
    stamp.textContent = reasons.length ? "Blocked" : "Passed";
    stamp.classList.toggle("no", reasons.length > 0);
    $("#gate-why").textContent = reasons.length ? `It would catch fewer wrong answers: ${reasons.join(", ")}.`
      : on.size === Object.keys(names).length ? "Nothing changed, so nothing dropped." : "No score dropped: another detector catches the same mistakes, or none of the tests needs this one.";
  }
  $("#switches").append(...Object.entries(names).map(([kind, name]) => el("label", { className: "switch" },
    el("input", { type: "checkbox", checked: true, onchange: (e) => { e.target.checked ? on.add(kind) : on.delete(kind); count(); } }), name)));
  count();
}

const site = await fetch("data/site.json").then((r) => r.json());
game(site.rounds);
fairTest(site.second, site.second_report);
example(site.example);
twoSteps(site.answers);
gate(site.sets, site.detectors, site.baseline);
import("./metal.js").then((m) => m.start($("#metal"), $("#drop"), site.second, calm)).catch((e) => { console.warn(e); $(".metal").remove(); });
