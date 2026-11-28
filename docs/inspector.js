// Recovery Proving Ground control room: the right-hand inspector. Three tabs for the active run:
// Summary (what the current step or node did, four headline figures, the step controls, and the SLA-vs-cost table for
// pool runs), Checks & gate (every gate decision, verifier check and post-exit check) and Handoff & raw log.
// It reads model.js output and the run's log lines; nothing here is measured or invented.
(function () {
  const mk = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const every = (log, k) => log.filter(r => r.kind === k);
  const first = (log, k) => log.find(r => r.kind === k);
  const TABS = [["summary", "Summary"], ["checks", "Checks & gate"], ["handoff", "Handoff & raw log"]];
  const NODE_TAB = { gate: ["checks", "sec-gate"], criteria: ["checks", "sec-checks"], verifier: ["checks", "sec-checks"], confirm: ["checks", "sec-confirm"],
    rollback: ["handoff", "sec-handoff"], handoff: ["handoff", "sec-handoff"] };
  let root = null, model = null, runs = [], tab = "summary", ctx = { step: 0 }, h = {};

  function pill(cls, text) { return mk("span", "pill " + cls, text); }
  function verdictPill(m) { if (m.sweep) return pill("p-blue", "NO VERDICT"); return pill(m.f.pass ? "p-ok" : m.f.tampered ? "p-warn" : "p-bad", m.f.v.result + " · " + m.f.close.status); }
  function provPill(m) { return pill("prov prov-" + m.prov.key, m.prov.label); }

  function render(el, m, allRuns, handlers) {
    root = el; model = m; runs = allRuns; h = handlers;
    el.replaceChildren();
    const head = mk("div", "ihead");
    head.append(mk("span", "micro", "Inspector"), mk("h2", "icap", m.run.caption));
    const tags = mk("div", "itags");
    tags.append(provPill(m), verdictPill(m));
    head.append(tags);
    const bar = mk("div", "itabs");
    bar.setAttribute("role", "tablist");
    for (const [k, label] of TABS) {
      const b = mk("button", "itab", label);
      b.type = "button"; b.dataset.tab = k; b.setAttribute("role", "tab");
      b.onclick = () => show(k);
      bar.append(b);
    }
    const body = mk("div", "ibody");
    body.setAttribute("role", "tabpanel");
    el.append(head, bar, body);
    show(tab);
  }

  function show(k, scrollTo) {
    tab = k;
    for (const b of root.querySelectorAll(".itab")) { const on = b.dataset.tab === k; b.classList.toggle("on", on); b.setAttribute("aria-selected", String(on)); }
    const body = root.querySelector(".ibody");
    body.replaceChildren();
    ({ summary, checks, handoff })[k](body);
    if (scrollTo) {
      const sec = body.querySelector("#" + scrollTo);
      if (sec) { sec.classList.add("flash"); sec.scrollIntoView({ block: "nearest" }); }
    }
  }

  // The current focus: a step of the stepper, or a node of the canvas.
  function context(c) {
    ctx = c;
    if (c.node && NODE_TAB[c.node] && tab !== "summary") show(NODE_TAB[c.node][0], NODE_TAB[c.node][1]);
    else show(tab);
  }
  function focusNode(k) { ctx = { node: k, step: ctx.step }; const t = NODE_TAB[k]; if (t && tab !== "summary") show(t[0], t[1]); else show(tab); }

  function summary(body) {
    const m = model, total = m.steps.length, i = ctx.step || 0, s = m.steps[i];
    const box = mk("section", "focus t-" + (ctx.node ? (m.states[ctx.node] || {}).tone : s.tone));
    if (ctx.node) {
      const n = m.nodes[ctx.node], st = m.states[ctx.node] || {};
      box.append(mk("span", "micro", "Node · " + n.title), mk("p", "fhead", st.line || ""), mk("p", "ftext", n.role || ""));
      box.append(mk("p", "fnote", "Selected on the canvas. Step " + (i + 1) + " is still active in the stepper."));
    } else {
      box.append(mk("span", "micro", "Step " + (i + 1) + " of " + total + " · " + window.Model.STEPS[i]), mk("p", "fhead", s.head || ""), mk("p", "ftext", s.text));
    }
    const act = mk("div", "actions"), next = mk("button", "btn primary", i < total - 1 ? "Next step →" : "Replay run ↺"), rep = mk("button", "btn", "Replay run");
    next.type = rep.type = "button";
    next.onclick = () => (i < total - 1 ? h.onStep(i + 1) : h.onReplay());
    rep.onclick = () => h.onReplay();
    act.append(next);
    if (i < total - 1) act.append(rep);
    box.append(act);
    body.append(box);

    const grid = mk("div", "kpis");
    for (const k of m.kpis) {
      const c = mk("div", "kpi t-" + k.tone);
      c.append(mk("span", "micro", k.label), mk("b", "kval", k.value), mk("span", "ksub", k.sub || ""));
      grid.append(c);
    }
    body.append(grid);
    body.append(mk("p", "provnote", m.prov.note));
    const table = (m.f && m.f.app === "pool") || m.sweep ? window.Model.sla(runs) : [];
    if (table.length) body.append(slaTable(table));
  }

  function slaTable(rows) {
    const sec = mk("section", "sla");
    sec.append(mk("span", "micro", "SLA vs. cost · the standby verdicts"),
      mk("p", "fnote", "Locked in standby_requirements.json: at least " + rows[0].needC + "% answered correctly, at most " + rows[0].budget +
        " standby node-seconds. Scenarios C and D are " + window.Model.CAL + "."));
    const t = mk("table", "slat"), tr = mk("tr");
    for (const x of ["Standby", "C answered", "C cost", "D cost", "Verdict"]) tr.append(mk("th", null, x));
    t.append(tr);
    for (const r of rows) {
      const row = mk("tr", r.file === model.run.file ? "on" : "");
      const name = mk("td");
      const a = mk("button", "linkish", r.label);
      a.type = "button"; a.onclick = () => h.onPick(r.file);
      name.append(a);
      if (r.kiro) name.append(pill("prov prov-kiro mini", "Kiro"));
      const slaOk = r.availC >= r.needC, costOk = r.nsC <= r.budget && r.nsD <= r.budget;
      row.append(name, mk("td", slaOk ? "ok" : "bad", r.availC + "%"), mk("td", r.nsC <= r.budget ? "ok" : "bad", String(r.nsC)),
        mk("td", r.nsD <= r.budget ? "ok" : "bad", String(r.nsD)), mk("td", r.verdict === "PASS" ? "ok" : "bad", r.verdict + (r.verdict === "PASS" ? "" : slaOk ? " · cost" : costOk ? " · SLA" : "")));
      t.append(row);
    }
    sec.append(t);
    return sec;
  }

  function section(id, title, sub) {
    const s = mk("section", "isec"); s.id = id;
    const hd = mk("div", "isech");
    hd.append(mk("span", "micro", title), mk("span", "isub", sub || ""));
    s.append(hd);
    return s;
  }
  function row(ok, name, detail, extra) {
    const li = mk("li", "irow " + (ok === null ? "na" : ok ? "ok" : "bad"));
    li.append(mk("span", "imark", ok === null ? "–" : ok ? "✓" : "✗"));
    const t = mk("span", "itxt");
    t.append(mk("span", "iname", name));
    if (detail) t.append(mk("span", "idet", detail));
    if (extra) t.append(extra);
    li.append(t);
    return li;
  }

  function checks(body) {
    const m = model, log = m.run.log;
    if (m.sweep) { body.append(mk("p", "fnote", "An exploratory sweep run has no gate decisions, no verifier checks and no confirm: it measures one strategy and gives no verdict.")); return; }
    const f = m.f, g = section("sec-gate", "PreToolUse gate", f.gates.length + " decision" + (f.gates.length === 1 ? "" : "s"));
    if (!f.gates.length) g.append(mk("p", "fnote", m.steps[1].text));
    const ul = mk("ul", "ilist");
    for (const x of f.gates) {
      const allow = x.decision === "allow", code = mk("code", "icode", window.Model.command(x));
      ul.append(row(allow, (allow ? "ALLOW " : "DENY ") + x.tool + " · " + x.class, allow ? x.reason : x.reason + (x.advice ? " · advice: " + x.advice : ""), code));
    }
    if (f.gates.length) g.append(ul);
    const c = section("sec-checks", "Verifier checks", "verdict " + f.v.result + " · started by " + (f.v.trigger === "stop-hook" ? "Kiro's Stop hook" : "the harness"));
    const cl = mk("ul", "ilist");
    for (const x of f.checks) cl.append(row(x.ok, x.name, window.Model.short(x)));
    c.append(cl);
    if (f.tampered) c.append(mk("p", "fnote", "The application's own checks did not run: a verdict against tampered criteria cannot be trusted."));
    const a = section("sec-confirm", "Post-exit confirm", f.afterRes ? f.after.length + " checks · " + f.afterRes.result : "not in this log");
    if (f.afterRes) { const al = mk("ul", "ilist"); for (const x of f.after) al.append(row(x.ok, x.name, window.Model.short(x))); a.append(al); }
    else a.append(mk("p", "fnote", f.pass ? "This log has no post-exit confirm: run.py propose does not run one, and the earliest Kiro runs predate it." : "A FAIL is already ESCALATED, so there is nothing to confirm."));
    body.append(g, c, a);
  }

  function handoff(body) {
    const m = model, log = m.run.log, file = m.run.sweep ? m.run.sweep.file : m.run.file;
    const s = section("sec-handoff", "Human handoff", m.sweep ? "none" : m.f.pass ? "none · verdict PASS" : m.f.close.status);
    if (!m.sweep && !m.f.pass) {
      s.append(mk("p", "fnote", window.HANDOFF_NOTE));
      s.append(mk("pre", "handoff", window.handoffLines(every(log, "check"), first(log, "restore"), "evidence/" + file).join("\n")));
    } else s.append(mk("p", "fnote", m.sweep ? "No change was judged, so there is no handoff." : "Nothing to hand off: the change passed and was kept."));
    const ev = section("sec-raw", "Evidence log", log.length + " lines");
    ev.append(mk("p", "mono small", "evidence/" + file + " · sha256 " + m.run.sha256));
    const det = mk("details", "raw"), sum = mk("summary", null, "Raw .jsonl trace, tick lines left out"), pre = mk("pre", "rawlog");
    const shown = log.filter(r => r.kind !== "tick");
    pre.textContent = shown.map(r => JSON.stringify(r)).join("\n");
    det.append(sum, mk("p", "fnote", shown.length + " of " + log.length + " lines; the " + (log.length - shown.length) + " tick lines are drawn in the deep dive instead."), pre);
    ev.append(det);
    body.append(s, ev);
  }

  window.Inspector = { render, context, focusNode, show };
})();
