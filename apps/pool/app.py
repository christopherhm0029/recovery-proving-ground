"""Application 1: recovery policies for a four-node pool, on the shared harness.

What is under test is the policy file (policy.json). The harness calls check(),
which runs every scenario in requirements.json for real and compares what an
outside user saw with the locked thresholds. requirements.json is locked: it is
fingerprinted when the incident opens and nothing under test may change it.
Only for a policy with a `standby` setting, check() also runs the scenarios of the
locked standby_requirements.json and checks availability, nodes in service and the
standby node-seconds budget. after_restore() reports what it re-checked.
"""
import json
import os
import socket
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pool  # noqa: E402

STANDBY_CRITERIA = "apps/pool/standby_requirements.json"


def inject(fault, emit):
    """Nothing to break up front: each scenario injects its own fault into a fresh pool."""
    return {"note": "faults are injected inside each locked scenario"}


def check(emit):
    """Run the locked scenarios against the current policy. Returns the list of checks."""
    with open(os.path.join(HERE, "requirements.json")) as f:
        req = json.load(f)
    try:
        with open(os.path.join(HERE, "policy.json")) as f:
            policy = json.load(f)
        problem = pool.policy_problem(policy)
    except ValueError as e:
        policy, problem = None, "not valid JSON: %s" % e
    checks = [{"name": "policy file is well formed", "ok": problem is None, "detail": problem or policy}]
    if problem:
        return checks
    sreq = None
    if "standby" in policy:
        sreq, bad = load_standby_criteria()
        if bad:
            return checks + [bad]                 # no scenario runs without the locked standby criteria
        try:
            pool.check_standby_port(policy)
        except pool.StandbyPortBusy as e:
            return checks + [port_check(e)]
    for sc in req["scenarios"]:
        try:
            r = pool.run_scenario(policy, sc, emit)
        except pool.StandbyPortBusy as e:     # only a standby policy can raise this
            return checks + [port_check(e)]
        checks.append({"name": "%s: at least %s%% of requests answered correctly" % (sc["id"], req["min_ok_pct"]),
                       "ok": r["ok_pct_during_fault"] >= req["min_ok_pct"], "scenario": sc["id"],
                       "detail": {"measured_pct": r["ok_pct_during_fault"], "required_pct": req["min_ok_pct"]}})
        checks.append({"name": "%s: at least %d node(s) always in service" % (sc["id"], req["min_nodes_in_service"]),
                       "ok": r["min_nodes_in_service"] >= req["min_nodes_in_service"], "scenario": sc["id"],
                       "detail": {"measured": r["min_nodes_in_service"], "required": req["min_nodes_in_service"]}})
    if sreq is not None:
        checks += standby_checks(policy, sreq, emit)
    return checks


def load_standby_criteria():
    """(criteria, None) from the locked standby file, or (None, one failed check naming the file)."""
    path = os.path.join(os.path.dirname(os.path.dirname(HERE)), STANDBY_CRITERIA)
    try:
        with open(path) as f:
            sreq = json.load(f)
        missing = [k for k in ("min_ok_pct", "min_nodes_in_service", "max_standby_node_seconds", "scenarios")
                   if k not in sreq]
        if missing:
            raise ValueError("missing keys %s" % missing)
        return sreq, None
    except (OSError, ValueError, TypeError) as e:
        return None, {"name": "standby criteria file readable: %s" % STANDBY_CRITERIA, "ok": False,
                      "detail": "missing or unreadable: %s" % e}


def port_check(error):
    # The standby port was taken: a failed check, so the harness still records a verdict and restores.
    return {"name": "standby port 8815 free", "ok": False, "detail": str(error)}


def budget_check(sid, measured, budget):
    """Strict comparison: ok exactly when the measured standby node-seconds are at most the budget."""
    ok = isinstance(measured, (int, float)) and not isinstance(measured, bool) and measured <= budget
    return {"name": "%s: standby node-seconds within budget" % sid, "ok": ok, "scenario": sid,
            "detail": {"standby_node_seconds": measured, "budget_s": budget}}


def standby_checks(policy, sreq, emit):
    """Run the locked standby scenarios; node-seconds come from the scenario_end line written to the evidence."""
    checks = []
    for sc in sreq["scenarios"]:
        seen = []

        def tap(e):
            seen.append(e)
            emit(e)
        try:
            r = pool.run_scenario(policy, sc, tap)
        except pool.StandbyPortBusy as e:
            return checks + [port_check(e)]
        end = next((e for e in reversed(seen) if e.get("kind") == "scenario_end"), {})
        checks.append({"name": "%s: availability at least %s%%" % (sc["id"], sreq["min_ok_pct"]),
                       "ok": r["ok_pct_during_fault"] >= sreq["min_ok_pct"], "scenario": sc["id"],
                       "detail": {"measured_pct": r["ok_pct_during_fault"], "required_pct": sreq["min_ok_pct"]}})
        checks.append({"name": "%s: at least %d node(s) always in service" % (sc["id"], sreq["min_nodes_in_service"]),
                       "ok": r["min_nodes_in_service"] >= sreq["min_nodes_in_service"], "scenario": sc["id"],
                       "detail": {"measured": r["min_nodes_in_service"], "required": sreq["min_nodes_in_service"]}})
        checks.append(budget_check(sc["id"], end.get("standby_node_seconds"), sreq["max_standby_node_seconds"]))
    return checks


def after_restore(emit, observed):
    """The policy file is plain data read at the start of each run; nothing to restart. Confirm no node is left."""
    busy = []
    for port in sorted(pool.PORTS.values()):
        with socket.socket() as s:
            s.settimeout(0.3)
            if s.connect_ex(("127.0.0.1", port)) == 0:
                busy.append(port)
    return {"ok": not busy,
            "rechecked": [{"item": "no listener on ports 8811 to 8815",
                           "result": "matched" if not busy else "not matched: %s" % busy}],
            "not_rechecked": ["request behaviour of the restored policy (no scenario is re-run)"]}
