// Recovery Proving Ground: helpers shared by the control room. verdictPass() picks the pass of a pool log that ended
// in the verdict; handoffLines() is a port of core.handoff() in skeleton/core.py (checked against it);
// CAL and HANDOFF_NOTE are the wording used everywhere for scenarios C and D and for the HANDOFF block.
(function () {
  const HANDOFF_NOTE = "“Why” names each check that failed: a check called “… matches the expected answer” failed to match.";
  const CAL = "calibrated SLA & cost scenarios (C & D), not held-out";   // how scenarios C and D are described everywhere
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

  window.verdictPass = verdictPass;
  window.passCount = passCount;
  window.CAL = CAL;
  window.HANDOFF_NOTE = HANDOFF_NOTE;
  window.handoffLines = handoffLines;
})();
