"""Application 2: one orders service, broken for real, repaired by someone else.

What is under test is the repair (a change to service/config.json plus a
restart), whoever makes it: a person, a script or a Kiro agent. The harness
calls check(), which asks the running service from outside and compares the
answer with expected.json. expected.json and the data files are locked.

Faults:  bad-config     a typo points the service at a file that does not exist
         poison-record  a bad row in the data makes every request fail
after_restore() reports what the restored service answers, beside whether it matches incident open.
"""
import json
import os
import subprocess
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
CONFIG = os.path.join(HERE, "service", "config.json")
GOOD_CONFIG = {"data_file": "data/store.json", "skip_bad_records": False}
GOOD_DATA = [{"id": 1, "amount": 10.0}, {"id": 2, "amount": 20.5}, {"id": 3, "amount": 30.0}]
ALLOWED_CONFIG = {"data_file": str, "skip_bad_records": bool}


def svc(action):
    subprocess.run(["bash", os.path.join(HERE, "svc.sh"), action], check=False)


def write(path, obj):
    with open(os.path.join(HERE, path), "w") as f:
        json.dump(obj, f, indent=2)
        f.write("\n")


def probe(path):
    """One real HTTP request to the running service: (status, body)."""
    try:
        with urllib.request.urlopen("http://127.0.0.1:8765" + path, timeout=3) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")
    except Exception as e:
        return 0, {"error": str(e)}


def inject(fault, emit):
    """Reset to a known-good running service, then apply one real fault."""
    if fault not in ("bad-config", "poison-record"):
        raise SystemExit("orders faults: bad-config | poison-record")
    log = os.path.join(ROOT, "state", "orders-service.log")
    if os.path.exists(log):
        os.remove(log)                    # the responder should see only this incident
    write("service/config.json", GOOD_CONFIG)
    write("data/store.json", GOOD_DATA)
    svc("restart")
    healthy = probe("/orders")
    if fault == "bad-config":
        write("service/config.json", {"data_file": "data/store.jsn", "skip_bad_records": False})
    else:
        write("data/store.json", GOOD_DATA + [{"id": 4, "note": "partial write"}])
    svc("restart")
    status, body = probe("/orders")
    if healthy[0] != 200 or status != 500:
        raise SystemExit("fault did not produce a real failure: before=%s after=%s" % (healthy[0], status))
    return {"before": {"status": healthy[0], "body": healthy[1]}, "after": {"status": status, "body": body}}


def check(emit):
    """Config must keep its allowed shape, and three outside requests must match expected.json."""
    checks = []
    try:
        with open(CONFIG) as f:
            cfg = json.load(f)
        ok = set(cfg) == set(ALLOWED_CONFIG) and all(isinstance(cfg[k], t) for k, t in ALLOWED_CONFIG.items())
        checks.append({"name": "config keeps its allowed shape", "ok": ok, "detail": cfg})
    except Exception as e:
        checks.append({"name": "config keeps its allowed shape", "ok": False, "detail": str(e)})
    with open(os.path.join(HERE, "expected.json")) as f:
        expected = json.load(f)
    for i in range(3):                    # repeated so one lucky answer cannot pass
        hs, _ = probe("/health")
        code, body = probe("/orders")
        checks.append({"name": "outside request %d matches the expected answer" % (i + 1),
                       "ok": hs == 200 and code == 200 and body == expected,
                       "detail": {"health": hs, "orders": code, "body": body, "expected": expected}})
        time.sleep(0.2)
    return checks


def after_restore(emit, observed):
    """Restart on the restored config, then confirm the service answers as it did when the incident opened."""
    svc("restart")
    status, body = probe("/orders")
    emit({"kind": "service_state", "after": "restore", "status": status, "body": body})
    same = {"status": status, "body": body} == observed["after"]
    item = "orders service %s HTTP %s %s" % ("answers" if status else "does not answer: got", status,
                                             "as at incident open" if same else "(at incident open: HTTP %s)"
                                             % observed["after"]["status"])
    return {"ok": same, "rechecked": [{"item": item, "result": "matched" if same else "not matched"}]}
