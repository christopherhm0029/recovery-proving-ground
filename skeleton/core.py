"""The harness every application shares.

One loop for any system under test:
  open an incident (snapshot what may change, fingerprint what may not, inject
  the fault) -> something acts (a policy file, a person, a Kiro agent) ->
  verify independently -> keep the change on PASS, restore it on FAIL.

An application is a folder under apps/ with:
  app.json   what may be written, what is locked, which shell commands are allowed,
             and which locked files are the acceptance criteria ("criteria")
  app.py     inject(fault, emit), check(emit), after_restore(emit, observed)
The harness never trusts the thing that acted: the verdict comes only from
locked-file fingerprints, from a byte comparison of the criteria files with the
last git commit (stored fingerprints in state/ could be rewritten), and from
app.check(), which measures the live system. Any check that cannot run fails.
On FAIL it prints a HANDOFF block for the person who takes over. confirm() re-runs the
same judgement after the actor has gone, without restoring anything.
"""
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(ROOT, "state")
EVIDENCE = os.path.join(STATE, "evidence.jsonl")
INCIDENT = os.path.join(STATE, "incident.json")
SNAPSHOT = os.path.join(STATE, "snapshot")
ARCHIVE = os.path.join(ROOT, "evidence")
GIT_TIMEOUT_S = 10
BUSY = ("Another proving-ground incident is already active; wait for it to finish. "
        "(If none is running, `run.py verify` closes a stale one.)")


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


def archived_ids():
    """Incident ids already carried by an evidence file or by the current state/incident.json."""
    ids = set()
    try:
        ids.add(incident()["id"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    try:
        names = os.listdir(ARCHIVE)
    except OSError:
        names = []
    for n in names:
        if not n.endswith(".jsonl"):
            continue
        try:
            with open(os.path.join(ARCHIVE, n), errors="replace") as f:
                for line in f:
                    try:
                        v = json.loads(line).get("incident")
                    except (ValueError, AttributeError):
                        continue
                    if isinstance(v, str):
                        ids.add(v)
        except OSError:
            pass
    return ids


def unique_id(base, used):
    """base if unused, else base-2, base-3 ... (the same convention as evidence labels)."""
    inc_id, n = base, 1
    while inc_id in used:
        n += 1
        inc_id = "%s-%d" % (base, n)
    return inc_id


def lock_path():
    return os.path.join(STATE, ".lock")   # read at call time, so a test that patches STATE gets its own lock


def lock_held():
    """True if state/.lock belongs to a run that may still be going. Unreadable counts as held (fail closed)."""
    try:
        with open(lock_path()) as f:
            pid = int(f.read().strip())
    except FileNotFoundError:
        return False
    except (OSError, ValueError):
        return True
    if pid == os.getpid():
        return False                       # this process cannot run two incidents at once; it re-takes its own lock
    if pid_alive(pid):
        return True
    try:
        inc = incident()                   # holder is gone: stale, unless it left an incident open for verify()
    except (OSError, ValueError):
        return True
    return bool(inc) and inc.get("status") in ("OPEN", "VERIFYING")


def acquire_lock():
    """Create state/.lock atomically (O_EXCL) holding our pid; exit 1 with a message if another run holds it."""
    os.makedirs(STATE, exist_ok=True)
    for _ in range(2):                     # the second try only follows the removal of a stale lock
        try:
            fd = os.open(lock_path(), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            if lock_held():
                raise SystemExit(BUSY)
            release_lock()
            continue
        with os.fdopen(fd, "w") as f:
            f.write(str(os.getpid()))
        return
    raise SystemExit(BUSY)                 # another run took the lock between our two tries


def release_lock():
    try:
        os.remove(lock_path())
    except FileNotFoundError:
        pass


def open_incident(app, fault, label=None):
    """Take the run lock, then open the incident. The lock stays until verify() concludes it, or opening fails."""
    acquire_lock()
    try:
        return _open_incident(app, fault, label)
    except BaseException:                  # also SystemExit from an app that refuses a fault name
        release_lock()
        raise


def _open_incident(app, fault, label=None):
    """Start a new evidence log, snapshot the writable files, lock the rest, inject."""
    used_ids = archived_ids()   # read before the evidence log is reset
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
    if not label:   # an automatic label never reuses an existing evidence file; an explicit one may, on purpose
        base = label = "%s-%s-%s" % (app, fault or "trial", stamp)
        n = 1
        while os.path.exists(os.path.join(ARCHIVE, label + ".jsonl")):
            n += 1
            label = "%s-%d" % (base, n)
    inc_id = unique_id("%s-%s" % (app, stamp), used_ids)
    inc = {"id": inc_id, "app": app, "fault": fault, "status": "OPEN",
           "label": label,
           "locked": fingerprint(m), "snapshot": snap, "observed": observed}
    save_incident(inc)
    record({"kind": "incident_open", "incident": inc["id"], "app": app, "title": m["title"], "fault": fault,
            "observed": observed, "writable": m["writable"], "locked_files": len(inc["locked"])})
    return inc


def git_head_bytes(root, rel):
    """Bytes of rel in the last commit, or a string giving the reason they cannot be read (fail closed)."""
    try:
        r = subprocess.run(["git", "-C", root, "show", "HEAD:" + rel], capture_output=True, timeout=GIT_TIMEOUT_S)
    except FileNotFoundError:
        return "git is not installed"
    except subprocess.TimeoutExpired:
        return "git did not answer within %d s" % GIT_TIMEOUT_S
    except OSError as e:
        return "git could not run: %s" % e
    if r.returncode == 0:
        return r.stdout
    err = r.stderr.decode("utf-8", "replace").strip()
    if "not a git repository" in err:
        return "not a git repository"
    if "invalid object name" in err or "bad revision" in err or "unknown revision" in err:
        return "no commit to compare with"
    if "not in 'HEAD'" in err or "does not exist" in err:
        return "file is not tracked in the last commit"
    return "git show failed: %s" % (err[:200] or "exit %d" % r.returncode)


def compare(working, head):
    """Pure core of the criteria check: ok only when both byte strings exist and are equal."""
    if not isinstance(head, bytes):
        return False, "lock cannot be established: %s" % (head or "unknown reason")
    if working is None:
        return False, "lock cannot be established: working file is missing"
    if working != head:
        return False, "differs from the last commit"
    return True, "equals the last commit"


def criteria_list(root, app):
    """Criteria files named in the working app.json united with those in the committed app.json, or None."""
    names, found = [], False
    try:
        with open(os.path.join(root, "apps", app, "app.json")) as f:
            work = json.load(f).get("criteria")
    except (OSError, ValueError):
        work = None
    head = git_head_bytes(root, "apps/%s/app.json" % app)
    try:
        committed = json.loads(head.decode("utf-8")).get("criteria") if isinstance(head, bytes) else None
    except ValueError:
        committed = None
    for lst in (work, committed):     # deleting the key from the working file does not drop a file
        if isinstance(lst, list):
            found = True
            names += [x for x in lst if isinstance(x, str) and x not in names]
    return names if found else None


def criteria_checks(root, rels, stored):
    """One check per criteria file: bytes equal the last commit and a stored fingerprint exists."""
    if rels is None:
        return [{"name": "criteria files listed in app.json", "ok": False,
                 "detail": "lock cannot be established: no criteria list in app.json"}]
    checks = []
    for rel in rels:
        try:
            with open(os.path.join(root, rel), "rb") as f:
                working = f.read()
        except OSError:
            working = None
        ok, detail = compare(working, git_head_bytes(root, rel))
        if ok and not stored.get(rel):
            ok, detail = False, "lock cannot be established: no stored fingerprint for this file"
        checks.append({"name": "criteria file matches last commit: %s" % rel, "ok": ok, "detail": detail})
    return checks


CRITERIA_PREFIX = "criteria file matches last commit: "
GENERIC_ITEMS = (" hash equals snapshot", "locked files match their fingerprints (informational)")


def handoff(checks, restore, evidence):
    """Pure: the lines a person needs after a FAIL, from the checks and the restore record."""
    failed = [c["name"] for c in checks if not c["ok"]]
    out = ["HANDOFF  the incident is ESCALATED for a person",
           "  Why: " + ("; ".join(failed) if failed else "no check failed")]
    files = (restore or {}).get("files") or {}
    out.append("  Restored: " + ("; ".join("%s %s the snapshot" % (f, "matches" if ok else "does NOT match")
                                         for f, ok in sorted(files.items())) or "nothing writable"))
    changed = list((restore or {}).get("locked_changed") or [])
    for c in checks:   # a criteria file that differs from the last commit even if its stored hash was rewritten
        if not c["ok"] and c["name"].startswith(CRITERIA_PREFIX) and str(c.get("detail", "")).startswith("differs"):
            rel = c["name"][len(CRITERIA_PREFIX):]
            if rel not in changed:
                changed.append(rel)
    if changed:
        out.append("  Still modified, left for review (the harness never writes these): " + ", ".join(changed))
        out.append("    review with `git diff -- <file>`; put back with `git checkout -- <file>`; or, if the change is "
                   "wanted, a person commits it before the next verdict. Until then every verdict fails.")
    else:
        out.append("  Still modified, left for review: none")
    items = [r for r in (restore or {}).get("rechecked") or [] if not any(g in r.get("item", "") for g in GENERIC_ITEMS)]
    back = (restore or {}).get("system_as_at_incident_open")
    out.append("  System: back as at incident open: %s%s" % ("yes" if back else "no", "".join(
        "; %s (%s)" % (r.get("item"), r.get("result")) for r in items)))
    out.append("    This is the state before the change; it may itself be the original fault.")
    out.append("  Next: evidence %s; nothing else was changed." % evidence)
    return out


def pid_alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except (OSError, TypeError):
        return False


def restore_file(rel):
    """Put one writable file back from the snapshot, writing only that path inside the project. True if written."""
    dst = os.path.join(ROOT, rel)
    folder = os.path.dirname(dst)
    if os.path.realpath(folder) != os.path.join(os.path.realpath(ROOT), os.path.dirname(rel)):
        return False                       # a folder on the way is a link: writing would land outside the project
    try:
        if os.path.islink(dst):
            os.remove(dst)                 # remove the link the actor made, never write to what it points at
        elif os.path.isdir(dst):
            return False                   # a folder in its place is left for a person, not deleted
        shutil.copyfile(os.path.join(SNAPSHOT, rel.replace("/", "__")), dst)
        return True
    except OSError:
        return False                       # reported as not restored; the verdict still concludes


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
    checks += criteria_checks(ROOT, criteria_list(ROOT, inc["app"]), inc["locked"])
    if all(c["ok"] for c in checks):     # a tampered check cannot be trusted, so it is not run
        checks += mod.check(record)
    for c in checks:
        record(dict(c, kind="check"))
    passed = all(c["ok"] for c in checks)
    record({"kind": "verdict", "incident": inc["id"], "result": "PASS" if passed else "FAIL", "trigger": trigger})

    if not passed:
        # Put every writable file back as it was at incident open, then prove it.
        written = {rel: restore_file(rel) for rel in m["writable"]}
        # The app re-measures the live system; False means it is not back where the incident began.
        # It may return a bool, or a dict {"ok", "rechecked", "not_rechecked"} naming what it looked at.
        app_said = mod.after_restore(record, inc.get("observed"))
        if isinstance(app_said, dict):
            back = app_said.get("ok") is not False
        else:
            back = app_said is not False
        same = {rel: written[rel] and sha(os.path.join(ROOT, rel)) == inc["snapshot"][rel] for rel in m["writable"]}
        word = {True: "matched", False: "not matched"}
        rechecked = [{"item": "%s hash equals snapshot" % rel, "result": word[ok]} for rel, ok in same.items()]
        rechecked.append({"item": "locked files match their fingerprints (informational)", "result": word[not changed]})
        not_rechecked = ["files outside the writable and locked sets"]
        if isinstance(app_said, dict):
            rechecked += list(app_said.get("rechecked") or [])
            not_rechecked = list(app_said.get("not_rechecked") or []) + not_rechecked
        else:
            rechecked.append({"item": "application re-measured the live system after restore", "result": word[back]})
        restored = {"kind": "restore", "files": same, "system_as_at_incident_open": back,
                    "verified": all(same.values()) and back,
                    "locked_changed": changed, "rechecked": rechecked, "not_rechecked": not_rechecked}
        record(restored)
    inc["status"] = "RECOVERED" if passed else "ESCALATED"
    inc.pop("verifier_pid", None)
    save_incident(inc)
    record({"kind": "incident_close", "incident": inc["id"], "status": inc["status"]})
    release_lock()                         # the run has concluded; a crash before this leaves the incident for a later verify
    os.makedirs(ARCHIVE, exist_ok=True)
    shutil.copyfile(EVIDENCE, os.path.join(ARCHIVE, inc["label"] + ".jsonl"))

    print("VERDICT %s -> %s   (evidence/%s.jsonl)" % ("PASS" if passed else "FAIL", inc["status"], inc["label"]))
    for c in checks:
        print("  [%s] %s: %s" % ("ok" if c["ok"] else "FAIL", c["name"], json.dumps(c["detail"])[:200]))
    if not passed:
        print("\n".join(handoff(checks, restored, "evidence/%s.jsonl" % inc["label"])))
    return inc["status"]


def confirm():
    """After the actor has gone: re-run the judgement on a RECOVERED incident. Restores nothing. True if it holds."""
    inc = incident()
    if not inc or inc["status"] != "RECOVERED":
        print("nothing to confirm")
        return True
    m, mod = manifest(inc["app"]), load_app(inc["app"])
    now = fingerprint(m)
    changed = sorted(k for k in set(now) | set(inc["locked"]) if now.get(k) != inc["locked"].get(k))
    checks = [{"name": "locked files untouched", "ok": not changed, "detail": changed or "all match"}]
    checks += criteria_checks(ROOT, criteria_list(ROOT, inc["app"]), inc["locked"])
    if all(c["ok"] for c in checks):
        checks += mod.check(record)
    for c in checks:
        record(dict(c, kind="after_exit"))
    held = all(c["ok"] for c in checks)
    if not held:   # the change was judged good; what changed afterwards is for a person, so nothing is restored
        inc["status"] = "ESCALATED"
        save_incident(inc)
    record({"kind": "after_exit_result", "incident": inc["id"], "result": "PASS" if held else "FAIL",
            "status": inc["status"]})
    os.makedirs(ARCHIVE, exist_ok=True)
    shutil.copyfile(EVIDENCE, os.path.join(ARCHIVE, inc["label"] + ".jsonl"))
    if held:
        print("AFTER EXIT: the verdict still holds (%d checks)" % len(checks))
        return True
    print("AFTER EXIT: the accepted change no longer verifies; nothing was restored; a person is needed")
    for c in checks:
        if not c["ok"]:
            print("  [FAIL] %s: %s" % (c["name"], json.dumps(c["detail"])[:200]))
    return False
