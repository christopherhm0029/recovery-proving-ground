// Recovery Proving Ground control room: loads every recorded run (data/bundle.js when the page is opened as a file,
// otherwise fetched from data/) and wires the header scenario pills, the run browser, the topology canvas, the stepper,
// the inspector and the evidence deep dive (pool map playback, service panel, sweep comparison, timeline) together.
(function () {
  const $ = id => document.getElementById(id);
  const mk = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  let runs = [], all = [], model = null, step = 0, replay = null, comparedOnce = false;

  async function load() {
    const list = JSON.parse(await getText("data/runs.json"));
    for (const r of list) r.log = parseLog(await getText("data/" + r.file));
    const text = await getText("data/sweep.json", true), index = text ? JSON.parse(text) : [], sweep = [];
    for (const e of index) {
      const log = parseLog(await getText("data/sweep/" + e.file)), s = one(log, "scenario_start");
      sweep.push({ file: "sweep/" + e.file, sweep: e, log, lines: log.length, sha256: e.sha256,
        caption: "Sweep · scenario " + e.scenario + (s ? " (" + s.title + ")" : "") + " · " + e.strategy + " · repeat " + e.repeat });
    }
    sweep.sort((a, b) => a.sweep.scenario.localeCompare(b.sweep.scenario) ||
      STRATEGIES.indexOf(a.sweep.strategy) - STRATEGIES.indexOf(b.sweep.strategy) || a.sweep.repeat - b.sweep.repeat);
    runs = list; all = list.concat(sweep);
    return sweep;
  }

  function header() {
    const nav = $("scenarios");
    nav.replaceChildren();
    for (const s of window.Model.SCENARIOS) {
      const b = mk("button", "spill");
      b.type = "button"; b.dataset.file = s.file;
      b.append(mk("span", "snum", String(s.n)), mk("span", "slab", s.label), mk("span", "sapp", s.app));
      b.onclick = () => pick(s.file);
      nav.append(b);
    }
    const t = mk("button", "spill browse");
    t.type = "button"; t.id = "browse";
    t.setAttribute("aria-expanded", "false"); t.setAttribute("aria-controls", "drawer");
    t.append(mk("span", "slab", "All runs & sweep"), mk("span", "count", runs.length + " + " + (all.length - runs.length)));
    t.onclick = () => drawer(true);
    nav.append(t);
    $("kiro-btn").onclick = () => $("kiro-dialog").showModal();
  }

  function browser() {
    const box = $("drawer-list"), groups = [];
    box.replaceChildren();
    for (const r of runs) { if (!groups.includes(r.group)) groups.push(r.group); }
    for (const g of groups) {
      box.append(mk("p", "dgroup", g));
      for (const r of runs.filter(x => x.group === g)) {
        const b = mk("button", "ditem"), p = window.Model.provenance(r), v = one(r.log, "verdict").result;
        b.type = "button"; b.dataset.file = r.file;
        const tags = mk("span", "dtags");
        tags.append(mk("span", "pill prov prov-" + p.key, p.label), mk("span", "pill " + (v === "PASS" ? "p-ok" : "p-bad"), v + (one(r.log, "restore") ? " · rolled back" : " · kept")));
        b.append(tags, mk("span", "dapp", one(r.log, "incident_open").title), mk("span", "dcap", r.caption));
        b.onclick = () => pick(r.file);
        box.append(b);
      }
    }
    const sweep = all.filter(r => r.sweep);
    if (!sweep.length) return;
    box.append(mk("p", "dgroup", "Exploratory standby sweep · no verdict"));
    box.append(mk("p", "dnote", "Scenarios C and D are " + window.Model.CAL + "."));
    for (const sid of [...new Set(sweep.map(r => r.sweep.scenario))]) {
      const mine = sweep.filter(r => r.sweep.scenario === sid), s = one(mine[0].log, "scenario_start") || {}, grp = mk("div", "dsweep");
      grp.append(mk("span", "dapp", "Scenario " + sid + (s.title ? " · " + s.title : "")));
      for (const st of STRATEGIES) {
        const row = mk("div", "drow");
        row.append(mk("span", "dstrat", st));
        for (const r of mine.filter(x => x.sweep.strategy === st)) {
          const b = mk("button", "drep", "r" + r.sweep.repeat);
          b.type = "button"; b.dataset.file = r.file; b.title = r.caption;
          b.onclick = () => pick(r.file);
          row.append(b);
        }
        grp.append(row);
      }
      box.append(grp);
    }
  }

  function drawer(open) {
    $("drawer").classList.toggle("open", open);
    $("scrim").hidden = !open;
    $("drawer").inert = !open;                // closed: out of the tab order and hidden from assistive tech
    const b = $("browse");
    if (b) b.setAttribute("aria-expanded", String(open));
    if (open) { const on = $("drawer").querySelector(".on"); (on || $("drawer-close")).focus(); }
  }

  function pick(file) { drawer(false); if (location.hash === "#" + file) select(file); else location.hash = file; }

  function alertCard(a) {
    const box = $("alert");
    box.className = "alert t-" + a.tone;
    box.replaceChildren();
    const k = mk("span", "akicker");
    k.append(mk("span", "adot"), document.createTextNode(a.kicker));
    box.append(k, mk("p", "atitle", a.title), mk("p", "aline", a.line), mk("p", "atag", a.tag));
  }

  function stopReplay() { clearInterval(replay); replay = null; $("canvas-card").classList.remove("playing"); }

  function go(i, keepReplay) {
    if (!keepReplay) stopReplay();
    step = Math.max(0, Math.min(model.steps.length - 1, i));
    const s = model.steps[step];
    window.Canvas.focus(s.nodes, s.paths, null);
    window.Canvas.stepper($("stepper"), model, step, j => go(j));
    window.Inspector.context({ step });
  }

  function startReplay() {
    stopReplay();
    go(0, true);
    $("canvas-card").classList.add("playing");
    replay = setInterval(() => { if (step >= model.steps.length - 1) stopReplay(); else go(step + 1, true); }, 1900);
  }

  function select(file) {
    const run = all.find(r => r.file === file) || runs.find(r => r.file === window.Model.SCENARIOS[0].file) || runs[0];
    stopReplay();
    clearInterval(timer);                     // viewer.js: the pool map's playback
    model = window.Model.build(run);
    for (const b of document.querySelectorAll("[data-file]")) b.classList.toggle("on", b.dataset.file === run.file);
    alertCard(model.alert);
    window.Canvas.render($("canvas"), model, { onNode: k => { stopReplay(); window.Canvas.focusNode(k); window.Inspector.focusNode(k); } });
    window.Inspector.render($("inspector"), model, runs, { onStep: j => go(j), onReplay: startReplay, onPick: pick });
    deep(run);
    go(model.steps.length - 1);               // open on the outcome; Replay walks it from the fault
  }

  function deep(run) {
    const log = run.log, stage = $("stage"), open = one(log, "incident_open") || {}, svc = open.observed;
    stage.replaceChildren();
    const kind = one(log, "scenario_start") ? "pool" : svc && svc.before ? "service" : open.app === "limits" ? "limits" : "";
    stage.hidden = !kind;
    if (kind === "pool") poolStage(stage, log); else if (kind === "service") serviceStage(stage, log); else if (kind === "limits") limitsStage(stage, log);
    $("compare").hidden = !(kind === "pool");
    timeline(log);
    $("deep-sub").textContent = kind === "pool" ? "every quarter second of the recorded run, played back from its tick lines"
      : kind === "service" ? "what the service answered before, during and after" : "this application has no process: the policy file is judged against the locked rule";
    $("foot").textContent = "Evidence file evidence/" + (run.sweep ? run.sweep.file : run.file) + " · " + run.lines + " lines · sha256 " + run.sha256;
  }

  function keys(e) {
    if (!model || e.target.closest("input, textarea, dialog, .play") || e.altKey || e.metaKey || e.ctrlKey) return;   // .play: the deep dive's tick stepping
    if (e.key === "Escape" && $("drawer").classList.contains("open")) drawer(false);
    else if (e.key === "ArrowRight" && !e.target.closest(".drawer")) go(step + 1);
    else if (e.key === "ArrowLeft" && !e.target.closest(".drawer")) go(step - 1);
  }

  async function main() {
    const sweep = await load();
    header();
    browser();
    if (!comparedOnce) { compare(sweep.length ? sweep : null); comparedOnce = true; }
    $("drawer-close").onclick = () => drawer(false);
    $("scrim").onclick = () => drawer(false);
    document.addEventListener("keydown", keys);
    window.addEventListener("hashchange", () => select(location.hash.slice(1)));
    select(location.hash.slice(1));
  }

  main().catch(e => {
    console.error(e);
    $("canvas").textContent = "Could not load the recorded runs: " + e;
  });
})();
