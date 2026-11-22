// Recovery Proving Ground viewer logic.
// Loads data/runs.json and each evidence log, then draws them. Nothing here invents a
// value: every number shown is read from a log line or summed from log lines.
// It also loads data/sweep.json (the exploratory standby sweep, no verdict), replays each sweep run
// and draws the four-strategy comparison, recomputed here with the formulas of apps/pool/standby.py.
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const svg = (tag, attrs, text) => {
  const e = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  if (text != null) e.textContent = text;
  return e;
};
const one = (log, kind) => log.find(r => r.kind === kind);
const all = (log, kind) => log.filter(r => r.kind === kind);
const pct = (ok, n) => n ? (100 * ok / n).toFixed(1) + "%" : "–";
let timer = null;
const num = v => typeof v === "number" && isFinite(v);

// ---------------------------------------------------------------- metrics (ports of apps/pool/standby.py and sweep.py)
// Lines are always taken in file order (the causal order); nothing is sorted by t.
const STRATEGIES = ["none", "always_on", "reactive", "prepared"];
// The pre-registered tie tolerances (design.md, "Metrics and tie tolerances"): parameters, not results.
const METRICS = [["availability", "availability %", true, 2.0], ["below_four", "seconds below four serving", false, 0.5],
  ["first_serving", "seconds to first serving", false, 0.5], ["node_seconds", "standby node-seconds", false, 1.0]];
const H5_TOLERANCE_S = 1.0;
function pyRound(x, n) {            // round half to even, as Python's round() does for these values
  const k = 10 ** n, m = x * k, f = Math.floor(m), d = m - f;
  return (d > 0.5 || (d === 0.5 && f % 2 !== 0) ? f + 1 : f) / k;
}
const mine = (log, sid) => log.filter(r => r.scenario === sid);
const ticksOf = lines => lines.filter(r => r.kind === "tick" && num(r.t));
const faultTime = lines => { const f = lines.find(r => r.kind === "fault" && num(r.t)); return f ? f.t : null; };
const servingCount = tk => (tk.in_service || []).length + ((tk.standby || {}).state === "serving" ? 1 : 0);
function nodeSeconds(log, sid) {    // sum of stop.t - start.t over start/stop pairs; an open start closes at the last tick
  const lines = mine(log, sid);
  let total = 0, start = null;
  for (const r of lines) {
    if (!num(r.t)) continue;
    if (r.kind === "standby_start" && start === null) start = r.t;
    else if (r.kind === "standby_stop" && start !== null) { total += Math.max(0, r.t - start); start = null; }
  }
  if (start !== null) { const ends = ticksOf(lines).map(t => t.t); total += ends.length ? Math.max(0, Math.max(...ends) - start) : 0; }
  return pyRound(total, 2);
}
function okPct(log, sid) {          // requests sent during the fault and answered correctly, from done_f and ok_f
  const ticks = mine(log, sid).filter(r => r.kind === "tick");
  const done = ticks.reduce((a, t) => a + (t.done_f || 0), 0), ok = ticks.reduce((a, t) => a + (t.ok_f || 0), 0);
  return pyRound(100 * ok / Math.max(1, done), 1);
}
function belowFour(log, sid) {      // each tick at or after the first fault holds until the next tick
  const lines = mine(log, sid), ft = faultTime(lines);
  if (ft === null) return 0;
  const ticks = ticksOf(lines).filter(t => t.t >= ft);
  let total = 0;
  for (let i = 0; i + 1 < ticks.length; i++) if (servingCount(ticks[i]) < 4) total += Math.max(0, ticks[i + 1].t - ticks[i].t);
  return pyRound(total, 2);
}
function firstServing(log, sid) {   // seconds from the first fault to the first tick with the standby serving; null = never
  const lines = mine(log, sid), ft = faultTime(lines);
  if (ft === null) return null;
  const ticks = ticksOf(lines), before = ticks.filter(t => t.t <= ft);
  if (before.length && (before[before.length - 1].standby || {}).state === "serving") return 0;
  const hit = ticks.find(t => t.t >= ft && (t.standby || {}).state === "serving");
  return hit ? pyRound(hit.t - ft, 2) : null;
}
const measure = (log, sid) => ({ availability: okPct(log, sid), below_four: belowFour(log, sid),
  first_serving: firstServing(log, sid), node_seconds: nodeSeconds(log, sid) });
function relation(a, b, tol, higher) {   // better, worse or tied for a against b; never is larger than any number
  let larger;
  if (a === null || b === null) { if (a === null && b === null) return "tied"; larger = a === null; }
  else { if (pyRound(Math.abs(a - b), 6) <= tol) return "tied"; larger = a > b; }
  return larger === higher ? "better" : "worse";
}
function ordering(values, tol, higher) { // relation per pair of strategies in each repeat; reproducible if every pair agrees
  const names = Object.keys(values).sort(), pairs = [];
  names.forEach((a, i) => names.slice(i + 1).forEach(b =>
    pairs.push([a, b, values[a].map((x, k) => relation(x, values[b][k], tol, higher))])));
  return [pairs, pairs.every(([, , r]) => new Set(r).size === 1)];
}
function reactiveTimes(log, sid) {  // [shortfall, detection]: death = second fault line, detection ends at the next remove
  const idx = log.map((r, i) => r.kind === "fault" && r.scenario === sid ? i : -1).filter(i => i >= 0);
  if (idx.length < 2) return null;
  const death = log[idx[1]].t, remove = log.slice(idx[1] + 1).find(r => r.kind === "remove" && r.scenario === sid);
  const first = firstServing(log, sid);
  if (!remove || first === null) return null;
  return [pyRound(first - (death - log[idx[0]].t), 2), pyRound(remove.t - death, 2)];
}
const fmt = v => v === null ? "never" : v === pyRound(v, 1) ? v.toFixed(1) : String(v);

// ---------------------------------------------------------------- loading
// data/bundle.js (written by skeleton/build_site.py, checked against the evidence) lets the page work opened as a plain
// file; without it the files are fetched from data/.
async function getText(path, optional) {
  const b = window.PG_BUNDLE && window.PG_BUNDLE.files;
  if (b && path in b) return b[path];
  if (b && optional) return null;
  const r = await fetch(path).catch(() => null);
  if (!r || !r.ok) { if (optional) return null; throw new Error(path + " could not be read"); }
  return r.text();
}
const parseLog = text => text.split("\n").filter(Boolean).map(x => JSON.parse(x));
async function main() {
  const runs = JSON.parse(await getText("data/runs.json"));
  for (const run of runs) run.log = parseLog(await getText("data/" + run.file));
  for (const draw of [window.renderHero, window.renderSandbox]) try { draw(runs); } catch (e) { console.error(e); }   // hero.js and sandbox.js; a failure there must not stop the viewer
  const sweepText = await getText("data/sweep.json", true), index = sweepText ? JSON.parse(sweepText) : null;
  const sweepRuns = [];
  for (const e of index || []) {
    const log = parseLog(await getText("data/sweep/" + e.file));
    const start = one(log, "scenario_start");
    sweepRuns.push({ file: "sweep/" + e.file, sweep: e, log, lines: log.length, sha256: e.sha256,
      caption: "Scenario " + e.scenario + (start ? " (" + start.title + ")" : "") + " · " + e.strategy + " · repeat " + e.repeat });
  }
  sweepRuns.sort((a, b) => a.sweep.scenario.localeCompare(b.sweep.scenario) ||
    STRATEGIES.indexOf(a.sweep.strategy) - STRATEGIES.indexOf(b.sweep.strategy) || a.sweep.repeat - b.sweep.repeat);
  const nav = document.getElementById("runs");
  let group = null;
  runs.forEach((run, i) => {
    if (run.group && run.group !== group) { group = run.group; nav.append(el("p", "group", group)); }
    const b = el("button");
    b.append(el("span", "app", one(run.log, "incident_open").title), el("span", "cap", run.caption));
    const v = one(run.log, "verdict").result;
    b.append(el("span", "pill " + v, v + (one(run.log, "restore") ? " · restored" : " · kept")));
    b.onclick = () => { if (location.hash === "#" + run.file) show(runs, i); else location.hash = run.file; };
    nav.append(b);
    run.button = b;
  });
  if (sweepRuns.length) nav.append(el("p", "group", "Exploratory sweep, no verdict"));
  for (const sid of [...new Set(sweepRuns.map(r => r.sweep.scenario))]) {   // compact: one small group per scenario
    const mineRuns = sweepRuns.filter(r => r.sweep.scenario === sid), start = one(mineRuns[0].log, "scenario_start") || {};
    const box = el("div", "sweepgrp");
    box.append(el("span", "cap", "Scenario " + sid + (start.title ? " · " + start.title : "")), el("span", "pill EXP", "exploratory · no verdict"));
    for (const strategy of STRATEGIES) {
      const row = el("div", "srow");
      row.append(el("span", "sname", strategy));
      for (const run of mineRuns.filter(r => r.sweep.strategy === strategy)) {
        const b = el("button", "rep", "r" + run.sweep.repeat), i = runs.length;
        b.title = "Exploratory sweep, no verdict · " + run.caption;
        b.onclick = () => { if (location.hash === "#" + run.file) show(runs, i); else location.hash = run.file; };
        row.append(b);
        run.button = b;
        runs.push(run);
      }
      box.append(row);
    }
    nav.append(box);
  }
  compare(index ? sweepRuns : null);
  const fromHash = () => { const i = runs.findIndex(r => "#" + r.file === location.hash); show(runs, i < 0 ? 0 : i); };
  window.addEventListener("hashchange", () => {   // a link or a click opens that run; on a narrow screen the list is long, so go to the run
    fromHash();
    if (window.innerWidth <= 860) document.getElementById("banner").scrollIntoView({ behavior: "smooth", block: "start" });
  });
  fromHash();
}

function show(runs, i) {
  clearInterval(timer);
  const run = runs[i], log = run.log;
  runs.forEach((r, j) => r.button.classList.toggle("on", i === j));
  if (run.sweep) sweepBanner(run); else banner(run);
  renderReport(run);
  const stage = document.getElementById("stage");
  stage.replaceChildren();
  const svc = (one(log, "incident_open") || {}).observed;   // an app with no service to probe (the rate-limit file) has no panel
  const kind = one(log, "scenario_start") ? "pool" : svc && svc.before ? "service" : "";
  stage.hidden = !kind;
  if (kind === "pool") poolStage(stage, log); else if (kind === "service") serviceStage(stage, log);
  timeline(log);
  document.getElementById("foot").textContent =
    "Evidence file evidence/" + (run.sweep ? run.sweep.file : run.file) + " · " + run.lines + " lines · sha256 " + run.sha256;
}

// ---------------------------------------------------------------- verdict banner
function banner(run) {
  const log = run.log, v = one(log, "verdict"), restore = one(log, "restore"), agent = one(log, "agent_start"), prop = one(log, "proposal");
  const box = document.getElementById("banner");
  box.replaceChildren();
  box.append(el("div", "big " + v.result, v.result));
  const what = el("div", "what");
  what.append(el("b", null, run.caption));
  const who = agent ? "Change made by: " + agent.agent : prop ? "Change made by: file " + prop.source : "Actor not recorded in this log";
  const judged = "Judged by: independent verifier (" + (v.trigger === "stop-hook" ? "started by Kiro's Stop hook" : "started by the harness") + ")";
  const after = restore ? "Change restored · restoration " + (restore.verified ? "verified" : "NOT verified") : "Change kept";
  what.append(el("span", null, [who, judged, after, "Incident " + one(log, "incident_close").status].join(" · ")));
  box.append(what);   // the checks themselves are listed in stage 3 of the report below
}

// An exploratory sweep run: its first line is a sweep_run line, never a verdict.
function sweepBanner(run) {
  const head = one(run.log, "sweep_run") || {}, box = document.getElementById("banner");
  box.replaceChildren(el("div", "big EXP", "EXPLORATORY"));
  const what = el("div", "what");
  what.append(el("b", null, "Exploratory sweep run · " + run.caption));
  what.append(el("span", null, ["No verdict and no incident (sweep_run line: verdict " + head.verdict + ", incident " + head.incident + ")",
    "strategy " + head.strategy, "repeat " + head.repeat, "git head " + String(head.git_head).slice(0, 7),
    "pre-registration sha256 " + String(head.prereg_sha256).slice(0, 8)].join(" · ")));
  box.append(what);
}

// ---------------------------------------------------------------- pool: map + chart + playback
function poolStage(stage, log) {
  log = verdictPass(log);   // report.js: a log may hold several passes; draw the one that ended in the verdict
  const starts = all(log, "scenario_start");
  const tabs = el("div", "tabs"), body = el("div");
  stage.append(el("h2", null, "Infrastructure map"), tabs, body);
  if (starts.some(s => s.scenario === "C" || s.scenario === "D")) tabs.before(el("p", "meta", "Scenarios C and D are " + CAL + "."));
  starts.forEach((s, i) => {
    const b = el("button", null, "Scenario " + s.scenario + " · " + s.title);
    b.onclick = () => { [...tabs.children].forEach(x => x.classList.toggle("on", x === b)); scenario(body, log, s); };
    tabs.append(b);
    if (i === 0) b.click();
  });
}

function scenario(body, log, s) {
  clearInterval(timer);
  const sid = s.scenario, ticks = log.filter(r => r.kind === "tick" && r.scenario === sid);
  const planned = (s.baseline_s || 0) + (s.fault_s || 0), lastT = ticks.length ? ticks[ticks.length - 1].t : 0;
  const fault = log.find(r => r.kind === "fault" && r.scenario === sid), end = log.find(r => r.kind === "scenario_end" && r.scenario === sid);
  const faults = log.filter(r => r.kind === "fault" && r.scenario === sid), sb = s.policy && s.policy.standby;
  const sbs = sb ? standbyTrack(log, sid) : null;
  body.replaceChildren();
  const meta = el("p", "meta", "Policy under test: ");
  meta.append(el("code", null, JSON.stringify(s.policy)),
    document.createTextNode(" · load " + s.load_pct + "% of the pool (" + s.requests_per_second + " requests/s, generated) · fault: " + s.fault + " on " + s.faulty_nodes.join(", ")));
  if (planned && lastT > planned + 5) body.append(el("p", "standin", "Clock jump: this scenario's last tick is at t = " + lastT.toFixed(1) + " s, but it was planned for " + planned +
    " s (the machine slept during it). Times and standby node-seconds in this scenario are not a clean measurement; the answered-correctly figures are still the recorded ones."));
  const stats = el("div", "stats"), sA = el("b"), sN = el("b"), sF = el("b", null, end.ok_pct_during_fault + "%");
  const stat = (b, label) => { const d = el("div"); d.append(b, el("span", null, label)); stats.append(d); };
  stat(sA, "of requests finished since the fault, answered correctly (so far)"); stat(sN, sb ? "core nodes in service, and the standby" : "nodes in service");
  stat(sF, "recorded result for the whole fault window");
  const sS = el("b"), sT = el("b", null, sb ? nodeSeconds(log, sid).toFixed(2) + " s" : "");
  if (sb) { stat(sS, "standby node-seconds so far"); stat(sT, "standby node-seconds for the whole run, from its start and stop lines"); }

  // map: balancer on top, one box per node, a wire to each node that is in service
  const W = sb ? 800 : 640, map = svg("svg", { viewBox: "0 0 " + W + " 250", role: "img", "aria-label": "Pool map" });
  map.append(svg("rect", { class: "hub", x: 250, y: 14, width: 140, height: 40, rx: 10 }), svg("text", { x: 320, y: 39, "text-anchor": "middle" }, "balancer"));
  const parts = {};
  s.nodes.forEach((n, i) => {
    const x = 20 + i * 155, g = svg("g", { class: "node" });
    const wire = svg("line", { class: "wire", x1: 320, y1: 54, x2: x + 67, y2: 120 });
    const fill = svg("rect", { class: "fill", x: x + 12, y: 190, width: 0, height: 8, rx: 4 });
    const dot = svg("circle", { class: "dot ok", cx: x + 118, cy: 138, r: 5 });
    const state = svg("text", { class: "dim", x: x + 12, y: 162 }), wait = svg("text", { class: "dim", x: x + 12, y: 184 });
    const badge = svg("text", { class: "badge", x: x + 67, y: 238, "text-anchor": "middle" });
    g.append(svg("rect", { class: "box", x, y: 120, width: 134, height: 92 }), svg("text", { class: "name", x: x + 12, y: 142, "font-weight": 700 }, n),
      dot, state, wait, svg("rect", { class: "track", x: x + 12, y: 190, width: 110, height: 8, rx: 4 }), fill, badge);
    map.append(wire, g);
    parts[n] = { g, wire, fill, dot, state, wait, badge };
  });
  let n5 = null;
  if (sb) {                         // the fifth node: its label comes from the tick's standby field and the standby lines
    const x = 640, g = svg("g", { class: "node standby" }), wire = svg("line", { class: "wire out", x1: 320, y1: 54, x2: x + 67, y2: 120 });
    const state = svg("text", { class: "dim", x: x + 12, y: 162 }), sub = svg("text", { class: "dim", x: x + 12, y: 184 });
    g.append(svg("rect", { class: "box", x, y: 120, width: 134, height: 92 }), svg("text", { class: "name", x: x + 12, y: 142, "font-weight": 700 }, "n5 standby"),
      state, sub, svg("text", { class: "dim", x: x + 12, y: 204 }, "warm-up " + sbs.warmup.toFixed(1) + " s (stand-in)"));
    map.append(wire, g);
    n5 = { g, wire, state, sub };
  }

  // chart: one bar per quarter second, green = answered correctly, red = failed
  const H = 80, bw = W / ticks.length, top = Math.max(...ticks.map(t => t.done), 1);
  const chart = svg("svg", { viewBox: "0 0 " + W + " " + (H + 16), role: "img", "aria-label": "Requests per quarter second" });
  ticks.forEach((t, i) => {
    const hOk = H * t.ok / top, hNo = H * (t.done - t.ok) / top;
    chart.append(svg("rect", { class: "bar ok", x: i * bw, y: H - hOk, width: Math.max(bw - 1, 1), height: hOk }),
      svg("rect", { class: "bar no", x: i * bw, y: H - hOk - hNo, width: Math.max(bw - 1, 1), height: hNo }));
  });
  const fi = fault ? ticks.findIndex(t => t.t >= fault.t) : -1;
  if (fi >= 0) chart.append(svg("line", { class: "mark", x1: fi * bw, x2: fi * bw, y1: 0, y2: H }), svg("text", { class: "dim", x: fi * bw + 4, y: 10 }, "fault injected"));
  for (const f of faults.slice(1)) {  // later faults (slow, then dead or cleared) get their own mark
    const k = ticks.findIndex(t => t.t >= f.t);
    if (k >= 0) chart.append(svg("line", { class: "mark", x1: k * bw, x2: k * bw, y1: 0, y2: H }), svg("text", { class: "dim", x: k * bw + 4, y: 22 }, "then " + f.fault));
  }
  const head = svg("line", { class: "head", y1: 0, y2: H });
  chart.append(head, svg("text", { class: "dim", x: 0, y: H + 13 }, "requests finished each quarter second: green answered correctly, red failed"));

  const play = el("div", "play"), btn = el("button", null, "Play"), range = el("input"), clock = el("span");
  range.type = "range"; range.min = 0; range.max = ticks.length - 1 + (sb ? 1 : 0); range.value = 0;
  play.append(btn, range, clock);
  body.append(meta, stats, map);
  if (sb) body.append(el("p", "standin", "n5 is the standby node (" + sb + "): warm-up " + sbs.warmup.toFixed(1) +
    " s is a stand-in for real start-up cost. While warming, its health check and work requests fail."));
  body.append(chart, play);

  function frame(i) {
    const fin = sb && i === ticks.length, t = ticks[fin ? i - 1 : i];   // fin: after the last tick, up to scenario_end
    let ok = 0, done = 0;
    for (let j = 0; j <= Math.min(i, ticks.length - 1); j++) if (fault && ticks[j].t >= fault.t) { ok += ticks[j].ok; done += ticks[j].done; }
    sA.textContent = pct(ok, done); sN.textContent = t.in_service.length + " of " + s.nodes.length;
    const cur = faults.filter(f => f.t <= t.t).pop();   // the latest fault already injected at this tick
    if (n5) {
      const k = fin ? sbs.final : sbs.at[i];
      n5.state.textContent = k.label; n5.sub.textContent = k.label === "serving" ? "in rotation" : k.label === "warming" ? "check fails" : "";
      n5.g.setAttribute("class", "node standby" + (k.label === "serving" ? "" : " out"));
      n5.wire.setAttribute("class", "wire" + (k.label === "serving" ? "" : " out"));
      sS.textContent = k.counter.toFixed(1) + " s";
      sN.textContent = t.in_service.length + " of " + s.nodes.length + " core nodes in service · standby " + k.label;
    }
    for (const n of s.nodes) {
      const p = parts[n], inn = t.in_service.includes(n), w = t.waiting[n] || 0, hit = cur && cur.nodes.includes(n);
      p.g.setAttribute("class", "node" + (inn ? "" : " out")); p.wire.setAttribute("class", "wire" + (inn ? "" : " out"));
      p.dot.setAttribute("class", "dot " + (t.health[n] ? "ok" : "no"));
      p.state.textContent = inn ? "in service" : "removed";
      p.wait.textContent = "check " + (t.health[n] ? "passes" : "fails") + " · line " + w;
      p.fill.setAttribute("width", Math.min(w, 40) / 40 * 110); p.fill.setAttribute("class", "fill" + (w >= 30 ? " hot" : ""));
      p.badge.textContent = hit ? { dead: "really dead", slow: "slow", none: "recovered" }[cur.fault] || "healthy, check is wrong" : "";
      p.badge.setAttribute("class", "badge " + ((cur || fault || {}).fault === "dead" ? "dead" : "fault"));
    }
    head.setAttribute("x1", ((fin ? i - 1 : i) + 0.5) * bw); head.setAttribute("x2", ((fin ? i - 1 : i) + 0.5) * bw);
    clock.textContent = !fin ? "t = " + t.t.toFixed(2) + " s of " + ticks[ticks.length - 1].t.toFixed(2) + " s"
      : sbs.final.stopT !== null ? "t = " + sbs.final.stopT.toFixed(2) + " s · standby_stop line, end of run" : "end of run (scenario_end)";
    range.value = i;
  }
  range.oninput = () => { clearInterval(timer); btn.textContent = "Play"; frame(+range.value); };
  btn.onclick = () => {
    if (btn.textContent === "Pause") { clearInterval(timer); btn.textContent = "Play"; return; }
    if (+range.value >= +range.max) range.value = 0;
    btn.textContent = "Pause";
    timer = setInterval(() => {       // about three times faster than recorded
      const i = +range.value + 1;
      if (i > +range.max) { clearInterval(timer); btn.textContent = "Play"; return; }
      frame(i);
    }, 80);
  };
  frame(fi >= 0 ? fi : 0);
}

// Per tick of one scenario: the standby label and the node-seconds counter, from the lines before it in file order.
function standbyTrack(log, sid) {
  const at = [], lines = mine(log, sid), started = lines.find(r => r.kind === "standby_start");
  const start = lines.find(r => r.kind === "scenario_start") || {};
  let last = null, closed = 0, open = null, best = 0;
  for (const r of lines) {
    if (r.kind === "standby_start") { last = r; if (open === null) open = r.t; }
    else if (r.kind === "standby_stop") { last = r; if (open !== null) { closed += Math.max(0, r.t - open); open = null; } }
    else if (r.kind === "tick") {
      const label = !last ? "not started" : last.kind === "standby_stop" ? "stopped"
        : (r.standby || {}).state === "serving" ? "serving" : "warming";
      best = Math.max(best, closed + (open === null ? 0 : Math.max(0, r.t - open)));   // never decreases
      at.push({ label, counter: best });
    }
  }
  // After the last tick: apply the remaining lines up to scenario_end (the stop line is written after the last tick).
  const lastTick = ticksOf(lines).pop(), endAt = lines.findIndex(r => r.kind === "scenario_end");
  const tail = lines.slice(lines.indexOf(lastTick) + 1, endAt < 0 ? lines.length : endAt);
  let stopT = null;
  for (const r of tail) if (r.kind === "standby_stop") stopT = r.t;
  const label = !last ? "not started" : last.kind === "standby_stop" ? "stopped" : at.length ? at[at.length - 1].label : "warming";
  const final = { label, counter: Math.max(best, closed + (open === null || !lastTick ? 0 : Math.max(0, lastTick.t - open))), stopT };
  return { at, final, warmup: num(start.standby_warmup_s) ? start.standby_warmup_s : started && started.warmup_s };
}

// ---------------------------------------------------------------- comparison card: four strategies, both scenarios
function compare(sweepRuns) {
  const card = document.getElementById("compare");
  card.replaceChildren();
  const h = el("h2", null, "Standby strategies compared (exploratory sweep, no verdict)");
  card.append(h);
  if (!sweepRuns) { card.append(el("p", "meta", "Not run yet")); return; }
  const repeats = [...new Set(sweepRuns.map(r => r.sweep.repeat))].sort((a, b) => a - b);
  h.append(el("small", null, repeats.length + " repeats, one machine"));
  card.append(el("p", "meta", "Scenarios C and D are " + CAL + ": the sweep ran on them and the owner set the locked thresholds from its results. " +
    "Every number below is recomputed in this page from the published sweep logs. " +
    "Same ordering in all repeats is judged with the pre-registered tie tolerances. No verdict is given."));
  for (const sid of [...new Set(sweepRuns.map(r => r.sweep.scenario))].sort()) {
    const runs = sweepRuns.filter(r => r.sweep.scenario === sid), start = one(runs[0].log, "scenario_start") || {};
    const m = {}, log = (s, k) => runs.find(r => r.sweep.strategy === s && r.sweep.repeat === k).log;
    for (const s of STRATEGIES) m[s] = repeats.map(k => measure(log(s, k), sid));
    const sec = el("section", "scn");
    sec.append(el("h3", null, "Scenario " + sid + " · " + (start.title || "")));
    const span = (key, unit) => STRATEGIES.map(s => { const v = m[s].map(x => x[key]).filter(x => x !== null);
      return s + " " + (v.length ? fmt(Math.min(...v)) + " to " + fmt(Math.max(...v)) + unit : "never"); }).join(", ");
    sec.append(el("p", "headline", "Lowest to highest of the " + repeats.length + " repeats. Availability during the fault: " +
      span("availability", "%") + ". Standby node-seconds: " + span("node_seconds", "") + "."));
    const grid = el("div", "cmp");
    for (const [key, label, higher, tol] of METRICS) {
      const values = {};
      for (const s of STRATEGIES) values[s] = m[s].map(x => x[key]);
      const [pairs, same] = ordering(values, tol, higher), block = el("div", "metric");
      block.append(el("h4", null, label), el("p", "tol", "tie tolerance " + tol + (higher ? " · higher is better" : " · lower is better")));
      const table = el("table"), tr = el("tr");
      tr.append(el("th", null, "strategy"), ...repeats.map(k => el("th", null, "repeat " + k)));
      table.append(tr);
      for (const s of STRATEGIES) { const row = el("tr"); row.append(el("td", null, s), ...values[s].map(v => el("td", null, fmt(v)))); table.append(row); }
      block.append(table, el("p", same ? "same yes" : "same no", same ? "Same ordering in " + repeats.length + " of " + repeats.length + " repeats"
        : "Not the same ordering in all " + repeats.length + " repeats: the strategies do not differ reproducibly on this metric"));
      const det = el("details");
      det.append(el("summary", null, "relation per pair, repeats in order"),
        el("p", "pairs", pairs.map(([a, b, r]) => a + " vs " + b + " " + r.join("/")).join("; ")));
      block.append(det);
      grid.append(block);
    }
    sec.append(grid);
    if (sid === "C") {                // H5 is pre-registered for the reactive strategy in scenario C
      const h5 = el("div", "h5");
      h5.append(el("h4", null, "Reactive shortfall versus Warm_Up plus detection delay (tolerance " + H5_TOLERANCE_S.toFixed(1) + " s)"));
      for (const k of repeats) {
        const l = log("reactive", k), tm = reactiveTimes(l, sid), sbs = standbyTrack(l, sid);
        if (!tm) { h5.append(el("p", null, "Repeat " + k + ": cannot be computed from the log")); continue; }
        const sum = sbs.warmup + tm[1], diff = pyRound(Math.abs(tm[0] - sum), 6), ok = diff <= H5_TOLERANCE_S;
        h5.append(el("p", ok ? "same yes" : "same no", "Repeat " + k + ": shortfall " + tm[0].toFixed(2) + " s, Warm_Up " + sbs.warmup.toFixed(1) +
          " + detection " + tm[1].toFixed(2) + " = " + sum.toFixed(2) + " s, difference " + diff.toFixed(2) + " s: " + (ok ? "consistent" : "inconsistent")));
      }
      sec.append(h5);
    }
    card.append(sec);
  }
}

// ---------------------------------------------------------------- orders: one service, before and after
function serviceStage(stage, log) {
  const open = one(log, "incident_open"), gates = all(log, "gate"), after = one(log, "service_state"), probes = all(log, "check").filter(c => c.detail && c.detail.orders != null);
  stage.append(el("h2", null, "Service under test"));
  const grid = el("div", "svc");
  const card = (label, status, body) => {
    const d = el("div");
    d.append(el("span", null, label), el("b", status === 200 ? "good" : "bad", "HTTP " + status), el("code", null, JSON.stringify(body)));
    grid.append(d);
  };
  card("Before the fault", open.observed.before.status, open.observed.before.body);
  card("After the fault \"" + open.fault + "\"", open.observed.after.status, open.observed.after.body);
  if (probes.length) card("What the verifier saw from outside", probes[0].detail.orders, probes[0].detail.body);
  if (after) card("After the change was restored", after.status, after.body);
  const g = el("div");
  g.append(el("span", null, "Gate decisions on the agent's tool calls"),
    el("b", null, gates.filter(x => x.decision === "allow").length + " allowed · " + gates.filter(x => x.decision === "deny").length + " refused"),
    el("code", null, "writable: " + open.writable.join(", ")));
  grid.append(g);
  stage.append(grid);
}

// ---------------------------------------------------------------- timeline
function describe(r) {
  switch (r.kind) {
    case "incident_open": return ["opened", "", "Incident opened · " + r.locked_files + " files locked · only " + r.writable.join(", ") + " may change"];
    case "proposal": return ["proposal", "", "Policy proposed from " + r.source];
    case "agent_start": return ["agent", "", r.agent + " started with the prompt: “" + r.prompt + "”"];
    case "gate": return ["gate", r.decision === "allow" ? "good" : "bad", (r.decision === "allow" ? "Allowed " : "REFUSED ") + r.tool + " (" + r.class + ") " + r.input];
    case "scenario_start": return ["scenario", "", "Scenario " + r.scenario + " started: " + r.title + " at " + r.load_pct + "% load"];
    case "fault": return ["fault", "warn", "Scenario " + r.scenario + " · t=" + r.t + "s · " + (r.fault === "none" ? "fault cleared on " + r.nodes.join(", ") + ", it recovers" : "fault “" + r.fault + "” injected on " + r.nodes.join(", "))];
    case "remove": return ["remove", "bad", "Scenario " + r.scenario + " · t=" + r.t + "s · " + r.node + " removed from service: " + r.reason];
    case "readmit": return ["readmit", "good", "Scenario " + r.scenario + " · t=" + r.t + "s · " + r.node + " returned to service: " + r.reason];
    case "scenario_end": return ["measured", "", "Scenario " + r.scenario + " · " + r.ok_during_fault + " of " + r.sent_during_fault + " requests answered correctly during the fault (" + r.ok_pct_during_fault + "%) · fewest nodes in service: " + r.min_nodes_in_service];
    case "check": return ["check", r.ok ? "good" : "bad", (r.ok ? "Passed: " : "Failed: ") + r.name];
    case "verdict": return ["verdict", r.result === "PASS" ? "good" : "bad", "Verdict " + r.result];
    case "service_state": return ["service", "", "Service after restore answers HTTP " + r.status];
    case "restore": return ["restore", "warn", "Change restored to the state at incident open · restoration " + (r.verified ? "verified by fingerprint" : "NOT verified")];
    case "sweep_run": return ["exploratory", "", "Exploratory sweep run · scenario " + r.scenario + " · strategy " + r.strategy + " · repeat " + r.repeat + " · no verdict, no incident"];
    case "standby_signal": return ["signal", "warn", "Scenario " + r.scenario + " · t=" + r.t + "s · leading signal raised: " + r.reason];
    case "standby_start": return ["standby", r.ok === false ? "bad" : "warn", "Scenario " + r.scenario + " · t=" + r.t + "s · " + (r.ok === false
      ? "standby n5 failed to start: " + r.error : "standby n5 started (" + r.strategy + ", warm-up " + r.warmup_s + " s) because: " + r.reason)];
    case "standby_join": return ["standby", "good", "Scenario " + r.scenario + " · t=" + r.t + "s · standby n5 joined the rotation: " + r.reason];
    case "standby_stop": return ["standby", "", "Scenario " + r.scenario + " · t=" + r.t + "s · standby n5 stopped after " + r.seconds + " s running: " + r.reason];
    case "incident_close": return ["closed", r.status === "RECOVERED" ? "good" : "bad", "Incident closed: " + r.status];
    default: return [r.kind, "", ""];
  }
}

function timeline(log) {
  const ol = document.getElementById("timeline");
  ol.replaceChildren();
  for (const r of log) {
    if (r.kind === "tick") continue;   // ticks are drawn on the map and chart instead
    const [kind, cls, text] = describe(r), li = el("li", cls);
    li.append(el("time", null, r.ts ? r.ts.slice(11) : num(r.t) ? "t=" + r.t.toFixed(2) : ""), el("span", "k", kind), el("span", null, text));
    li.onclick = () => { const pre = li.querySelector("pre"); if (pre) pre.remove(); else li.append(el("pre", null, JSON.stringify(r, null, 1))); };
    ol.append(li);
  }
}

main().catch(e => { document.getElementById("stage").textContent = "Could not load the recorded runs: " + e; });
