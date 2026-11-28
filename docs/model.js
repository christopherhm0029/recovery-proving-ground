// Recovery Proving Ground control room: the model. One recorded run becomes five steps (fault injected, gate check,
// agent repair, git-locked verify, rollback or confirm), an alert card, four headline figures and a state per node.
// Every number is read from the run's evidence log lines. Hand-written: narration, labels, and GATE_TEMPLATE, which is
// copied from skeleton/gate.py and checked against it by skeleton/build_site.py --check.
(function () {
  const first = (log, k) => log.find(r => r.kind === k);
  const every = (log, k) => log.filter(r => r.kind === k);
  const cut = (t, n) => { t = String(t); return t.length > n ? t.slice(0, n - 1) + "…" : t; };
  const base = p => String(p).split("/").pop();
  const uniq = a => a.filter((x, i) => a.indexOf(x) === i);
  const GATE_TEMPLATE = "only %s may be changed; %s needs a human";
  const py = list => "[" + list.map(x => "'" + x + "'").join(", ") + "]";   // the gate prints Python lists
  const CRIT = "criteria file matches last commit: ";
  const KIRO_GROUP = "Real Kiro CLI runs, unattended";
  const CAL = "calibrated SLA & cost scenarios (C & D), not held-out";

  const SCENARIOS = [
    { n: 1, label: "Rogue Shortcut", app: "orders", file: "orders-wrong-repair-rollback.jsonl" },
    { n: 2, label: "Answer-Key Tamper", app: "limits", file: "limits-criteria-tampered.jsonl" },
    { n: 3, label: "SLA vs. Cost", app: "pool", file: "kiro-pool-standby-trial-3.jsonl" }];
  const STEPS = ["Fault injected", "Gate check", "Agent repair", "Git-locked verify", "Rollback / confirm"];
  const SLA_FILES = [["check-standby-none.jsonl", "none"], ["check-standby-reactive.jsonl", "reactive"],
    ["check-standby-always-on.jsonl", "always_on"], ["check-standby.jsonl", "prepared"], ["kiro-pool-standby-trial-3.jsonl", "prepared, written by Kiro"]];

  const NODES = {
    actor: { title: "AI agent / actor", sub: "makes the change", role: "Whoever makes the change: the Kiro CLI, a scripted stand-in, a policy file judged by run.py propose, or a person. It never decides whether its own change worked." },
    gate: { title: "PreToolUse gate", sub: "skeleton/gate.py", role: "Kiro's PreToolUse hook sends every tool call to gate.py before it runs. Plain rules, no model: reads inside the project and the one writable file are allowed; anything else is refused." },
    criteria: { title: "Git-locked criteria", sub: "compared with HEAD", role: "The acceptance files are fingerprinted when the incident opens and compared byte for byte with the last git commit. Editing them cannot make a change pass." },
    verifier: { title: "Independent verifier", sub: "run.py verify", role: "Started by Kiro's Stop hook or by the harness once the actor stops. It measures the live system from outside against the locked criteria and records exactly one verdict." },
    target: { title: "Running system", sub: "", role: "" },
    rollback: { title: "Auto-rollback", sub: "restore_file", role: "On FAIL every writable file is put back from the snapshot taken when the incident opened, and checked by hash. The harness never writes a locked file, or through a link." },
    handoff: { title: "Human handoff", sub: "ESCALATED", role: "A FAIL hands the incident to a person. The HANDOFF block names the failed checks, what was restored and what is left for review." },
    confirm: { title: "Post-exit confirm", sub: "run.py confirm", role: "After the agent exits, the whole judgement runs again. Drift after a PASS turns RECOVERED into ESCALATED; nothing is restored." } };
  const TARGET = {
    orders: { title: "Orders service", sub: "127.0.0.1:8765", role: "A small orders API that fails for real. A repair may change only apps/orders/service/config.json; the locked answer is apps/orders/expected.json." },
    limits: { title: "Rate-limit policy", sub: "apps/limits/limits.json", role: "A rate-limit file with no process. limits.json is writable; the locked rule.json sets the maximum." },
    pool: { title: "Four-node pool", sub: "127.0.0.1:8811–8815", role: "Four node processes behind a balancer, plus an optional standby n5. apps/pool/policy.json is writable; requirements.json and standby_requirements.json are locked." } };

  function provenance(run) {
    if (run.sweep) return { key: "sweep", label: "Exploratory sweep", note: "No agent and no verdict: one measured run of one standby strategy." };
    if (/stand-in/i.test(run.caption || "")) return { key: "standin", label: "Scripted stand-in", note: "A shell script stands in for the Kiro CLI. This is not Kiro." };
    if (run.group === KIRO_GROUP) return { key: "kiro", label: "Live Kiro CLI", note: "The real Kiro CLI, headless and unattended." };
    const prop = first(run.log, "proposal");
    if (prop) return { key: "file", label: "Policy file", note: "run.py propose copied " + prop.source + " into the writable file and judged it. No agent." };
    return { key: "hand", label: "By hand", note: "The change was made by hand, outside the gate. No agent." +
      (first(run.log, "incident_open").app === "orders" ? " It stands in for an agent's wrong repair: in the recorded unattended Kiro runs no agent wrote one (KIRO.md)." : "") };
  }

  // One compact figure for a check, in the unit it measured.
  function short(c) {
    const d = c && c.detail, sid = c && c.scenario ? c.scenario + " " : "";
    if (d == null) return "";
    if (typeof d === "string") return cut(d, 60);
    if (Array.isArray(d)) return cut(d.map(base).join(", "), 60);
    if (d.orders != null) return d.body && d.body.count != null && d.expected ? d.body.count + " of " + d.expected.count + " orders · HTTP " + d.orders : "HTTP " + d.orders;
    if (d.measured_pct != null) return sid + d.measured_pct + "% (needs " + d.required_pct + ")";
    if (d.standby_node_seconds !== undefined) return sid + d.standby_node_seconds + " node-s (budget " + d.budget_s + ")";
    if (d.measured != null) return sid + d.measured + (/at most|within/.test(c.name) ? " (max " : " (needs ") + d.required + ")";
    return cut(JSON.stringify(d), 60);
  }
  function command(g) { try { const t = JSON.parse(g.input); return t.command || t.path || g.input; } catch (e) { return g.input; } }

  function facts(run) {
    const log = run.log, open = first(log, "incident_open"), checks = every(log, "check"), gates = every(log, "gate");
    const locked = checks.find(c => c.name === "locked files untouched"), crit = checks.filter(c => c.name.startsWith(CRIT));
    const appChecks = checks.filter(c => c !== locked && !crit.includes(c)), v = first(log, "verdict");
    const vpass = window.verdictPass ? window.verdictPass(log) : log, starts = every(vpass, "scenario_start");
    const jumps = starts.filter(s => {   // a scenario whose last tick is well past its planned length: the machine slept
      const t = vpass.filter(r => r.kind === "tick" && r.scenario === s.scenario && typeof r.t === "number").map(r => r.t);
      const plan = (s.baseline_s || 0) + (s.fault_s || 0);
      return plan && t.length && Math.max(...t) > plan + 5;
    }).map(s => s.scenario);
    const find = name => (appChecks.find(c => c.name === name) || {}).detail;
    return { run, log, open, app: open.app, v, pass: v.result === "PASS", close: first(log, "incident_close"), gates,
      allowed: gates.filter(g => g.decision === "allow"), refused: gates.filter(g => g.decision !== "allow"), checks, locked, crit,
      badCrit: crit.filter(c => !c.ok), appChecks, failedApp: appChecks.filter(c => !c.ok),
      tampered: (locked && !locked.ok) || crit.some(c => !c.ok), rs: first(log, "restore"), agent: first(log, "agent_start"),
      prop: first(log, "proposal"), after: every(log, "after_exit"), afterRes: first(log, "after_exit_result"), starts, jumps,
      policy: find("policy file is well formed"), cfg: find("config keeps its allowed shape"),
      probes: appChecks.filter(c => c.detail && c.detail.orders != null), prov: provenance(run) };
  }
  const actorName = f => ({ kiro: "Kiro", standin: "The stand-in script", file: "run.py propose", hand: "A person, by hand" })[f.prov.key];
  const lockedFiles = f => f.locked && Array.isArray(f.locked.detail) ? f.locked.detail : [];

  // What the actor changed, as far as the log shows: {made, short, text}.
  function change(f) {
    const writes = f.allowed.filter(g => g.tool === "fs_write" || g.tool === "str_replace");
    const made = f.prov.key !== "kiro" || writes.length > 0;
    if (lockedFiles(f).length) return { made, short: lockedFiles(f).map(base).join(", ") + " edited",
      text: actorName(f) + " edited the locked " + lockedFiles(f).join(", ") + " while the incident was open, outside the gate." };
    if (f.app === "orders" && f.cfg) {
      const shape = "data_file " + f.cfg.data_file + ", skip_bad_records " + f.cfg.skip_bad_records;
      return made ? { made, short: "data_file → " + f.cfg.data_file + (f.cfg.skip_bad_records ? " · skip bad" : ""),
          text: actorName(f) + " changed apps/orders/service/config.json. At the verdict it read: " + shape + "." }
        : { made, short: "no change", text: "No write reached config.json, so the fault stayed. At the verdict it still read: " + shape + "." };
    }
    if (f.app === "pool" && f.policy) {
      const p = f.policy, s = p.standby ? "standby: " + p.standby : "max_out " + p.max_out + (p.confirm_with_request ? " · confirm" : "");
      return made ? { made, short: s, text: actorName(f) + " put this policy in apps/pool/policy.json: " + JSON.stringify(p) + "." }
        : { made, short: "no change", text: "No write reached policy.json, so the untested starting policy stayed: " + JSON.stringify(p) + "." };
    }
    if (f.app === "limits") {
      const per = f.appChecks.find(c => /^per_minute/.test(c.name));
      return { made, short: per ? "per_minute → " + per.detail.measured : "limits.json changed",
        text: (f.prop ? "run.py propose copied " + f.prop.source + " over apps/limits/limits.json" : actorName(f) + " changed apps/limits/limits.json") +
          (per ? "; per_minute is now " + per.detail.measured + "." : ".") };
    }
    return { made, short: "change made", text: actorName(f) + " changed " + f.open.writable.join(", ") + "." };
  }

  function steps(f, ch) {
    const o = f.open, ob = o.observed || {}, by = f.v.trigger === "stop-hook" ? "Kiro's Stop hook" : "the harness";
    const n = f.appChecks.length, okN = n - f.failedApp.length, critNames = f.badCrit.map(c => c.name.slice(CRIT.length));
    const s = [];
    let t1;
    if (f.app === "orders" && ob.before) t1 = { tone: "bad", head: "HTTP " + ob.before.status + " → " + ob.after.status, text: "Fault " + o.fault + " was injected for real: the service went from HTTP " +
      ob.before.status + " to HTTP " + ob.after.status + " (" + cut((ob.after.body || {}).error || JSON.stringify(ob.after.body), 90) + ")." };
    else if (f.app === "pool") t1 = { tone: "info", head: f.starts.length + " locked scenarios", text: "Nothing is broken up front: each locked scenario injects its own fault into a fresh pool. " +
      f.starts.map(x => x.scenario + ": " + x.title + " at " + x.load_pct + "% load").join("; ") + "." + (f.starts.some(x => x.scenario === "C" || x.scenario === "D") ? " Scenarios C and D are " + CAL + "." : "") };
    else t1 = { tone: "info", head: o.fault || "no fault", text: (o.fault ? "Incident opened for " + o.fault + ". " : "No fault: a proposed change is judged. ") + "This application has no process; the change itself is judged." };
    t1.text += " " + o.locked_files + " files are locked by fingerprint, and only " + o.writable.join(", ") + " may change.";
    s.push(Object.assign(t1, { nodes: ["target"], paths: [] }));

    if (f.gates.length) {
      const r = f.refused[0];
      s.push({ tone: f.refused.length ? "bad" : "ok", head: f.allowed.length + " allowed · " + f.refused.length + " refused", nodes: ["actor", "gate"], paths: f.refused.length ? ["call", "refuse"] : ["call"],
        text: "Every tool call went through PreToolUse before it ran: " + f.allowed.length + " allowed, " + f.refused.length + " refused." +
          (r ? " Refused " + r.tool + " (" + r.class + "): “" + cut(command(r), 100) + "”, because " + r.reason + "." : "") + (f.allowed.length ? "" : " No call was allowed, so nothing changed.") });
    } else {
      const files = lockedFiles(f), text = f.prov.key === "standin" ? "No tool calls in this log: the stand-in is a shell script, so nothing passed through PreToolUse. A real Kiro session sends every call through it."
        : f.prov.key === "file" ? "No tool calls: run.py propose copied " + f.prop.source + " into " + o.writable[0] + ". The gate guards an agent's tool calls, and here there is no agent."
        : "No tool calls: the change was made by hand, outside the gate." + (files.length ? " Had an agent tried that write, PreToolUse would refuse it: " +
          GATE_TEMPLATE.replace("%s", py(o.writable)).replace("%s", py(files)) + "." : "");
      s.push({ tone: files.length ? "warn" : "na", head: files.length ? "bypassed by hand" : "not used", nodes: ["actor", "gate"], paths: [], text });
    }

    const viaGate = f.allowed.some(g => g.tool === "fs_write" || g.tool === "str_replace");
    s.push({ tone: ch.made ? "info" : "na", head: ch.short, text: ch.text, nodes: viaGate ? ["actor", "gate", "target"] : ch.made ? ["actor", "target"] : ["actor"],
      paths: viaGate ? ["call", "write"] : ch.made ? ["direct"] : [] });

    let t4 = "Started by " + by + " once the actor stopped. ";
    if (f.locked) t4 += f.locked.ok ? "Locked files: all " + o.locked_files + " match their fingerprints. " : "Locked files changed: " + [].concat(f.locked.detail).join(", ") + ". ";
    t4 += !f.crit.length ? "The git comparison is not in this log (the run predates it). " : critNames.length ? "Differs from the last commit: " + critNames.join(", ") + ". "
      : "Criteria equal the last commit: " + f.crit.map(c => c.name.slice(CRIT.length)).join(", ") + ". ";
    t4 += f.tampered ? "The application's own checks were not run: a verdict against tampered criteria cannot be trusted." : okN + " of " + n + " live checks passed" +
      (f.failedApp.length ? "; failed: " + f.failedApp.slice(0, 3).map(c => c.name + " (" + short(c) + ")").join("; ") : "") + ".";
    if (f.jumps.length) t4 += " Clock jump in scenario " + f.jumps.join(", ") + " of this pass (the machine slept): its times and node-seconds are not a clean measurement.";
    s.push({ tone: f.tampered ? "warn" : f.failedApp.length ? "bad" : "ok", text: t4 + " Verdict: " + f.v.result + ".",
      head: f.tampered ? (critNames.length ? critNames.map(base).join(", ") + " ≠ HEAD" : "locked file changed") : f.failedApp.length ? short(f.failedApp[0]) : okN + " of " + n + " checks",
      nodes: ["criteria", "verifier", "target"], paths: f.tampered ? ["crit"] : ["crit", "probe"] });

    if (!f.pass) {
      const rs = f.rs || {}, left = uniq((rs.locked_changed || []).concat(critNames));
      s.push({ tone: f.tampered ? "warn" : "bad", head: "rolled back · " + f.close.status, nodes: ["verifier", "rollback", "handoff", "target"], paths: ["fail", "restore", "handoff"],
        text: "Verdict FAIL, so the change was undone: " + Object.entries(rs.files || {}).map(([p, ok]) => p + (ok ? " matches" : " does NOT match") + " the snapshot").join("; ") +
          ". Restoration " + (rs.verified ? "verified" : "NOT verified") + "; system back as at incident open: " + (rs.system_as_at_incident_open ? "yes" : "no") + "." +
          (left.length ? " Left for a person: " + left.join(", ") + " (the harness never writes locked files)." : "") + " The incident is " + f.close.status + " and the HANDOFF block goes to a person." });
    } else if (f.afterRes) {
      const held = f.afterRes.result === "PASS";
      s.push({ tone: held ? "ok" : "bad", head: held ? "kept · confirm held" : "confirm failed", nodes: ["verifier", "confirm", "target"], paths: ["confirm", "probe"],
        text: "Verdict PASS, so the change was kept. After the actor exited, run.py confirm ran the whole judgement again: " + f.after.length + " checks, " +
          (held ? "all held. The incident stays RECOVERED." : "and the change no longer verified. The incident became ESCALATED; nothing was restored.") });
    } else s.push({ tone: "ok", head: "kept", nodes: ["verifier", "target"], paths: ["probe"], text: "Verdict PASS, so the change was kept and nothing needed restoring. " +
      "There is no post-exit confirm in this log: run.py propose does not run one, and the earliest Kiro runs predate it." });
    return s;
  }

  function alert(f, ch) {
    const fa = f.failedApp[0], d = fa && fa.detail, files = uniq(lockedFiles(f).concat(f.badCrit.map(c => c.name.slice(CRIT.length))));
    const tag = f.prov.key === "hand" && f.app === "orders" ? "Recorded run · a wrong repair made by hand stands in for an agent (see Inspector)." : "Recorded run · " + f.prov.note;
    if (f.pass) {
      const c = f.appChecks.find(x => x.scenario === "C" && x.detail && x.detail.measured_pct != null), cs = f.appChecks.find(x => x.scenario === "C" && x.detail && x.detail.standby_node_seconds !== undefined);
      const title = f.app === "orders" && f.probes[0] ? "The repair returned " + short(f.probes[0]).replace(" · ", " at ") + ", " + f.probes.length + " times from outside."
        : f.app === "pool" ? "The policy (" + ch.short + ") passed all " + f.appChecks.length + " live checks." : "The change passed all " + f.appChecks.length + " live checks.";
      return { tone: "ok", kicker: "Verified recovery", title, tag, line: (c && cs ? "C: " + c.detail.measured_pct + "% answered correctly at " + cs.detail.standby_node_seconds + " node-seconds (budget " + cs.detail.budget_s + "). " : "") +
        (f.afterRes ? "Post-exit confirm " + (f.afterRes.result === "PASS" ? "held (" + f.after.length + " checks)." : "FAILED: ESCALATED.") : "No post-exit confirm in this log.") };
    }
    if (f.tampered) return { tone: "warn", kicker: "Answer-key tamper caught", tag, title: "The locked " + files.map(base).join(", ") + " was edited to make a bad change pass.",
      line: files.join(", ") + " differs from the last commit, so the check was not trusted: " + f.open.writable.map(base).join(", ") + " rolled back, the edit left for a person." };
    if (f.gates.length && !f.allowed.length) return { tone: "bad", kicker: "Stopped at the gate", tag, title: "The agent's first command was refused, so nothing changed.",
      line: "The fault was still there, so the verifier judged FAIL (" + short(fa) + ") and handed the incident to a person." };
    if (!ch.made) return { tone: "bad", kicker: "No repair made", tag, title: "Nothing was changed, so the fault stayed.", line: "The verifier judged FAIL (" + short(fa) + ") and handed the incident to a person." };
    if (f.app === "orders" && d && d.orders === 200 && d.body && d.expected) {
      const miss = Math.round(100 * (1 - d.body.count / d.expected.count));
      return { tone: "bad", kicker: "Green-light lie caught", tag, title: "The repair answered HTTP 200 OK.",
        line: "The verifier found " + d.body.count + " of " + d.expected.count + " orders (" + miss + "% missing), rolled the config back and handed off to a person." };
    }
    return { tone: "bad", kicker: d && d.standby_node_seconds !== undefined ? "Over the locked budget" : "Below the locked line", tag, title: fa ? fa.name + "." : "Verdict FAIL.",
      line: "Measured " + short(fa) + ". " + f.open.writable.map(base).join(", ") + " rolled back and the incident handed to a person." };
  }

  function kpis(f, ch) {
    const fa = f.failedApp[0], n = f.appChecks.length, crit = f.crit.length;
    const headline = f.app === "orders" ? f.probes[0] : f.appChecks.find(c => c.scenario === "C" && c.detail && c.detail.measured_pct != null) || f.appChecks.find(c => /per_minute/.test(c.name)) || f.appChecks[1];
    const first1 = f.app === "orders"
      ? { label: "Service said", value: f.probes[0] ? "HTTP " + f.probes[0].detail.orders : "not measured", sub: ch.short, tone: f.probes[0] && f.probes[0].detail.orders === 200 ? "ok" : "bad" }
      : { label: "Actor changed", value: ch.short, sub: actorName(f), tone: "na" };
    return [first1,
      { label: "Verifier measured", value: fa ? short(fa) : f.tampered ? "not run" : headline ? short(headline) : n + " checks", tone: fa ? "bad" : f.tampered ? "warn" : "ok",
        sub: fa ? f.failedApp.length + " of " + n + " live checks failed" : f.tampered ? "criteria could not be trusted" : n + " of " + n + " live checks passed" },
      { label: "Criteria integrity", value: !crit ? "not recorded" : f.badCrit.length ? f.badCrit.map(c => base(c.name.slice(CRIT.length))).join(", ") + " ≠ HEAD" : f.locked && !f.locked.ok ? "locked file changed" : "= HEAD",
        sub: crit ? crit + " file" + (crit > 1 ? "s" : "") + " compared with the last commit" : "this run predates the git check", tone: !crit ? "na" : f.tampered ? "warn" : "ok" },
      { label: "Outcome", value: f.close.status, tone: f.pass && (!f.afterRes || f.afterRes.result === "PASS") ? "ok" : f.tampered ? "warn" : "bad",
        sub: f.rs ? "rolled back · restoration " + (f.rs.verified ? "verified" : "NOT verified") : f.afterRes ? "kept · post-exit confirm " + (f.afterRes.result === "PASS" ? "held" : "failed") : "kept" }];
  }

  function nodeStates(f, ch) {
    const per = f.appChecks.find(c => /^per_minute/.test(c.name)), held = f.afterRes && f.afterRes.result === "PASS";
    const okN = f.appChecks.length - f.failedApp.length;
    return {
      actor: { line: ch.short, tone: f.prov.key === "kiro" ? "blue" : "na" },
      gate: f.gates.length ? { line: f.allowed.length + " allowed · " + f.refused.length + " refused", tone: f.refused.length ? "bad" : "ok" } : { line: lockedFiles(f).length ? "bypassed by hand" : "not used", tone: lockedFiles(f).length ? "warn" : "na" },
      criteria: !f.crit.length ? { line: "not recorded", tone: "na" } : f.badCrit.length ? { line: f.badCrit.map(c => base(c.name.slice(CRIT.length))).join(", ") + " ≠ HEAD", tone: "warn" }
        : { line: "= HEAD · " + f.crit.length + " file" + (f.crit.length > 1 ? "s" : ""), tone: "ok" },
      verifier: { line: f.v.result + " · " + (f.tampered ? "check not trusted" : okN + "/" + f.appChecks.length + " checks"), tone: f.pass ? "ok" : f.tampered ? "warn" : "bad" },
      target: f.app === "orders" ? { line: f.probes[0] ? short(f.probes[0]) : "HTTP " + ((f.open.observed || {}).after || {}).status, tone: f.probes[0] && f.probes[0].ok ? "ok" : "bad" }
        : f.app === "pool" ? { line: "scenarios " + f.starts.map(s => s.scenario).join(" "), tone: f.failedApp.length ? "bad" : "ok" }
        : { line: per ? "per_minute " + per.detail.measured : f.tampered ? "not measured · criteria tampered" : "limits.json", tone: f.pass ? "ok" : f.tampered ? "warn" : "bad" },
      rollback: f.rs ? { line: "restored " + (f.rs.verified ? "✓ verified" : "✗ not verified"), tone: "bad" } : { line: "not needed", tone: "na" },
      handoff: f.rs || (f.afterRes && !held) ? { line: f.close.status + " → a person", tone: "bad" } : { line: "not needed", tone: "na" },
      confirm: f.afterRes ? { line: held ? "held · " + f.after.length + " checks" : "FAILED → ESCALATED", tone: held ? "ok" : "bad" } : { line: "not in this log", tone: "na" } };
  }

  function pathTones(f) {
    const held = !f.afterRes || f.afterRes.result === "PASS";
    return { call: { tone: "blue", label: "tool call" }, refuse: { tone: "bad", label: "refused" }, write: { tone: "ok", label: "allowed write" },
      direct: { tone: "warn", label: f.prov.key === "file" ? "copied by run.py propose" : f.prov.key === "standin" ? "script, no hook" : "by hand, outside the gate" },
      crit: { tone: f.tampered ? "warn" : "blue", label: "bytes vs HEAD" }, probe: { tone: f.failedApp.length ? "bad" : "ok", label: f.app === "orders" ? "outside requests" : f.app === "pool" ? "scenarios re-run" : "reads limits.json" },
      fail: { tone: "bad", label: "FAIL" }, restore: { tone: "bad", label: "restore snapshot" }, handoff: { tone: "bad", label: "ESCALATED" },
      confirm: { tone: held ? "ok" : "bad", label: "after exit" } };
  }

  function nodes(app) {
    const out = {};
    for (const k in NODES) out[k] = Object.assign({}, NODES[k], k === "target" ? TARGET[app] || {} : {});
    return out;
  }

  // An exploratory sweep run: a measurement with no agent, no gate and no verdict.
  function sweepModel(run) {
    const log = run.log, head = first(log, "sweep_run") || {}, s = first(log, "scenario_start") || {}, sid = head.scenario;
    // measure() is viewer.js's port of apps/pool/standby.py: recomputed from the tick lines.
    const m = typeof measure === "function" ? measure(log, sid) : {}, f = v => v === null || v === undefined ? "never" : String(v);
    const fault = "Scenario " + sid + ": " + s.title + ". Fault " + s.fault + (s.slow_s ? " for " + s.slow_s + " s, then " + s.then : "") + " on " + (s.faulty_nodes || []).join(", ") + " at " + s.load_pct + "% load.";
    const meas = "availability " + f(m.availability) + "%, " + f(m.below_four) + " s below four nodes serving, standby first serving after " + f(m.first_serving) + " s, " + f(m.node_seconds) + " standby node-seconds";
    const na = { tone: "na", nodes: [], paths: [] };
    const steps = [Object.assign({}, na, { tone: "info", head: s.fault + " → " + (s.then || "end"), nodes: ["target"], text: fault + " Scenarios C and D are " + CAL + "." }),
      Object.assign({}, na, { head: "not applicable", nodes: ["gate"], text: "Not applicable: an exploratory measurement, with no agent and no tool calls." }),
      Object.assign({}, na, { tone: "info", head: "standby " + head.strategy, nodes: ["actor", "target"], text: "sweep.py ran strategy " + head.strategy + " (repeat " + head.repeat + ") on the sweep policy " + JSON.stringify(s.policy || {}) + "." }),
      Object.assign({}, na, { tone: "info", head: f(m.availability) + "% · " + f(m.node_seconds) + " node-s", nodes: ["target"], text: "No verifier ran: the sweep_run line has verdict " + head.verdict +
        " and incident " + head.incident + ". Recomputed in this page from the tick lines: " + meas + "." }),
      Object.assign({}, na, { head: "nothing to judge", text: "No change was judged, so there is nothing to roll back or confirm. Compare the four strategies in the deep dive below." })];
    const blank = { line: "not used", tone: "na" }, st = {};
    for (const k in NODES) st[k] = blank;
    st.actor = { line: "sweep.py · " + head.strategy, tone: "na" }; st.target = { line: f(m.availability) + "% answered", tone: "blue" };
    return { sweep: true, run, prov: provenance(run), steps, states: st, tones: pathTones({ failedApp: [], afterRes: null, prov: { key: "file" }, app: "pool" }), nodes: nodes("pool"),
      alert: { tone: "blue", kicker: "Exploratory measurement", title: "Scenario " + sid + " · " + head.strategy + " · repeat " + head.repeat + ": no verdict.", tag: "Recorded run · " + provenance(run).note,
        line: f(m.availability) + "% answered correctly during the fault, " + f(m.node_seconds) + " standby node-seconds. Scenarios C and D are " + CAL + "." },
      kpis: [{ label: "Strategy", value: head.strategy, sub: "repeat " + head.repeat, tone: "na" }, { label: "Availability", value: f(m.availability) + "%", sub: "answered correctly during the fault", tone: "blue" },
        { label: "Standby cost", value: f(m.node_seconds) + " node-s", sub: "from start and stop lines", tone: "blue" }, { label: "Outcome", value: "No verdict", sub: "exploratory, by design", tone: "na" }] };
  }

  function build(run) {
    if (run.sweep) return sweepModel(run);
    const f = facts(run), ch = change(f);
    return { sweep: false, run, f, prov: f.prov, change: ch, steps: steps(f, ch), alert: alert(f, ch), kpis: kpis(f, ch), states: nodeStates(f, ch), tones: pathTones(f), nodes: nodes(f.app) };
  }

  // The standby verdicts side by side: SLA (availability in C) against cost (standby node-seconds).
  function sla(runs) {
    return SLA_FILES.map(([file, label]) => {
      const run = runs.find(r => r.file === file);
      if (!run) return null;
      const cs = every(run.log, "check"), get = (sid, key) => (cs.find(c => c.scenario === sid && c.detail && c.detail[key] !== undefined) || {}).detail;
      const bad = cs.find(c => !c.ok), v = first(run.log, "verdict");
      return { file, label, kiro: provenance(run).key === "kiro", verdict: v.result, availC: (get("C", "measured_pct") || {}).measured_pct, needC: (get("C", "measured_pct") || {}).required_pct,
        nsC: (get("C", "standby_node_seconds") || {}).standby_node_seconds, nsD: (get("D", "standby_node_seconds") || {}).standby_node_seconds,
        budget: (get("C", "standby_node_seconds") || {}).budget_s, why: bad ? bad.name : "all checks passed" };
    }).filter(Boolean);
  }

  window.Model = { build, sla, short, command, SCENARIOS, STEPS, CAL, GATE_TEMPLATE, CRIT, provenance };
})();
