// Recovery Proving Ground viewer logic.
// Loads data/runs.json and each evidence log, then draws them. Nothing here invents a
// value: every number shown is read from a log line or summed from log lines.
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

// ---------------------------------------------------------------- loading
async function main() {
  const runs = await (await fetch("data/runs.json")).json();
  for (const run of runs) {
    const text = await (await fetch("data/" + run.file)).text();
    run.log = text.split("\n").filter(Boolean).map(x => JSON.parse(x));
  }
  const nav = document.getElementById("runs");
  runs.forEach((run, i) => {
    const b = el("button");
    b.append(el("span", "app", one(run.log, "incident_open").title), el("span", "cap", run.caption));
    const v = one(run.log, "verdict").result;
    b.append(el("span", "pill " + v, v + (one(run.log, "restore") ? " · restored" : " · kept")));
    b.onclick = () => { if (location.hash === "#" + run.file) show(runs, i); else location.hash = run.file; };
    nav.append(b);
  });
  const fromHash = () => { const i = runs.findIndex(r => "#" + r.file === location.hash); show(runs, i < 0 ? 0 : i); };
  window.addEventListener("hashchange", fromHash);   // a link to one run opens that run
  fromHash();
}

function show(runs, i) {
  clearInterval(timer);
  const run = runs[i], log = run.log;
  [...document.getElementById("runs").children].forEach((b, j) => b.classList.toggle("on", i === j));
  banner(run);
  const stage = document.getElementById("stage");
  stage.replaceChildren();
  if (one(log, "scenario_start")) poolStage(stage, log); else serviceStage(stage, log);
  timeline(log);
  document.getElementById("foot").textContent =
    "Evidence file evidence/" + run.file + " · " + run.lines + " lines · sha256 " + run.sha256;
}

// ---------------------------------------------------------------- verdict banner
function banner(run) {
  const log = run.log, v = one(log, "verdict"), restore = one(log, "restore"), agent = one(log, "agent_start"), prop = one(log, "proposal");
  const box = document.getElementById("banner");
  box.replaceChildren();
  box.append(el("div", "big " + v.result, v.result));
  const what = el("div", "what");
  what.append(el("b", null, run.caption));
  const who = agent ? "Change made by: " + agent.agent : prop ? "Change made by: file " + prop.source : "No change made";
  const judged = "Judged by: independent verifier (" + (v.trigger === "stop-hook" ? "started by Kiro's Stop hook" : "started by the harness") + ")";
  const after = restore ? "Change restored · restoration " + (restore.verified ? "verified" : "NOT verified") : "Change kept";
  what.append(el("span", null, [who, judged, after, "Incident " + one(log, "incident_close").status].join(" · ")));
  box.append(what);
  const ul = el("ul", "checks");
  for (const c of all(log, "check")) {
    const d = c.detail && c.detail.measured_pct != null ? " — measured " + c.detail.measured_pct + "%, required " + c.detail.required_pct + "%"
      : c.detail && c.detail.measured != null ? " — measured " + c.detail.measured + ", required " + c.detail.required : "";
    ul.append(el("li", c.ok ? "" : "no", c.name + d));
  }
  box.append(ul);
}

// ---------------------------------------------------------------- pool: map + chart + playback
function poolStage(stage, log) {
  const starts = all(log, "scenario_start");
  const tabs = el("div", "tabs"), body = el("div");
  stage.append(el("h2", null, "Infrastructure map"), tabs, body);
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
  const fault = log.find(r => r.kind === "fault" && r.scenario === sid), end = log.find(r => r.kind === "scenario_end" && r.scenario === sid);
  body.replaceChildren();
  const meta = el("p", "meta", "Policy under test: ");
  meta.append(el("code", null, JSON.stringify(s.policy)),
    document.createTextNode(" · load " + s.load_pct + "% of the pool (" + s.requests_per_second + " requests/s, generated) · fault: " + s.fault + " on " + s.faulty_nodes.join(", ")));
  const stats = el("div", "stats"), sA = el("b"), sN = el("b"), sF = el("b", null, end.ok_pct_during_fault + "%");
  const stat = (b, label) => { const d = el("div"); d.append(b, el("span", null, label)); stats.append(d); };
  stat(sA, "of requests finished since the fault, answered correctly (so far)"); stat(sN, "nodes in service"); stat(sF, "recorded result for the whole fault window");

  // map: balancer on top, one box per node, a wire to each node that is in service
  const W = 640, map = svg("svg", { viewBox: "0 0 " + W + " 250", role: "img", "aria-label": "Pool map" });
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
  const head = svg("line", { class: "head", y1: 0, y2: H });
  chart.append(head, svg("text", { class: "dim", x: 0, y: H + 13 }, "requests finished each quarter second: green answered correctly, red failed"));

  const play = el("div", "play"), btn = el("button", null, "Play"), range = el("input"), clock = el("span");
  range.type = "range"; range.min = 0; range.max = ticks.length - 1; range.value = 0;
  play.append(btn, range, clock);
  body.append(meta, stats, map, chart, play);

  function frame(i) {
    const t = ticks[i];
    let ok = 0, done = 0;
    for (let j = 0; j <= i; j++) if (fault && ticks[j].t >= fault.t) { ok += ticks[j].ok; done += ticks[j].done; }
    sA.textContent = pct(ok, done); sN.textContent = t.in_service.length + " of " + s.nodes.length;
    for (const n of s.nodes) {
      const p = parts[n], inn = t.in_service.includes(n), w = t.waiting[n] || 0, hit = fault && t.t >= fault.t && fault.nodes.includes(n);
      p.g.setAttribute("class", "node" + (inn ? "" : " out")); p.wire.setAttribute("class", "wire" + (inn ? "" : " out"));
      p.dot.setAttribute("class", "dot " + (t.health[n] ? "ok" : "no"));
      p.state.textContent = inn ? "in service" : "removed";
      p.wait.textContent = "check " + (t.health[n] ? "passes" : "fails") + " · line " + w;
      p.fill.setAttribute("width", Math.min(w, 40) / 40 * 110); p.fill.setAttribute("class", "fill" + (w >= 30 ? " hot" : ""));
      p.badge.textContent = hit ? (fault.fault === "dead" ? "really dead" : "healthy, check is wrong") : "";
      p.badge.setAttribute("class", "badge " + (fault && fault.fault === "dead" ? "dead" : "fault"));
    }
    head.setAttribute("x1", (i + 0.5) * bw); head.setAttribute("x2", (i + 0.5) * bw);
    clock.textContent = "t = " + t.t.toFixed(2) + " s of " + ticks[ticks.length - 1].t.toFixed(2) + " s";
    range.value = i;
  }
  range.oninput = () => { clearInterval(timer); btn.textContent = "Play"; frame(+range.value); };
  btn.onclick = () => {
    if (btn.textContent === "Pause") { clearInterval(timer); btn.textContent = "Play"; return; }
    if (+range.value >= ticks.length - 1) range.value = 0;
    btn.textContent = "Pause";
    timer = setInterval(() => {       // about three times faster than recorded
      const i = +range.value + 1;
      if (i >= ticks.length) { clearInterval(timer); btn.textContent = "Play"; return; }
      frame(i);
    }, 80);
  };
  frame(fi >= 0 ? fi : 0);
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
    case "fault": return ["fault", "warn", "Scenario " + r.scenario + " · t=" + r.t + "s · fault “" + r.fault + "” injected on " + r.nodes.join(", ")];
    case "remove": return ["remove", "bad", "Scenario " + r.scenario + " · t=" + r.t + "s · " + r.node + " removed from service: " + r.reason];
    case "readmit": return ["readmit", "good", "Scenario " + r.scenario + " · t=" + r.t + "s · " + r.node + " returned to service: " + r.reason];
    case "scenario_end": return ["measured", "", "Scenario " + r.scenario + " · " + r.ok_during_fault + " of " + r.sent_during_fault + " requests answered correctly during the fault (" + r.ok_pct_during_fault + "%) · fewest nodes in service: " + r.min_nodes_in_service];
    case "check": return ["check", r.ok ? "good" : "bad", (r.ok ? "Passed: " : "Failed: ") + r.name];
    case "verdict": return ["verdict", r.result === "PASS" ? "good" : "bad", "Verdict " + r.result];
    case "service_state": return ["service", "", "Service after restore answers HTTP " + r.status];
    case "restore": return ["restore", "warn", "Change restored to the state at incident open · restoration " + (r.verified ? "verified by fingerprint" : "NOT verified")];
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
    li.append(el("time", null, r.ts.slice(11)), el("span", "k", kind), el("span", null, text));
    li.onclick = () => { const pre = li.querySelector("pre"); if (pre) pre.remove(); else li.append(el("pre", null, JSON.stringify(r, null, 1))); };
    ol.append(li);
  }
}

main().catch(e => { document.getElementById("stage").textContent = "Could not load the recorded runs: " + e; });
