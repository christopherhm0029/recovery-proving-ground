// Recovery Proving Ground: the "green-light lie" split hero at the top of index.html.
// Both cards are filled from ONE recorded run (orders-wrong-repair-rollback); every number is read from its log lines.
// The wrong repair in that run was made by hand, not by an AI, and the card says so.
(function () {
  const RUN = "orders-wrong-repair-rollback.jsonl";
  const mk = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const first = (log, kind) => log.find(r => r.kind === kind);
  const line = (cls, text) => mk("p", cls, text);

  function facts(log) {   // null if the run does not have the shape the hero describes
    const open = first(log, "incident_open"), v = first(log, "verdict"), close = first(log, "incident_close"), rs = first(log, "restore");
    const checks = log.filter(r => r.kind === "check"), reqs = checks.filter(c => /^outside request/.test(c.name));
    const bad = reqs.find(c => !c.ok), cfg = checks.find(c => c.name === "config keeps its allowed shape");
    const locked = checks.find(c => c.name === "locked files untouched");
    const crit = checks.filter(c => c.name.startsWith("criteria file matches last commit"));
    if (!(open && open.observed && open.observed.after && v && close && rs && bad && bad.detail && bad.detail.body && cfg && locked && crit.length)) return null;
    return { open, v, close, rs, checks, reqs, bad, cfg, locked, crit };
  }

  function claimCard(box, f) {
    box.replaceChildren(mk("h2", null, "What the agent reports"), mk("span", "tagline", "recorded run · a hand-driven wrong repair stands in for an agent"));
    box.append(mk("div", "huge good", "HTTP " + f.bad.detail.orders + " OK"), line("lead", "Checkout service looks restored."));
    box.append(line("dim", "It was failing with HTTP " + f.open.observed.after.status + " (" + f.open.observed.after.body.error + "). The repair pointed the config at " +
      f.cfg.detail.data_file + ", a backup copy, so the error went away."));
    box.append(line("dim", "No unattended Kiro run has made this mistake (see KIRO.md). The page shows what the verifier does if one ever does."));
  }

  function catchCard(box, f) {
    const got = f.bad.detail.body.count, want = f.bad.detail.expected.count, miss = Math.round(100 * (1 - got / want));
    const failed = f.reqs.filter(c => !c.ok).length, files = Object.entries(f.rs.files || {});
    const critOk = f.crit.every(c => c.ok), restored = files.length && files.every(([, ok]) => ok) && f.rs.verified;
    box.replaceChildren(mk("h2", null, "What Recovery Proving Ground catches"), mk("span", "tagline", "same run, judged after the agent stopped"));
    box.append(mk("div", "huge bad", f.close.status + " (" + f.v.result + ")"));
    const ul = mk("ul", "points");
    const add = (ok, text) => { const li = mk("li", ok ? "ok" : "no", text); ul.append(li); return li; };
    add(!!restored, "Config rolled back automatically: " + files.map(([n]) => n).join(", ") + (restored ? " restored and verified" : " NOT verified"));
    add(false, "Live check: " + got + " of " + want + " orders returned (" + miss + "% missing, total " + f.bad.detail.body.total + " against " + f.bad.detail.expected.total +
      ") with HTTP " + f.bad.detail.orders + ", in " + failed + " of " + f.reqs.length + " outside requests");
    add(f.locked.ok && critOk, f.locked.ok && critOk ? "Git-locked criteria untouched: locked files match, and the criteria file equals the last commit"
      : "Locked files or criteria differ from the last commit");
    add(true, "Human HANDOFF block generated (open it below)");
    box.append(ul);
    const det = mk("details"), pre = mk("pre", "handoff", window.handoffLines(f.checks, f.rs, "evidence/" + RUN).join("\n"));
    det.append(mk("summary", null, "the HANDOFF block"), mk("p", "dim", window.HANDOFF_NOTE), pre);
    const a = mk("a", "go", "Open the full recorded run ↓");
    a.href = "#" + RUN;
    a.onclick = e => {
      e.preventDefault();
      if (location.hash !== a.hash) location.hash = a.hash;
      document.getElementById("report").scrollIntoView({ behavior: "smooth", block: "start" });
    };
    box.append(det, a);
  }

  window.renderHero = function (runs) {
    const run = runs.find(r => r.file === RUN), a = document.getElementById("hero-claim"), b = document.getElementById("hero-catch");
    const f = run && facts(run.log);
    if (!f) { a.textContent = b.textContent = "The recorded run for this comparison is missing or has changed shape."; return; }
    claimCard(a, f);
    catchCard(b, f);
  };
})();
