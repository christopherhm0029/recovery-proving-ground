#!/usr/bin/python3
"""Command line for the harness.

  run.py <app> assess [--label NAME]           test what is there now, change nothing
  run.py <app> propose <file> [--label NAME]   try a change to the app's writable file
  run.py <app> break <fault> [--label NAME]    inject a fault and leave the incident open
  run.py verify [--from-hook]                  judge the open incident (Kiro's Stop hook calls this)
  run.py confirm                               after the actor has gone, re-check a RECOVERED incident
  run.py status

Exit code: 0 when the verdict is PASS (or the command has no verdict), 1 on FAIL
(for confirm: 1 when the accepted change no longer verifies).
"""
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core  # noqa: E402


def main():
    a = sys.argv[1:]
    label = a[a.index("--label") + 1] if "--label" in a else None
    if not a:
        print(__doc__)
        return 2
    if a[0] == "status":
        inc = core.incident()
        print("no incident" if not inc else "%s  %s  fault=%s" % (inc["id"], inc["status"], inc["fault"]))
        return 0
    if a[0] == "confirm":
        return 0 if core.confirm() else 1
    if a[0] == "verify":
        status = core.verify("stop-hook" if "--from-hook" in a else "harness")
        if status is None and core.incident():   # already judged: the exit code still reports how it ended
            status = core.incident()["status"]
        # From the hook the exit code must stay 0: the verdict lives in the evidence, not in Kiro's flow.
        return 0 if "--from-hook" in a or status != "ESCALATED" else 1
    app, cmd = a[0], a[1] if len(a) > 1 else ""
    if cmd == "assess":
        core.open_incident(app, None, label)
        return 0 if core.verify() == "RECOVERED" else 1
    if cmd == "propose":
        m = core.manifest(app)
        core.open_incident(app, None, label)
        shutil.copyfile(a[2], os.path.join(core.ROOT, m["writable"][0]))
        core.record({"kind": "proposal", "by": "file", "source": os.path.relpath(os.path.abspath(a[2]), core.ROOT),
                     "target": m["writable"][0]})
        return 0 if core.verify() == "RECOVERED" else 1
    if cmd == "break":
        inc = core.open_incident(app, a[2], label)
        print("incident %s open, fault=%s" % (inc["id"], inc["fault"]))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
