// Recovery Proving Ground viewer: loading, the metric ports and the evidence deep dive.
// getText() reads data/bundle.js (or fetches data/); measure() and the ordering helpers are ports of apps/pool/standby.py
// and sweep.py; standbyTrack() follows the standby per tick; compare() and timeline() draw part of the deep dive
// (the architecture diagram, chart and service panels are in deep.js).
// Nothing here invents a value: every number shown is read from a log line or summed from log lines. Wired up by app.js.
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

