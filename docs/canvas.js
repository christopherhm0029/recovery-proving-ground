// Recovery Proving Ground control room: the topology canvas and the five-step stepper.
// Draws the real architecture zones (actor, deterministic boundary, target system, quarantine, after exit) as HTML cards,
// with SVG wires computed from the cards' positions, so the same canvas lays out on a desktop and stacks on a phone.
// It only draws what model.js derived from the evidence log; it holds no numbers of its own.
(function () {
  const mk = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const NS = "http://www.w3.org/2000/svg";
  const sv = (tag, attrs) => { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); return e; };
  const ICON = {   // 24-unit stroke icons, drawn inline (no icon font, no network)
    actor: '<rect x="5" y="7" width="14" height="11" rx="3"/><path d="M12 3v4M9 12h.01M15 12h.01M9.5 15.5h5"/>',
    gate: '<path d="M12 3l7 3v5c0 4.5-3 8-7 10-4-2-7-5.5-7-10V6z"/><path d="M9 12l2 2 4-4"/>',
    criteria: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 018 0v3M12 15v2"/>',
    verifier: '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.2-4.2M8.5 11l2 2 3.5-3.8"/>',
    target: '<rect x="4" y="4" width="16" height="6.5" rx="1.5"/><rect x="4" y="13.5" width="16" height="6.5" rx="1.5"/><path d="M8 7.2h.01M8 16.7h.01"/>',
    rollback: '<path d="M4.5 12a7.5 7.5 0 107.5-7.5A7.5 7.5 0 006.6 6.8"/><path d="M4.5 3.5v4.5H9"/>',
    handoff: '<circle cx="9" cy="8" r="3"/><path d="M3.5 19c.8-3.4 3-5 5.5-5s4.7 1.6 5.5 5M15 11h6M18 8l3 3-3 3"/>',
    confirm: '<path d="M3 12.5l4 4 7.5-8.5M10.5 16.5l1 1 8.5-9.5"/>' };
  const ZONES = [
    ["actor", "Actor zone", ["actor"]], ["boundary", "Deterministic boundary", ["gate", "criteria", "verifier"]],
    ["target", "Target system", ["target"]], ["quar", "Quarantine / rollback", ["rollback", "handoff"]], ["after", "After the agent exits", ["confirm"]]];
  // Each wire: from node, side, fraction along that side; to node, side, fraction; and an optional extra pull.
  const WIRES = {
    call: ["actor", "right", 0.35, "gate", "left", 0.35], refuse: ["gate", "left", 0.72, "actor", "right", 0.72],
    direct: ["actor", "top", 0.5, "target", "top", 0.5, "over"], write: ["gate", "right", 0.5, "target", "left", 0.3],
    crit: ["criteria", "bottom", 0.5, "verifier", "top", 0.5], probe: ["verifier", "right", 0.5, "target", "left", 0.72],
    fail: ["verifier", "bottom", 0.5, "rollback", "top", 0.5], restore: ["rollback", "right", 0.3, "target", "bottom", 0.5],
    handoff: ["rollback", "right", 0.7, "handoff", "left", 0.5], confirm: ["verifier", "left", 0.5, "confirm", "top", 0.5] };
  const DIR = { left: [-1, 0], right: [1, 0], top: [0, -1], bottom: [0, 1] };
  const TONES = ["ok", "bad", "blue", "warn", "na"];
  let box = null, model = null, cards = {}, svgEl = null, used = new Set(), lit = { nodes: [], paths: [] }, onNode = null;

  function icon(k) { const s = sv("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" }); s.innerHTML = ICON[k]; return s; }

  function render(el, m, handlers) {
    box = el; model = m; onNode = handlers.onNode; cards = {};
    used = new Set(m.steps.flatMap(s => s.paths));
    el.replaceChildren();
    svgEl = sv("svg", { class: "wires", "aria-hidden": "true" });
    el.append(svgEl);
    for (const [key, label, keys] of ZONES) {
      const z = mk("div", "zone z-" + key);
      z.append(mk("span", "zlabel", label));
      const inner = mk("div", "zbody");
      for (const k of keys) {
        const n = m.nodes[k], st = m.states[k] || { line: "", tone: "na" }, c = mk("button", "tnode t-" + st.tone);
        c.type = "button"; c.dataset.node = k;
        c.setAttribute("aria-label", n.title + ": " + st.line);
        const ic = mk("span", "ico"); ic.append(icon(k));
        const txt = mk("span", "ttext");
        txt.append(mk("span", "tt", n.title), mk("span", "ts", n.sub || ""));
        c.append(ic, txt, mk("span", "tl", st.line), mk("span", "tdot"));
        c.onclick = () => onNode && onNode(k);
        inner.append(c);
        cards[k] = c;
      }
      z.append(inner);
      el.append(z);
    }
    draw();
  }

  function anchor(r, side, f) {
    if (side === "left") return [r.left, r.top + r.height * f];
    if (side === "right") return [r.right, r.top + r.height * f];
    if (side === "top") return [r.left + r.width * f, r.top];
    return [r.left + r.width * f, r.bottom];
  }

  // Wires are measured from the laid-out cards; on a narrow screen the cards stack and the wires are not drawn.
  function draw() {
    if (!box || !svgEl) return;
    svgEl.replaceChildren();
    if (getComputedStyle(svgEl).display === "none") return;
    const bb = box.getBoundingClientRect(), k = bb.width && box.offsetWidth ? bb.width / box.offsetWidth : 1;   // k: page zoom (fit.js scales body)
    const b = { left: bb.left, top: bb.top, width: bb.width / k, height: bb.height / k };
    svgEl.setAttribute("width", b.width); svgEl.setAttribute("height", b.height);
    svgEl.setAttribute("viewBox", "0 0 " + b.width + " " + b.height);
    const defs = sv("defs", {});
    for (const t of TONES.concat("idle")) {
      const mkr = sv("marker", { id: "ah-" + t, viewBox: "0 0 10 10", refX: 9, refY: 5, markerWidth: 7, markerHeight: 7, orient: "auto-start-reverse" });
      mkr.append(sv("path", { d: "M0 0L10 5L0 10z", class: "ah ah-" + t }));
      defs.append(mkr);
    }
    svgEl.append(defs);
    const rel = el => { const r = el.getBoundingClientRect(); return { left: (r.left - b.left) / k, right: (r.right - b.left) / k, top: (r.top - b.top) / k, bottom: (r.bottom - b.top) / k, width: r.width / k, height: r.height / k }; };
    for (const key in WIRES) {
      const [a, sa, fa, z, sz, fz, pull] = WIRES[key];
      if (!cards[a] || !cards[z]) continue;
      const p1 = anchor(rel(cards[a]), sa, fa), p2 = anchor(rel(cards[z]), sz, fz);
      let d, mid, room;
      if (pull === "over") {             // up out of the actor zone, across above every zone, down into the target
        const top = Math.min(...[...box.querySelectorAll(".zone")].map(z => rel(z).top)) - 20, r = 12;
        d = "M" + p1 + " L" + p1[0] + "," + (top + r) + " Q" + p1[0] + "," + top + " " + (p1[0] + r) + "," + top +
          " L" + (p2[0] - r) + "," + top + " Q" + p2[0] + "," + top + " " + p2[0] + "," + (top + r) + " L" + p2;
        mid = [(p1[0] + p2[0]) / 2, top]; room = Math.abs(p2[0] - p1[0]);
      } else {
        const k = Math.max(36, Math.hypot(p2[0] - p1[0], p2[1] - p1[1]) * 0.38);
        const c1 = [p1[0] + DIR[sa][0] * k, p1[1] + DIR[sa][1] * k], c2 = [p2[0] + DIR[sz][0] * k, p2[1] + DIR[sz][1] * k];
        d = "M" + p1 + " C" + c1 + " " + c2 + " " + p2;
        mid = [0.125 * p1[0] + 0.375 * c1[0] + 0.375 * c2[0] + 0.125 * p2[0], 0.125 * p1[1] + 0.375 * c1[1] + 0.375 * c2[1] + 0.125 * p2[1]];
        room = Math.hypot(p2[0] - p1[0], p2[1] - p1[1]);
      }
      const isUsed = used.has(key), on = lit.paths.includes(key), tone = (model.tones[key] || {}).tone || "na";
      const cls = "wire " + (on ? "lit w-" + tone : isUsed ? "used" : "idle");
      svgEl.append(sv("path", { d, class: cls, "marker-end": "url(#ah-" + (on ? tone : "idle") + ")", "data-wire": key }));
      const label = (model.tones[key] || {}).label || key;
      if (isUsed && room > label.length * 6.6 + 24) {   // a label goes only where the wire has room for it; cards would hide it
        const t = sv("text", { x: mid[0], y: mid[1] - 6, class: "wlabel" + (on ? " lit l-" + tone : ""), "text-anchor": "middle" });
        t.textContent = label;
        svgEl.append(t);
      }
    }
  }

  // Light the nodes and wires of one step, or of one node and the wires that touch it.
  function focus(nodes, paths, picked) {
    lit = { nodes, paths };
    for (const k in cards) {
      const c = cards[k];
      c.classList.toggle("lit", nodes.includes(k));
      c.classList.toggle("dim", nodes.length > 0 && !nodes.includes(k));
      c.classList.toggle("picked", k === picked);
      c.setAttribute("aria-pressed", String(k === picked));
    }
    draw();
  }
  function focusNode(k) {
    const paths = [...used].filter(w => WIRES[w][0] === k || WIRES[w][3] === k);
    const near = new Set([k]);
    for (const w of paths) { near.add(WIRES[w][0]); near.add(WIRES[w][3]); }
    focus([...near], paths, k);
  }

  function stepper(el, m, current, onStep) {
    el.replaceChildren();
    const ol = mk("ol", "steps");
    m.steps.forEach((s, i) => {
      const li = mk("li"), b = mk("button", "step t-" + s.tone + (i === current ? " on" : i < current ? " done" : ""));
      b.type = "button";
      b.setAttribute("aria-current", i === current ? "step" : "false");
      b.append(mk("span", "num", String(i + 1)), mk("span", "slabel", window.Model.STEPS[i]), mk("span", "shead", s.head || ""));
      b.onclick = () => onStep(i);
      li.append(b);
      ol.append(li);
    });
    el.append(ol);
  }

  let pending = 0;
  const redraw = () => { cancelAnimationFrame(pending); pending = requestAnimationFrame(draw); };
  window.addEventListener("resize", redraw);
  if (window.ResizeObserver) new ResizeObserver(redraw).observe(document.documentElement);
  window.Canvas = { render, focus, focusNode, stepper, redraw };
})();
