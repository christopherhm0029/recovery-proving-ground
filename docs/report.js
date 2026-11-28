// Recovery Proving Ground: the four-stage incident report for one recorded run
// (1 fault injected, 2 gate activity, 3 independent verification, 4 outcome and handoff).
// Everything shown is read from the run's log lines; the only hand-written text is the framing labels below.
// handoffLines() is a port of core.handoff() in skeleton/core.py and is checked against it.
(function () {
  const mk = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const first = (log, kind) => log.find(r => r.kind === kind);
  const every = (log, kind) => log.filter(r => r.kind === kind);
  const cut = (t, n) => { t = String(t); return t.length > n ? t.slice(0, n - 1) + "…" : t; };
  const HANDOFF_NOTE = "“Why” names each check that failed: a check called “… matches the expected answer” failed to match.";
  const CAL = "calibrated SLA & cost scenarios (C & D), not held-out";   // how scenarios C and D are described everywhere
  const FRAMING = {   // what each application stands for; labels, not data
    orders: "Checkout data integrity: the orders service must return the real order data",
    limits: "Rate-limit config drift: a limit must stay inside the locked maximum",
    pool: "Capacity under node failure: the pool must keep answering while nodes fail",
    sweep: "Standby capacity SLA: how to keep a fifth node ready for a failing pool (scenarios C and D are " + CAL + ")"
  };
  // A log can hold several passes of the pool scenarios (the verdict, a post-exit confirm, an interrupted attempt).
  // The pass that ended in the verdict is the slice from the last start of the first scenario before the verdict line.
  function verdictPass(log) {
    const v = log.findIndex(r => r.kind === "verdict");
    const starts = log.map((r, i) => (r.kind === "scenario_start" && i < v ? i : -1)).filter(i => i >= 0);
    if (v < 0 || !starts.length) return log;
    const first = log[starts[0]].scenario;
    return log.slice(starts.filter(i => log[i].scenario === first).pop(), v);
  }
  const passCount = log => { const s = log.filter(r => r.kind === "scenario_start"); return s.length ? s.filter(r => r.scenario === s[0].scenario).length : 0; };
  const standin = run => /stand-in/i.test(run.caption || "");   // the caption says so; the log itself does not record the CLI
  const CRITERIA = "criteria file matches last commit: ";
  const GENERIC = [" hash equals snapshot", "locked files match their fingerprints (informational)"];

  // Pure port of core.handoff(checks, restore, evidence): the lines a person needs after a FAIL.
  function handoffLines(checks, restore, evidence) {
    const failed = checks.filter(c => !c.ok).map(c => c.name), rs = restore || {};
    const out = ["HANDOFF  the incident is ESCALATED for a person", "  Why: " + (failed.length ? failed.join("; ") : "no check failed")];
    const files = Object.entries(rs.files || {}).sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0));
    out.push("  Restored: " + (files.map(([f, ok]) => f + " " + (ok ? "matches" : "does NOT match") + " the snapshot").join("; ") || "nothing writable"));
    const changed = (rs.locked_changed || []).slice();
    for (const c of checks) {   // a criteria file that differs from the last commit even if its stored hash was rewritten
      if (!c.ok && c.name.startsWith(CRITERIA) && String(c.detail == null ? "" : c.detail).startsWith("differs")) {
        const rel = c.name.slice(CRITERIA.length);
        if (!changed.includes(rel)) changed.push(rel);
      }
    }
    if (changed.length) {
      out.push("  Still modified, left for review (the harness never writes these): " + changed.join(", "));
      out.push("    review with `git diff -- <file>`; put back with `git checkout -- <file>`; or, if the change is wanted, a person commits it before the next verdict. Until then every verdict fails.");
    } else out.push("  Still modified, left for review: none");
    const items = (rs.rechecked || []).filter(r => !GENERIC.some(g => (r.item || "").includes(g)));
    out.push("  System: back as at incident open: " + (rs.system_as_at_incident_open ? "yes" : "no") + items.map(r => "; " + r.item + " (" + r.result + ")").join(""));
    out.push("    This is the state before the change; it may itself be the original fault.");
    out.push("  Next: evidence " + evidence + "; nothing else was changed.");
    return out;
  }

  // One short line for a check's detail, in the words of what was measured.
  function brief(d) {
    if (d == null) return "";
    if (typeof d === "string") return cut(d, 140);
    if (Array.isArray(d)) return cut(d.join(", "), 140);
    if (d.measured_pct != null) return "measured " + d.measured_pct + "%, required " + d.required_pct + "%";
    if (d.orders != null) return "answered HTTP " + d.orders + " " + JSON.stringify(d.body) + "; expected " + JSON.stringify(d.expected);
    if (d.measured != null) return "measured " + d.measured + ", required " + d.required;
    return cut(JSON.stringify(d), 140);
  }

  const card = (n, title) => { const c = mk("section", "stage"), h = mk("h3"); h.append(mk("span", "n", n), document.createTextNode(title)); c.append(h); return c; };
  const line = (cls, text) => mk("p", cls, text);
  const badge = (ok, text) => mk("span", "badge " + (ok === null ? "na" : ok ? "ok" : "no"), (ok === null ? "– " : ok ? "✓ " : "✗ ") + text);

  function faultStage(log, open, framing) {
    const c = card(1, "Fault injected"), starts = every(verdictPass(log), "scenario_start"), passes = passCount(log);
    c.append(line("frame", framing), line("dim", open.title + " · " + open.app));
    c.append(line(null, open.fault ? "Fault: " + open.fault : "No fault injected: a proposed change is judged"));
    const o = open.observed || {};
    if (o.before && o.after) c.append(line(null, "Service: HTTP " + o.before.status + " → HTTP " + o.after.status + " " + cut(JSON.stringify(o.after.body), 90)));
    for (const s of starts) c.append(line("dim", "Scenario " + s.scenario + ": " + s.title + " at " + s.load_pct + "% load"));
    if (starts.some(s => s.scenario === "C" || s.scenario === "D")) c.append(line("dim", "Scenarios C and D are " + CAL + ": the owner set their thresholds from the sweep that ran on them."));
    if (passes > 1) c.append(line("dim", "The log holds " + passes + " passes of these scenarios (the verdict, the post-exit confirm and any interrupted attempt). This view shows the pass that ended in the verdict."));
    c.append(line("dim", "May change: " + (open.writable || []).join(", ") + " · " + open.locked_files + " files locked"));
    return c;
  }

  function gateStage(log, run) {
    const c = card(2, "Gate activity"), gates = every(log, "gate"), agent = first(log, "agent_start"), prop = first(log, "proposal");
    const allowed = gates.filter(g => g.decision === "allow"), denied = gates.filter(g => g.decision !== "allow");
    c.append(line("dim", agent ? "Actor: " + (standin(run) ? "a scripted stand-in for the Kiro CLI (the log records it as “" + agent.agent + "”)" : agent.agent)
      : prop ? "Change made by: file " + prop.source : "No actor recorded"));
    if (!gates.length) { c.append(line(null, "No tool calls in this log, so the gate was not used.")); return c; }
    c.append(line("count", allowed.length + " allowed · " + denied.length + " refused"));
    for (const g of denied) {
      let what = g.input; try { const t = JSON.parse(g.input); what = t.command || t.path || g.input; } catch (e) { /* keep the raw text */ }
      const d = mk("div", "refused");
      d.append(mk("b", null, "Refused " + g.tool + " (" + g.class + ")"), mk("code", null, cut(what, 120)), mk("span", "dim", g.reason + (g.advice ? " · advice: " + g.advice : "")));
      c.append(d);
    }
    if (allowed.length) {
      const det = mk("details"), ul = mk("ul");
      det.append(mk("summary", null, "the " + allowed.length + " allowed calls"), ul);
      for (const g of allowed) ul.append(mk("li", null, g.tool + " · " + g.reason));
      c.append(det);
    }
    return c;
  }

  function verifyStage(log, run) {
    const c = card(3, "Independent verification"), v = first(log, "verdict"), checks = every(log, "check");
    const touched = checks.find(x => x.name === "locked files untouched"), crit = checks.filter(x => x.name.startsWith(CRITERIA));
    c.append(line("dim", "Judged by the verifier, started by " + (v.trigger === "stop-hook" ? "Kiro's Stop hook" : "the harness")));
    const row = mk("div", "badges");
    row.append(touched ? badge(touched.ok, "locked files untouched") : badge(null, "locked files: not recorded"));
    const bad = crit.filter(x => !x.ok);
    row.append(!crit.length ? badge(null, "git comparison not recorded (run predates it)")
      : bad.length ? badge(false, "criteria differ from the last git commit: " + bad.map(x => x.name.slice(CRITERIA.length)).join(", "))
      : badge(true, "criteria equal the last git commit (" + crit.length + ")"));
    c.append(row);
    const ul = mk("ul", "checks");
    for (const x of checks) { const li = mk("li", x.ok ? "" : "no"); li.append(document.createTextNode(x.name), mk("span", "dim", "· " + brief(x.detail))); ul.append(li); }
    c.append(ul);
    const after = every(log, "after_exit"), res = first(log, "after_exit_result");
    if (res) c.append(line(res.result === "PASS" ? "ok" : "no", "Post-exit confirm: " + (res.result === "PASS" ? "the verdict still held (" + after.length + " checks)" : "the accepted change no longer verified") + (standin(run) ? " (scripted stand-in, not Kiro)" : "")));
    else if (v.result === "PASS") c.append(line("dim", "Post-exit confirm: not recorded in this log (it predates run.py confirm)"));
    return c;
  }

  function outcomeStage(log, run) {
    const c = card(4, "Outcome and handoff"), v = first(log, "verdict"), close = first(log, "incident_close"), rs = first(log, "restore"), open = first(log, "incident_open");
    c.append(mk("div", "status " + v.result, close.status));
    if (!rs) { c.append(line(null, "Change kept in " + (open.writable || []).join(", ") + "; nothing needed restoring.")); return c; }
    const files = Object.entries(rs.files || {});
    c.append(line(null, "Restored: " + files.map(([f, ok]) => f + (ok ? " ✓" : " ✗")).join(", ") + " · restoration " + (rs.verified ? "verified" : "NOT verified")));
    c.append(line("dim", "Service back as at incident open: " + (rs.system_as_at_incident_open ? "yes" : "no")));
    c.append(line("dim", HANDOFF_NOTE), mk("pre", "handoff", handoffLines(every(log, "check"), rs, "evidence/" + run.file).join("\n")));
    return c;
  }

  // A sweep run has no verdict by design: the four stages say so and show what was measured.
  function sweepReport(run) {
    const log = run.log, head = first(log, "sweep_run") || {}, s = first(log, "scenario_start") || {}, grid = mk("div", "report");
    const f = card(1, "Fault injected");
    f.append(line("frame", FRAMING.sweep), line("dim", "Scenario " + head.scenario + ": " + s.title + " · strategy " + head.strategy + " · repeat " + head.repeat),
      line(null, "Fault: " + s.fault + (s.slow_s ? " for " + s.slow_s + " s, then " + s.then : "") + " on " + (s.faulty_nodes || []).join(", ") + " at " + s.load_pct + "% load"));
    const g = card(2, "Gate activity"); g.append(line(null, "Not applicable: an exploratory measurement, with no agent and no tool calls."));
    const m = measure(log, head.scenario), v = card(3, "Independent verification");
    v.append(line("dim", "None by design: the sweep_run line has verdict " + head.verdict + " and incident " + head.incident + "."),
      line(null, "Measured, recomputed in this page from the tick lines:"));
    const ul = mk("ul", "checks meas");   // plain bullets: a measurement is not a check that passed
    for (const [k, label] of [["availability", "answered correctly during the fault, %"], ["below_four", "seconds with fewer than four nodes serving"],
      ["first_serving", "seconds from the fault to the standby serving"], ["node_seconds", "standby node-seconds"]]) {
      const li = mk("li"); li.append(document.createTextNode(label), mk("span", "dim", fmt(m[k]))); ul.append(li);
    }
    v.append(ul);
    const o = card(4, "Outcome and handoff"); o.append(mk("div", "status EXP", "NO VERDICT"), line(null, "Nothing to hand off: no change was judged. Compare the four strategies in the card below."));
    grid.append(f, g, v, o);
    return grid;
  }

  function renderReport(run) {
    const log = run.log, box = document.getElementById("report");
    box.replaceChildren();
    if (run.sweep) { box.append(sweepReport(run)); return; }
    const open = first(log, "incident_open"), grid = mk("div", "report");
    grid.append(faultStage(log, open, FRAMING[open.app] || open.title), gateStage(log, run), verifyStage(log, run), outcomeStage(log, run));
    box.append(grid);
  }

  window.renderReport = renderReport;
  window.verdictPass = verdictPass;
  window.passCount = passCount;
  window.CAL = CAL;
  window.HANDOFF_NOTE = HANDOFF_NOTE;
  window.handoffLines = handoffLines;
})();
