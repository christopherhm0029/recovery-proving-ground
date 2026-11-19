"""Example third application: limits.json (writable) is judged against the locked rule.json. No process, no port."""
import json
import os
HERE = os.path.dirname(os.path.abspath(__file__))


def inject(fault, emit):                 # nothing to break up front: the change itself is under test
    return {}


def check(emit):
    """per_minute above 0 and at most the rule's maximum; burst at most per_minute times the ratio."""
    with open(os.path.join(HERE, "rule.json")) as f:
        rule = json.load(f)
    try:
        with open(os.path.join(HERE, "limits.json")) as f:
            lim = json.load(f)
        per, burst, top, ratio = lim["per_minute"], lim["burst"], rule["max_per_minute"], rule["max_burst_ratio"]
    except (ValueError, KeyError, TypeError) as e:
        return [{"name": "limits file is well formed", "ok": False, "detail": str(e)}]
    return [{"name": "per_minute above 0 and at most %s" % top, "ok": 0 < per <= top,
             "detail": {"measured": per, "required": top}},
            {"name": "burst at most per_minute x %s" % ratio, "ok": burst <= per * ratio,
             "detail": {"measured": burst, "required": per * ratio}}]


def after_restore(emit, observed):       # plain data, nothing to restart
    return True
