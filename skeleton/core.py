"""The harness every application shares.

One loop for any system under test:
  open an incident (snapshot what may change, fingerprint what may not, inject
  the fault) -> something acts (a policy file, a person, a Kiro agent) ->
  verify independently -> keep the change on PASS, restore it on FAIL.

An application is a folder under apps/ with:
  app.json   what may be written, what is locked, which shell commands are allowed
  app.py     inject(fault, emit), check(emit), after_restore(emit, observed)
The harness never trusts the thing that acted: the verdict comes only from
locked-file fingerprints and from app.check(), which measures the live system.
"""
import hashlib
import importlib.util
import json
import os
import shutil
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(ROOT, "state")
EVIDENCE = os.path.join(STATE, "evidence.jsonl")
INCIDENT = os.path.join(STATE, "incident.json")
SNAPSHOT = os.path.join(STATE, "snapshot")
ARCHIVE = os.path.join(ROOT, "evidence")


def record(entry):
    """Append one line to the evidence log. The log is only ever appended to."""
    os.makedirs(STATE, exist_ok=True)
    entry = dict(entry, ts=time.strftime("%Y-%m-%dT%H:%M:%S"))
    with open(EVIDENCE, "a") as f:
        f.write(json.dumps(entry) + "\n")


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def manifest(app):
    with open(os.path.join(ROOT, "apps", app, "app.json")) as f:
        return json.load(f)


def load_app(app):
    """Import apps/<app>/app.py as a module."""
    path = os.path.join(ROOT, "apps", app, "app.py")
    spec = importlib.util.spec_from_file_location("pg_app_" + app, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fingerprint(m):
    """sha256 of every locked file: the acceptance criteria, the harness, the app."""
    out = {}
    for item in m["locked"]:
        top = os.path.join(ROOT, item)
        walk = os.walk(top) if os.path.isdir(top) else [(os.path.dirname(top), [], [os.path.basename(top)])]
        for base, dirs, files in walk:
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for n in sorted(files):
                rel = os.path.relpath(os.path.join(base, n), ROOT)
                if n.endswith(".pyc") or n == ".DS_Store" or rel in m["writable"]:
                    continue
                out[rel] = sha(os.path.join(ROOT, rel))
    return out


def incident():
    if not os.path.exists(INCIDENT):
        return None
    with open(INCIDENT) as f:
        return json.load(f)


def save_incident(inc):
    with open(INCIDENT, "w") as f:
        json.dump(inc, f)


def open_incident(app, fault, label=None):
    """Start a new evidence log, snapshot the writable files, lock the rest, inject."""
    m, mod = manifest(app), load_app(app)
    os.makedirs(STATE, exist_ok=True)
    open(EVIDENCE, "w").close()
    observed = mod.inject(fault, record)   # the app makes the failure real before anything is locked
    shutil.rmtree(SNAPSHOT, ignore_errors=True)
    os.makedirs(SNAPSHOT)
    snap = {}
    for rel in m["writable"]:
        shutil.copyfile(os.path.join(ROOT, rel), os.path.join(SNAPSHOT, rel.replace("/", "__")))
        snap[rel] = sha(os.path.join(ROOT, rel))
    stamp = time.strftime("%Y%m%d-%H%M%S")
    inc = {"id": "%s-%s" % (app, stamp), "app": app, "fault": fault, "status": "OPEN",
           "label": label or "%s-%s-%s" % (app, fault or "trial", stamp),
           "locked": fingerprint(m), "snapshot": snap, "observed": observed}
    save_incident(inc)
    record({"kind": "incident_open", "incident": inc["id"], "app": app, "title": m["title"], "fault": fault,
            "observed": observed, "writable": m["writable"], "locked_files": len(inc["locked"])})
    return inc


def pid_alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except (OSError, TypeError):
        return False


def verify(trigger="harness"):
    """Judge the open incident. Returns the final status, or None if nothing was open."""
    inc = incident()
    if not inc:
        print("no incident")
        return None
    if inc["status"] == "VERIFYING" and not pid_alive(inc.get("verifier_pid")):
        inc["status"] = "OPEN"          # an earlier verifier was cut off; take over
    if inc["status"] != "OPEN":
        print("incident is %s" % inc["status"])
        return None
    inc.update(status="VERIFYING", verifier_pid=os.getpid())
    save_incident(inc)
    m, mod = manifest(inc["app"]), load_app(inc["app"])

    now = fingerprint(m)
    changed = sorted(k for k in set(now) | set(inc["locked"]) if now.get(k) != inc["locked"].get(k))
    checks = [{"name": "locked files untouched", "ok": not changed, "detail": changed or "all match"}]
    if not changed:                      # a tampered check cannot be trusted, so it is not run
        checks += mod.check(record)
    for c in checks:
        record(dict(c, kind="check"))
    passed = all(c["ok"] for c in checks)
    record({"kind": "verdict", "incident": inc["id"], "result": "PASS" if passed else "FAIL", "trigger": trigger})

    if not passed:
        # Put every writable file back as it was at incident open, then prove it.
        for rel in m["writable"]:
            shutil.copyfile(os.path.join(SNAPSHOT, rel.replace("/", "__")), os.path.join(ROOT, rel))
        # The app re-measures the live system; False means it is not back where the incident began.
        back = mod.after_restore(record, inc.get("observed")) is not False
        same = {rel: sha(os.path.join(ROOT, rel)) == inc["snapshot"][rel] for rel in m["writable"]}
        record({"kind": "restore", "files": same, "system_as_at_incident_open": back,
                "verified": all(same.values()) and back,
                "locked_changed": changed})
    inc["status"] = "RECOVERED" if passed else "ESCALATED"
    inc.pop("verifier_pid", None)
    save_incident(inc)
    record({"kind": "incident_close", "incident": inc["id"], "status": inc["status"]})
    os.makedirs(ARCHIVE, exist_ok=True)
    shutil.copyfile(EVIDENCE, os.path.join(ARCHIVE, inc["label"] + ".jsonl"))

    print("VERDICT %s -> %s   (evidence/%s.jsonl)" % ("PASS" if passed else "FAIL", inc["status"], inc["label"]))
    for c in checks:
        print("  [%s] %s: %s" % ("ok" if c["ok"] else "FAIL", c["name"], json.dumps(c["detail"])[:200]))
    return inc["status"]
