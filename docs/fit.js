/* Recovery Proving Ground viewer: fit the page to the window and let the reader adjust it. Scales <body> with the CSS
   zoom property: fit = clamp(0.5, min(width / 1440, height / 800), 1.4) for windows 760 px wide or more, 1 on a phone.
   The header's - / label / + control multiplies the current scale by about 1.1 (0.5 to 2); the label returns to Fit.
   The choice is kept in localStorage, inside try/catch, so the page also works with storage blocked.
   It sets --vw and --vh (the window size in zoomed pixels) for the CSS that cannot use vw and vh, and fires "resize"
   after a manual change so canvas.js redraws its wires. Browser zoom (cmd +/-) stays on top: the window size is
   divided by the change in devicePixelRatio since load, so zooming the browser is not cancelled. No network, no library. */
(function () {
  "use strict";
  var KEY = "pg-zoom", MIN = 0.5, MAX = 2, STEP = 1.1, W0 = 1440, H0 = 800;
  var dpr0 = window.devicePixelRatio || 1, manual = null, cur = 1, out, val, inn;
  var clamp = function (lo, v, hi) { return Math.max(lo, Math.min(hi, v)); };
  try { var saved = parseFloat(window.localStorage.getItem(KEY)); if (isFinite(saved) && saved > 0) manual = clamp(MIN, saved, MAX); } catch (e) { manual = null; }

  function fit() {
    var k = (window.devicePixelRatio || 1) / dpr0, w = window.innerWidth * k, h = window.innerHeight * k;
    return w >= 760 ? clamp(0.5, Math.min(w / W0, h / H0), 1.4) : 1;
  }
  function label() {
    if (!val) return;
    var pct = Math.round(cur * 100);
    val.textContent = manual === null ? "Fit" : pct + "%";
    val.setAttribute("aria-label", manual === null ? "Zoom fits the window" : "Zoom " + pct + " percent. Activate to fit the window");
    val.title = manual === null ? "Zoom follows the window size" : "Back to Fit";
    out.setAttribute("aria-disabled", String(cur <= MIN + 1e-6)); inn.setAttribute("aria-disabled", String(cur >= MAX - 1e-6));
  }
  function apply() {
    cur = manual === null ? fit() : manual;
    document.body.style.zoom = cur === 1 ? "" : String(cur);
    var s = document.documentElement.style;
    s.setProperty("--vw", window.innerWidth / cur + "px"); s.setProperty("--vh", window.innerHeight / cur + "px");
    label();
  }
  function set(v) {
    manual = v;
    try { if (v === null) window.localStorage.removeItem(KEY); else window.localStorage.setItem(KEY, String(v)); } catch (e) { /* storage blocked: the choice lasts for this visit */ }
    apply();
    window.dispatchEvent(new Event("resize"));
  }
  function step(f) {
    var next = clamp(MIN, Math.round(cur * f * 1000) / 1000, MAX);
    if (Math.abs(next - cur) > 1e-6) set(next);
  }

  apply();
  window.addEventListener("resize", apply);
  document.addEventListener("DOMContentLoaded", function () {
    out = document.getElementById("zoom-out"); val = document.getElementById("zoom-val"); inn = document.getElementById("zoom-in");
    if (!out || !val || !inn) return;
    out.addEventListener("click", function () { step(1 / STEP); });
    inn.addEventListener("click", function () { step(STEP); });
    val.addEventListener("click", function () { if (manual !== null) set(null); });
    label();
  });
})();
