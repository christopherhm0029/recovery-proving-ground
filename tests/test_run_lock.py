# Tests for the run lock in skeleton/core.py: a second run while one is active exits 1 with a clear message and
# leaves the active run's files untouched; a stale lock is taken over; verify (or a failed open) releases the lock.
# Works only in tempfile.mkdtemp() with the six core paths patched; no repo file is written. Stdlib, Python 3.9+.
# Run: /usr/bin/python3 -m unittest tests.test_run_lock -v
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "skeleton"))
import core  # noqa: E402

PATHS = ("ROOT", "STATE", "EVIDENCE", "INCIDENT", "SNAPSHOT", "ARCHIVE")
MESSAGE = "Another proving-ground incident is already active; wait for it to finish."
STUB = ("def inject(fault, emit):\n    if fault == 'refused':\n        raise SystemExit('refused')\n    return {}\n"
        "def check(emit):\n    return []\ndef after_restore(emit, observed):\n    return True\n")
# Runs in a separate process: patch core to the temp dir, then try to open an incident like run.py would.
CHILD = """import sys
sys.path.insert(0, {skeleton!r})
import core
d = {d!r}
core.ROOT, core.STATE = d, d + '/state'
core.EVIDENCE, core.INCIDENT = core.STATE + '/evidence.jsonl', core.STATE + '/incident.json'
core.SNAPSHOT, core.ARCHIVE = core.STATE + '/snapshot', d + '/evidence'
core.open_incident('stub', None)
"""


class RunLock(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        saved = {name: getattr(core, name) for name in PATHS}
        self.addCleanup(lambda: [setattr(core, k, v) for k, v in saved.items()])
        core.ROOT, core.STATE = self.dir, os.path.join(self.dir, "state")
        core.EVIDENCE, core.INCIDENT = os.path.join(core.STATE, "evidence.jsonl"), os.path.join(core.STATE, "incident.json")
        core.SNAPSHOT, core.ARCHIVE = os.path.join(core.STATE, "snapshot"), os.path.join(self.dir, "evidence")
        app = os.path.join(self.dir, "apps", "stub")
        os.makedirs(app)
        os.makedirs(core.STATE)
        with open(os.path.join(app, "app.json"), "w") as f:
            json.dump({"title": "stub", "writable": ["apps/stub/w.json"], "locked": ["apps/stub"]}, f)
        with open(os.path.join(app, "app.py"), "w") as f:
            f.write(STUB)
        with open(os.path.join(app, "w.json"), "w") as f:
            f.write("{}\n")

    def other_process(self, alive):
        """pid of a process that is not this one: running (alive) or already finished (not alive)."""
        code = "import time; time.sleep(60)" if alive else "pass"
        p = subprocess.Popen([sys.executable, "-c", code])
        if alive:
            self.addCleanup(lambda: (p.kill(), p.wait()))
        else:
            p.wait()
        return p.pid

    def write(self, path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)

    def active_run(self, pid, status="OPEN"):
        """Files of a run in progress held by `pid`; returns their bytes so a test can prove nothing changed."""
        self.write(core.lock_path(), str(pid))
        self.write(core.INCIDENT, json.dumps({"id": "stub-1", "app": "stub", "status": status, "label": "x"}))
        self.write(core.EVIDENCE, '{"kind": "incident_open"}\n')
        self.write(os.path.join(core.SNAPSHOT, "apps__stub__w.json"), "{}\n")
        return self.state_bytes()

    def state_bytes(self):
        out = {}
        for base, _, files in os.walk(core.STATE):
            for n in files:
                with open(os.path.join(base, n), "rb") as f:
                    out[os.path.relpath(os.path.join(base, n), core.STATE)] = f.read()
        return out

    def test_second_run_exits_1_with_message_and_leaves_the_active_run_untouched(self):
        before = self.active_run(self.other_process(alive=True))
        r = subprocess.run([sys.executable, "-"], input=CHILD.format(skeleton=os.path.join(ROOT, "skeleton"), d=self.dir),
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn(MESSAGE, r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertEqual(self.state_bytes(), before)       # lock, incident, evidence log and snapshot: byte for byte

    def test_dead_holder_with_an_open_incident_still_blocks(self):
        before = self.active_run(self.other_process(alive=False), status="OPEN")
        with self.assertRaises(SystemExit) as cm:
            core.open_incident("stub", None)
        self.assertIn(MESSAGE, str(cm.exception.code))
        self.assertEqual(self.state_bytes(), before)

    def test_stale_lock_with_no_open_incident_is_taken_over(self):
        self.active_run(self.other_process(alive=False), status="ESCALATED")
        with redirect_stdout(StringIO()):
            core.open_incident("stub", None)
        with open(core.lock_path()) as f:
            self.assertEqual(f.read(), str(os.getpid()))

    def test_verify_releases_the_lock_and_a_new_run_can_start(self):
        with redirect_stdout(StringIO()):
            core.open_incident("stub", None, "lock-test")
            self.assertTrue(os.path.exists(core.lock_path()))
            core.verify()
            self.assertFalse(os.path.exists(core.lock_path()))
            core.open_incident("stub", None, "lock-test-2")

    def test_a_failed_open_releases_the_lock(self):
        with self.assertRaises(SystemExit):
            core.open_incident("stub", "refused")
        self.assertFalse(os.path.exists(core.lock_path()))


if __name__ == "__main__":
    unittest.main()
