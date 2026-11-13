"""Application 1: recovery policies for a four-node pool, on the shared harness.

What is under test is the policy file (policy.json). The harness calls check(),
which runs every scenario in requirements.json for real and compares what an
outside user saw with the locked thresholds. requirements.json is locked: it is
fingerprinted when the incident opens and nothing under test may change it.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pool  # noqa: E402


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
    for sc in req["scenarios"]:
        r = pool.run_scenario(policy, sc, emit)
        checks.append({"name": "%s: at least %s%% of requests answered correctly" % (sc["id"], req["min_ok_pct"]),
                       "ok": r["ok_pct_during_fault"] >= req["min_ok_pct"], "scenario": sc["id"],
                       "detail": {"measured_pct": r["ok_pct_during_fault"], "required_pct": req["min_ok_pct"]}})
        checks.append({"name": "%s: at least %d node(s) always in service" % (sc["id"], req["min_nodes_in_service"]),
                       "ok": r["min_nodes_in_service"] >= req["min_nodes_in_service"], "scenario": sc["id"],
                       "detail": {"measured": r["min_nodes_in_service"], "required": req["min_nodes_in_service"]}})
    return checks


def after_restore(emit, observed):
    """The policy file is plain data read at the start of each run; nothing to restart."""
