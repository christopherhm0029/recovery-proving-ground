// Recovery Proving Ground deep dive: a pool run drawn as a layered cloud-architecture diagram (generated traffic, load
// balancer, active pool, warm standby: nested boundary containers with orthogonal connectors), an observability chart
// of requests per second with fault callouts, and the playback scrubber; plus the orders and limits panels, each with a
// strip naming the AWS production primitive it stands in for. Every state and number is read from the log's tick lines.
// The AWS names map roles only: every run executed on 127.0.0.1 on one machine, and nothing here ran on AWS.
(function () {
  const NS = "http://www.w3.org/2000/svg";
  const mk = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const sv = (tag, attrs, text) => { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); if (text != null) e.textContent = text; return e; };
  const GLYPH = {   // simple hand-drawn 24-unit glyphs, not AWS's icon set; inline so nothing is fetched
    users: '<circle cx="9" cy="8" r="3.2"/><path d="M3 19c.7-3.4 3.1-5.2 6-5.2s5.3 1.8 6 5.2"/><path d="M16 5.2a3 3 0 010 5.6M18 14.3c1.6.8 2.6 2.4 3 4.7"/>',
    vpc: '<path d="M7 18h10.5a3.8 3.8 0 00.6-7.6A5.8 5.8 0 006.9 9.2 4.4 4.4 0 007 18z"/>',
    alb: '<circle cx="12" cy="12" r="8.5"/><path d="M7.5 12h9M12.5 8l4 4-4 4M7.5 8v8"/>',
    compute: '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 3v3M15 3v3M9 18v3M15 18v3M3 9h3M3 15h3M18 9h3M18 15h3"/><rect x="9.5" y="9.5" width="5" height="5" rx="1"/>',
    standby: '<rect x="4" y="5" width="11" height="11" rx="2"/><path d="M7 2.5v2.5M12 2.5v2.5M2 8.5h2M2 12.5h2"/><circle cx="17" cy="17" r="4.2"/><path d="M17 15v2.2l1.4 1"/>',
    db: '<ellipse cx="12" cy="6" rx="7" ry="2.8"/><path d="M5 6v12c0 1.5 3.1 2.8 7 2.8s7-1.3 7-2.8V6M5 12c0 1.5 3.1 2.8 7 2.8s7-1.3 7-2.8"/>',
    fn: '<rect x="3.5" y="3.5" width="17" height="17" rx="3"/><path d="M9 7.5h2.2l4.3 9M12.8 11.3L9 16.5"/>',
    gateway: '<path d="M4 9h16M4 15h16"/><path d="M8 5l-4 4 4 4M16 11l4 4-4 4"/>',
    shield: '<path d="M12 3l7 3v5c0 4.6-3 8-7 10-4-2-7-5.4-7-10V6z"/><path d="M9 12l2 2 4-4"/>',
    doc: '<path d="M7 3h7l4 4v14H7z"/><path d="M14 3v4h4M9.5 12h6M9.5 15.5h6"/>' };
  const glyph = (k, cls) => { const s = sv("svg", { viewBox: "0 0 24 24", class: "glyph " + (cls || ""), "aria-hidden": "true" }); s.innerHTML = GLYPH[k]; return s; };
  const MAP = {
    orders: [["compute", "service/app.py", "ECS task or Lambda checkout service"], ["db", "data/store.json", "DynamoDB table or S3 object"],
      ["doc", "service/config.json", "task definition / environment config"], ["shield", "expected.json", "locked acceptance check"]],
    limits: [["gateway", "limits.json", "API Gateway usage plan or WAF rate-based rule"], ["shield", "rule.json", "locked guardrail: the most the policy may allow"]] };
  let observer = null;

  function strip(app) {
    const box = mk("div", "awsmap");
    box.append(mk("span", "micro", "AWS production mapping · the role each local file plays, not run on AWS"));
    const row = mk("div", "maprow");
    for (const [g, local, aws] of MAP[app]) {
      const c = mk("div", "mapchip");
      const txt = mk("span", "maptxt");
      txt.append(mk("code", null, local), mk("span", "mapaws", aws));
      c.append(glyph(g), txt);
      row.append(c);
    }
    box.append(row);
    return box;
  }
  function group(cls, g, label) {
    const d = mk("div", "grp " + cls), tab = mk("span", "gtab");
    if (g) tab.append(glyph(g));
    tab.append(document.createTextNode(label));
    d.append(tab);
    return d;
  }
  function tile(stats, label) { const d = mk("div", "tile"), b = mk("b"); d.append(mk("span", "micro", label), b); stats.append(d); return b; }

  // ---------------------------------------------------------------- pool: diagram + chart + scrubber
  function poolStage(stage, log) {
    log = verdictPass(log);   // report.js: a log may hold several passes; draw the one that ended in the verdict
    const starts = all(log, "scenario_start"), tabs = mk("div", "tabs"), body = mk("div");
    stage.append(mk("h2", null, "Infrastructure map"), tabs, body);
    if (starts.some(s => s.scenario === "C" || s.scenario === "D")) tabs.before(mk("p", "meta", "Scenarios C and D are " + CAL + "."));
    starts.forEach((s, i) => {
      const b = mk("button", null, "Scenario " + s.scenario + " · " + s.title);
      b.type = "button";
      b.onclick = () => { [...tabs.children].forEach(x => x.classList.toggle("on", x === b)); scenario(body, log, s); };
      tabs.append(b);
      if (i === 0) b.click();
    });
  }

  function scenario(body, log, s) {
    clearInterval(timer);
    if (observer) { observer.disconnect(); observer = null; }
    const sid = s.scenario, ticks = log.filter(r => r.kind === "tick" && r.scenario === sid);
    const planned = (s.baseline_s || 0) + (s.fault_s || 0), lastT = ticks.length ? ticks[ticks.length - 1].t : 0;
    const fault = log.find(r => r.kind === "fault" && r.scenario === sid), end = log.find(r => r.kind === "scenario_end" && r.scenario === sid);
    const faults = log.filter(r => r.kind === "fault" && r.scenario === sid), sb = s.policy && s.policy.standby, sbs = sb ? standbyTrack(log, sid) : null;
    body.replaceChildren();
    const ban = mk("div", "awsban");
    ban.append(mk("span", "banlabel", "Local loopback topology · mapped to AWS production primitives"),
      mk("span", "bannote", "Every process ran on 127.0.0.1 (ports 8811–8815) on one machine. The AWS names show the production role each piece models; nothing here ran on AWS, and the zone split is a placement this does not test."));
    const meta = mk("p", "meta", "Policy under test: ");
    meta.append(mk("code", null, JSON.stringify(s.policy)), document.createTextNode(" · load " + s.load_pct + "% of the pool (" + s.requests_per_second +
      " requests/s, generated) · fault: " + s.fault + " on " + s.faulty_nodes.join(", ")));
    body.append(ban, meta);
    if (planned && lastT > planned + 5) body.append(mk("p", "standin", "Clock jump: this scenario's last tick is at t = " + lastT.toFixed(1) + " s, but it was planned for " + planned +
      " s (the machine slept during it). Times and standby node-seconds in this scenario are not a clean measurement; the answered-correctly figures are still the recorded ones."));
    const stats = mk("div", "stats"), sA = tile(stats, "Answered correctly since the fault"), sN = tile(stats, sb ? "Core nodes in service · standby" : "Nodes in service");
    tile(stats, "Recorded for the fault window").textContent = end.ok_pct_during_fault + "%";
    const sS = sb ? tile(stats, "Standby node-seconds so far") : null;
    if (sb) tile(stats, "Standby node-seconds, whole run").textContent = nodeSeconds(log, sid).toFixed(2) + " s";
    body.append(stats);

    // diagram: traffic -> VPC [ ingress: ALB ] [ AZ-1 role: Auto Scaling group n1..n4 ] [ AZ-2 role: warm standby n5 ]
    const aws = mk("div", "aws"), wires = sv("svg", { class: "awswires", "aria-hidden": "true" });
    const traffic = mk("div", "traffic");
    traffic.append(glyph("users"), mk("span", null, "Generated traffic · " + s.requests_per_second + " req/s"));
    const vpc = mk("div", "vpc"), vtab = mk("span", "vtab");
    vtab.append(glyph("vpc"), document.createTextNode("VPC · local loopback emulation · 127.0.0.1"));
    const ingress = group("g-ingress", null, "Ingress tier · public subnet"), alb = mk("div", "alb"), albStat = mk("span", "svcstat");
    const at = mk("span", "svctxt");
    at.append(mk("b", null, "Application Load Balancer"), mk("span", "svcsub", "round-robin balancer · health-checked rotation"), albStat);
    alb.append(glyph("alb", "big"), at);
    ingress.append(alb);
    const zones = mk("div", "zones"), az1 = group("g-az", null, "Primary zone · active pool (models AZ-1)");
    const asg = group("g-asg", null, "Auto Scaling group · EC2 / ECS workers " + s.nodes[0] + "–" + s.nodes[s.nodes.length - 1]), workers = mk("div", "workers");
    const parts = {};
    for (const n of s.nodes) {
      const c = mk("div", "wcard"), pill = mk("span", "wpill"), dot = mk("span", "hdot"), hc = mk("span", "htxt"), qf = mk("span", "qfill"), qn = mk("span", "qnum"), rot = mk("span", "wrot");
      const head = mk("div", "whead"), name = mk("span", "wname");
      name.append(mk("b", null, n), mk("span", "wsub", "EC2 / ECS task"));
      head.append(glyph("compute"), name);
      const hrow = mk("div", "wrow"); hrow.append(dot, hc);
      const q = mk("div", "wq"), track = mk("span", "qtrack"); track.append(qf); q.append(mk("span", "qlab", "line"), track, qn);
      c.append(head, pill, hrow, q, rot);
      workers.append(c);
      parts[n] = { c, pill, dot, hc, qf, qn, rot };
    }
    asg.append(workers); az1.append(asg);
    const az2 = group("g-az", null, "Standby zone (models AZ-2)"), warm = group("g-warm", null, "Warm standby · " + (sb && sb !== "none" ? sb : "none"));
    const n5 = { c: mk("div", "wcard standby"), pill: mk("span", "wpill"), sub: mk("span", "htxt"), cost: mk("span", "wcost"), rot: mk("span", "wrot") };
    const h5 = mk("div", "whead"), nm5 = mk("span", "wname");
    nm5.append(mk("b", null, "n5"), mk("span", "wsub", "warm standby instance"));
    h5.append(glyph("standby"), nm5);
    const r5 = mk("div", "wrow"); r5.append(n5.sub);
    n5.c.append(h5, n5.pill, r5, mk("span", "wwarm", sbs ? "warm-up " + sbs.warmup.toFixed(1) + " s (stand-in)" : "standby: none in this policy"), n5.cost, n5.rot);
    warm.append(n5.c); az2.append(warm);
    zones.append(az1, az2);
    vpc.append(vtab, ingress, zones);
    aws.append(wires, traffic, vpc);
    body.append(aws);
    if (sb) body.append(mk("p", "fnote", "n5 is the standby node (" + sb + "): its " + (sbs ? sbs.warmup.toFixed(1) : "3.0") + " s warm-up is a stand-in for real start-up cost. While warming, its health check and work requests fail."));

    // chart, then scrubber
    const tele = telemetry(ticks, faults, i => { clearInterval(timer); btn.textContent = "▶"; btn.setAttribute("aria-label", "Play"); frame(i); });
    body.append(tele.root);
    const play = mk("div", "play"), btn = mk("button", "pbtn", "▶"), range = mk("input"), clock = mk("span", "pclock");
    btn.type = "button"; btn.setAttribute("aria-label", "Play");
    range.type = "range"; range.min = 0; range.max = ticks.length - 1 + (sb ? 1 : 0); range.value = 0; range.setAttribute("aria-label", "Position in the recorded run");
    play.append(btn, range, clock);
    body.append(play);

    let live = [];
    function connectors() {   // orthogonal wires measured from the laid-out cards; hidden when the cards wrap
      wires.replaceChildren(); live = [];
      if (getComputedStyle(wires).display === "none") { frame(+range.value); return; }   // narrow screen: no wires, but the frame still draws
      const b = aws.getBoundingClientRect(), r = e => { const x = e.getBoundingClientRect(); return { l: x.left - b.left, r: x.right - b.left, t: x.top - b.top, b: x.bottom - b.top }; };
      wires.setAttribute("viewBox", "0 0 " + b.width + " " + b.height); wires.setAttribute("width", b.width); wires.setAttribute("height", b.height);
      const A = r(alb), T = r(traffic), ax = (A.l + A.r) / 2, cards = s.nodes.map(n => parts[n].c).concat(n5.c), tops = cards.map(c => r(c).t);
      const busY = Math.min(...tops) - 12;
      wires.append(sv("path", { d: "M" + ((T.l + T.r) / 2) + "," + T.b + " V" + A.t, class: "cw in" }));
      live = cards.map(c => {
        const R = r(c), cx = (R.l + R.r) / 2, p = sv("path", { d: "M" + ax + "," + A.b + " V" + busY + " H" + cx + " V" + R.t, class: "cw" });
        wires.append(p);
        return p;
      });
      frame(+range.value);
    }

    function frame(i) {
      const fin = sb && i === ticks.length, t = ticks[fin ? i - 1 : i];   // fin: after the last tick, up to scenario_end
      if (!t) return;
      let ok = 0, done = 0;
      for (let j = 0; j <= Math.min(i, ticks.length - 1); j++) if (fault && ticks[j].t >= fault.t) { ok += ticks[j].ok; done += ticks[j].done; }
      sA.textContent = pct(ok, done); sN.textContent = t.in_service.length + " of " + s.nodes.length;
      const cur = faults.filter(f => f.t <= t.t).pop();   // the latest fault already injected at this tick
      let serving = t.in_service.length;
      s.nodes.forEach((n, k) => {
        const p = parts[n], inn = t.in_service.includes(n), w = t.waiting[n] || 0, hit = cur && cur.nodes.includes(n), up = t.health[n];
        const st = hit && cur.fault === "dead" ? ["DEAD", "bad"] : hit && cur.fault === "slow" ? ["SLOW", "warn"] : hit && cur.fault === "none" ? ["RECOVERED", "ok"]
          : hit ? ["CHECK WRONG", "warn"] : up ? ["HEALTHY", "ok"] : ["UNHEALTHY", "bad"];
        p.pill.textContent = st[0]; p.pill.className = "wpill s-" + st[1];
        p.pill.title = st[0] === "CHECK WRONG" ? "The node answers work correctly; its health check reports it unhealthy" : "";
        p.dot.className = "hdot " + (up ? "ok" : "bad"); p.hc.textContent = "health check " + (up ? "passes" : "fails");
        p.qf.style.width = Math.min(w, 40) / 40 * 100 + "%"; p.qf.className = "qfill" + (w >= 30 ? " hot" : ""); p.qn.textContent = w + " / 40";
        p.rot.textContent = inn ? "in rotation" : "deregistered"; p.rot.className = "wrot " + (inn ? "on" : "off");
        p.c.className = "wcard" + (inn ? "" : " out") + (st[1] === "bad" ? " s-bad" : st[1] === "warn" ? " s-warn" : "");
        if (live[k]) live[k].setAttribute("class", "cw" + (inn ? " in" : ""));
      });
      const k5 = sbs ? (fin ? sbs.final : sbs.at[i]) : null, lab = k5 ? k5.label : "not configured", on5 = lab === "serving";
      n5.pill.textContent = lab.toUpperCase(); n5.pill.className = "wpill s-" + (on5 ? "ok" : lab === "warming" ? "blue" : "na");
      n5.sub.textContent = on5 ? "in rotation after its checks" : lab === "warming" ? "warming: checks fail by design" : lab === "stopped" ? "stopped" : sb && sb !== "none" ? "waiting for its trigger" : "never started";
      n5.cost.textContent = k5 ? "node-seconds " + k5.counter.toFixed(1) + " s" : "";
      n5.rot.textContent = on5 ? "in rotation" : "not in rotation"; n5.rot.className = "wrot " + (on5 ? "on" : "off");
      n5.c.className = "wcard standby" + (on5 ? "" : " out");
      if (live[s.nodes.length]) live[s.nodes.length].setAttribute("class", "cw" + (on5 ? " in sb" : ""));
      if (on5) serving += 1;
      if (sS) { sS.textContent = k5.counter.toFixed(1) + " s"; sN.textContent = t.in_service.length + " of " + s.nodes.length + " · standby " + lab; }
      albStat.textContent = Math.round(t.done / tickDt(ticks, fin ? i - 1 : i)) + " req/s this tick · " + serving + " target" + (serving === 1 ? "" : "s") + " in rotation";
      tele.setIndex(fin ? i - 1 : i);
      clock.textContent = !fin ? "t = " + t.t.toFixed(2) + " s of " + ticks[ticks.length - 1].t.toFixed(2) + " s"
        : sbs.final.stopT !== null ? "t = " + sbs.final.stopT.toFixed(2) + " s · standby_stop, end of run" : "end of run (scenario_end)";
      range.value = i;
    }
    range.oninput = () => { clearInterval(timer); btn.textContent = "▶"; btn.setAttribute("aria-label", "Play"); frame(+range.value); };
    btn.onclick = () => {
      if (btn.textContent === "❚❚") { clearInterval(timer); btn.textContent = "▶"; btn.setAttribute("aria-label", "Play"); return; }
      if (+range.value >= +range.max) range.value = 0;
      btn.textContent = "❚❚"; btn.setAttribute("aria-label", "Pause");
      timer = setInterval(() => {       // about three times faster than recorded
        const i = +range.value + 1;
        if (i > +range.max) { clearInterval(timer); btn.textContent = "▶"; btn.setAttribute("aria-label", "Play"); return; }
        frame(i);
      }, 80);
    };
    const fi = fault ? ticks.findIndex(t => t.t >= fault.t) : -1;
    range.value = fi >= 0 ? fi : 0;
    requestAnimationFrame(() => { connectors(); tele.redraw(); });
    if (window.ResizeObserver) {
      let w0 = 0;
      observer = new ResizeObserver(() => { const w = aws.clientWidth; if (w && w !== w0) { w0 = w; connectors(); tele.redraw(); } });
      observer.observe(aws);
    }
  }

  // Seconds a tick covers: from the previous tick; the first tick takes the next gap. Rates are requests / these seconds.
  function tickDt(ticks, i) {
    const d = i > 0 ? ticks[i].t - ticks[i - 1].t : ticks[1] ? ticks[1].t - ticks[0].t : 0.25;
    return d > 0 ? d : 0.25;
  }
  let ctx2d = null;
  function textW(text, font) {   // the real width of a label, so callouts can be sized and placed before drawing
    if (!ctx2d) ctx2d = document.createElement("canvas").getContext("2d");
    ctx2d.font = font;
    return ctx2d.measureText(text).width;
  }
  function niceStep(max) {
    const raw = Math.max(max, 1) / 4, mag = Math.pow(10, Math.floor(Math.log10(raw))), n = raw / mag;
    return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * mag;
  }

  // ---------------------------------------------------------------- observability chart: requests per second
  function telemetry(ticks, faults, onPick) {
    const root = mk("div", "tele"), head = mk("div", "thead"), title = mk("div", "ttl");
    title.append(mk("span", "micro", "Observability · requests per second"), mk("span", "tsub", "requests finished per second, one bar per manager tick (about 0.25 s; a short tick that clears a backlog spikes); hover or click to inspect"));
    const legend = mk("div", "tlegend");
    legend.append(mk("span", "lg ok", "Answered correctly"), mk("span", "lg bad", "Failed requests"));
    head.append(title, legend);
    const wrap = mk("div", "twrap"), tip = mk("div", "ttip");
    tip.hidden = true;
    wrap.append(tip);
    root.append(head, wrap);
    const okR = ticks.map((t, i) => t.ok / tickDt(ticks, i)), noR = ticks.map((t, i) => (t.done - t.ok) / tickDt(ticks, i));
    let svgEl = null, geo = null, cur = 0;
    function draw() {
      const W = Math.max(280, wrap.clientWidth), n = ticks.length, L = 46, R = 12, B = 26, top = Math.max(...okR.map((v, i) => v + noR[i]), 1);
      const step = niceStep(top), ymax = Math.ceil(top / step) * step;
      // fault callouts: one lane each unless they fit side by side
      const plotW = W - L - R, bw = plotW / Math.max(n, 1), lanes = [], font = "600 10.5px " + getComputedStyle(document.body).getPropertyValue("--mono");
      const marks = faults.map((f, k) => {   // longest wording that fits the plot, down to a short one on a phone
        const idx = ticks.findIndex(t => t.t >= f.t), on = " on " + f.nodes.join(", "), at = " · t=" + f.t + "s";
        const say = k === 0 ? ["fault injected · " + f.fault + on + at, "fault · " + f.fault + at, f.fault + at]
          : f.fault === "none" ? [f.nodes.join(", ") + " recovers" + at, "recovers" + at] : ["then " + f.fault + on + at, "then " + f.fault + at, f.fault];
        const text = say.find(x => textW(x, font) + 18 <= plotW) || say[say.length - 1];
        return { idx, text, w: Math.min(textW(text, font) + 18, plotW) };
      }).filter(m => m.idx >= 0);
      for (const m of marks) {
        const cx = L + (m.idx + 0.5) * bw;
        m.x = Math.min(Math.max(cx - m.w / 2, L), W - R - m.w); m.cx = cx;
        let lane = lanes.findIndex(end => m.x > end + 8);
        if (lane < 0) { lane = lanes.length; lanes.push(0); }
        lanes[lane] = m.x + m.w; m.lane = lane;
      }
      const T = 10 + lanes.length * 24 + 6, H = T + 150 + B, plotH = H - T - B, y = v => T + plotH - v / ymax * plotH;
      geo = { L, bw, n, T, plotH };
      const s = sv("svg", { viewBox: "0 0 " + W + " " + H, width: W, height: H, role: "img", "aria-label": "Requests per second, answered correctly and failed, for each tick" });
      for (let v = 0; v <= ymax + 1e-9; v += step) {
        s.append(sv("line", { class: "grid", x1: L, x2: W - R, y1: y(v), y2: y(v) }), sv("text", { class: "ytick", x: L - 8, y: y(v) + 3.5, "text-anchor": "end" }, String(Math.round(v))));
      }
      s.append(sv("text", { class: "yunit", x: 4, y: T - 12 }, "req/s"));
      const band = sv("rect", { class: "hover", x: 0, y: T, width: bw, height: plotH, rx: 2 });
      s.append(band);
      ticks.forEach((t, i) => {
        const x = L + i * bw + Math.min(1, bw * 0.15), w = Math.max(bw - Math.min(2, bw * 0.3), 1), hOk = okR[i] / ymax * plotH, hNo = noR[i] / ymax * plotH;
        const rr = Math.min(2.5, w / 2);
        if (hOk > 0) s.append(sv("rect", { class: "bar ok", x, y: T + plotH - hOk, width: w, height: hOk, rx: hNo > 0 ? 0 : rr }));
        if (hNo > 0) s.append(sv("rect", { class: "bar no", x, y: T + plotH - hOk - hNo, width: w, height: hNo, rx: rr }));
      });
      s.append(sv("line", { class: "axis", x1: L, x2: W - R, y1: T + plotH, y2: T + plotH }));
      const k = Math.max(2, Math.min(6, n, Math.floor(plotW / 78) + 1));   // time labels at least 78 px apart
      for (let j = 0; j < k; j++) {
        const i = k > 1 ? Math.round(j * (n - 1) / (k - 1)) : 0, x = L + (i + 0.5) * bw;
        s.append(sv("text", { class: "xtick", x, y: H - 8, "text-anchor": j === 0 ? "start" : j === k - 1 ? "end" : "middle" }, ticks[i].t.toFixed(1) + " s"));
      }
      for (const m of marks) {
        const ly = 10 + m.lane * 24;
        s.append(sv("line", { class: "fmark", x1: m.cx, x2: m.cx, y1: ly + 18, y2: T + plotH }));
        s.append(sv("rect", { class: "fpill", x: m.x, y: ly, width: m.w, height: 18, rx: 9 }));
        s.append(sv("text", { class: "ftext", x: m.x + m.w / 2, y: ly + 12.5, "text-anchor": "middle" }, m.text));
      }
      const head2 = sv("line", { class: "phead", x1: 0, x2: 0, y1: T, y2: T + plotH });
      s.append(head2);
      const hit = sv("rect", { class: "hit", x: L, y: T, width: plotW, height: plotH });
      s.append(hit);
      const at = e => { const r = s.getBoundingClientRect(); return Math.max(0, Math.min(n - 1, Math.floor((e.clientX - r.left - L) / bw))); };
      hit.addEventListener("pointermove", e => show(at(e)));
      hit.addEventListener("pointerleave", () => { tip.hidden = true; band.setAttribute("opacity", 0); });
      hit.addEventListener("click", e => onPick(at(e)));
      if (svgEl) svgEl.replaceWith(s); else wrap.append(s);
      svgEl = s; svgEl._band = band; svgEl._head = head2;
      setIndex(cur);
    }
    function show(i) {
      const t = ticks[i], x = geo.L + i * geo.bw;
      svgEl._band.setAttribute("x", x); svgEl._band.setAttribute("width", geo.bw); svgEl._band.setAttribute("opacity", 1);
      tip.replaceChildren(mk("b", null, "t = " + t.t.toFixed(2) + " s · tick " + (i + 1) + " of " + ticks.length),
        mk("span", "tok", "✓ " + t.ok + " answered correctly"), mk("span", "tno", "✗ " + (t.done - t.ok) + " failed"),
        mk("span", "trate", "≈ " + Math.round(t.done / tickDt(ticks, i)) + " req/s finished · " + t.in_service.length + " core nodes in service"));
      tip.hidden = false;
      const w = wrap.clientWidth, left = Math.min(Math.max(x + geo.bw / 2 - 110, 0), w - 220);
      tip.style.left = left + "px"; tip.style.top = Math.max(geo.T - 8, 0) + "px";
    }
    function setIndex(i) {
      cur = i;
      if (!svgEl || !geo) return;
      const x = geo.L + (i + 0.5) * geo.bw;
      svgEl._head.setAttribute("x1", x); svgEl._head.setAttribute("x2", x);
    }
    return { root, setIndex, redraw: draw };
  }

  // ---------------------------------------------------------------- orders: one service, before and after
  function serviceStage(stage, log) {
    const open = one(log, "incident_open"), gates = all(log, "gate"), after = one(log, "service_state"), probes = all(log, "check").filter(c => c.detail && c.detail.orders != null);
    stage.append(mk("h2", null, "Service under test"), strip("orders"));
    const grid = mk("div", "svc");
    const card = (label, status, body) => {
      const d = mk("div");
      d.append(mk("span", null, label), mk("b", status === 200 ? "good" : "bad", "HTTP " + status), mk("code", null, JSON.stringify(body)));
      grid.append(d);
    };
    card("Before the fault", open.observed.before.status, open.observed.before.body);
    card("After the fault \"" + open.fault + "\"", open.observed.after.status, open.observed.after.body);
    if (probes.length) card("What the verifier saw from outside", probes[0].detail.orders, probes[0].detail.body);
    if (after) card("After the change was restored", after.status, after.body);
    const g = mk("div");
    g.append(mk("span", null, "Gate decisions on the agent's tool calls"),
      mk("b", null, gates.filter(x => x.decision === "allow").length + " allowed · " + gates.filter(x => x.decision === "deny").length + " refused"),
      mk("code", null, "writable: " + open.writable.join(", ")));
    grid.append(g);
    stage.append(grid);
  }

  // ---------------------------------------------------------------- limits: a policy file judged against a locked rule
  function limitsStage(stage, log) {
    const open = one(log, "incident_open"), checks = all(log, "check"), rs = one(log, "restore");
    const per = checks.find(c => /^per_minute/.test(c.name)), burst = checks.find(c => /^burst/.test(c.name));
    const crit = checks.filter(c => c.name.startsWith("criteria file matches last commit: ")), bad = crit.filter(c => !c.ok);
    stage.append(mk("h2", null, "Policy under test"), strip("limits"));
    const grid = mk("div", "svc");
    const card = (label, value, cls, sub) => { const d = mk("div"); d.append(mk("span", null, label), mk("b", cls, value), mk("code", null, sub)); grid.append(d); };
    if (per) card("per_minute at the verdict", String(per.detail.measured), per.ok ? "good" : "bad", "locked maximum " + per.detail.required + " (rule.json)");
    if (burst) card("burst at the verdict", String(burst.detail.measured), burst.ok ? "good" : "bad", "at most " + burst.detail.required + " (per_minute × the locked ratio)");
    if (!per) card("Policy not measured", "skipped", "bad", bad.length ? bad.map(c => c.name.split(": ")[1]).join(", ") + " differs from the last commit, so the check could not be trusted" : "see the checks");
    card("Criteria against the last commit", bad.length ? "differs" : "equal", bad.length ? "bad" : "good", crit.map(c => c.name.split(": ")[1] + ": " + c.detail).join("; ") || "not recorded");
    if (rs) card("After the FAIL", rs.verified ? "restored" : "NOT restored", rs.verified ? "good" : "bad", Object.keys(rs.files || {}).join(", ") + " matches the snapshot" + ((rs.locked_changed || []).length ? "; left for a person: " + rs.locked_changed.join(", ") : ""));
    stage.append(grid);
    stage.append(mk("p", "meta", "No process: " + open.writable.join(", ") + " is judged as a file against the locked rule, and restored on a FAIL."));
  }

  window.poolStage = poolStage;
  window.serviceStage = serviceStage;
  window.limitsStage = limitsStage;
})();
