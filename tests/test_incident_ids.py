# Tests for incident id uniqueness: two incidents opened in the same second must not share an id.
# Temporary directory, core paths patched as in tests/test_evidence_labels.py; no process, no port,
# nothing written in the repository. Run: /usr/bin/python3 -m unittest tests.test_incident_ids -v
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "skeleton"))
import core  # noqa: E402

PATHS = ("ROOT", "STATE", "EVIDENCE", "INCIDENT", "SNAPSHOT", "ARCHIVE")
STUB = "def inject(fault, emit):\n    return {}\n\ndef check(emit):\n    return []\n\ndef after_restore(emit, observed):\n    return True\n"


class IncidentIds(unittest.TestCase):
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
        with open(os.path.join(app, "app.json"), "w") as f:
            json.dump({"title": "stub", "writable": ["apps/stub/w.json"], "locked": ["apps/stub"]}, f)
        with open(os.path.join(app, "app.py"), "w") as f:
            f.write(STUB)
        with open(os.path.join(app, "w.json"), "w") as f:
            f.write("{}\n")
        self.stamp = "20261120-000002"
        p = mock.patch.object(core.time, "strftime", side_effect=lambda fmt: self.stamp if fmt == "%Y%m%d-%H%M%S" else "T")
        p.start()
        self.addCleanup(p.stop)

    def run_one(self, label=None):
        """open an incident and close it the way verify does: archive the evidence under its label."""
        with redirect_stdout(StringIO()):
            inc = core.open_incident("stub", None, label)
        os.makedirs(core.ARCHIVE, exist_ok=True)
        shutil.copyfile(core.EVIDENCE, os.path.join(core.ARCHIVE, inc["label"] + ".jsonl"))
        return inc

    def ids_in(self, label):
        with open(os.path.join(core.ARCHIVE, label + ".jsonl")) as f:
            return {json.loads(l)["incident"] for l in f if '"incident"' in l}

    def test_same_second_gets_different_ids(self):
        a, b, c = self.run_one(), self.run_one(), self.run_one()
        self.assertEqual(a["id"], "stub-20261120-000002")
        self.assertEqual(b["id"], "stub-20261120-000002-2")
        self.assertEqual(c["id"], "stub-20261120-000002-3")
        self.assertEqual(len({a["label"], b["label"], c["label"]}), 3)

    def test_each_evidence_file_carries_exactly_its_own_id(self):
        runs = [self.run_one() for _ in range(3)]
        for r in runs:
            self.assertEqual(self.ids_in(r["label"]), {r["id"]})

    def test_explicit_label_reused_still_gets_unique_id(self):
        a, b = self.run_one("demo-x"), self.run_one("demo-x")
        self.assertEqual((a["label"], b["label"]), ("demo-x", "demo-x"))
        self.assertNotEqual(a["id"], b["id"])
        self.assertEqual(self.ids_in("demo-x"), {b["id"]})

    def test_different_seconds_keep_todays_format(self):
        a = self.run_one()
        self.stamp = "20261120-000003"
        b = self.run_one()
        self.assertEqual((a["id"], b["id"]), ("stub-20261120-000002", "stub-20261120-000003"))

    def test_open_unarchived_incident_id_is_not_reused(self):
        with redirect_stdout(StringIO()):
            a = core.open_incident("stub", None)   # left open, nothing archived
            b = core.open_incident("stub", None)
        self.assertNotEqual(a["id"], b["id"])

    def test_existing_evidence_is_not_modified(self):
        os.makedirs(core.ARCHIVE)
        path = os.path.join(core.ARCHIVE, "old.jsonl")
        with open(path, "w") as f:
            f.write('{"kind": "incident_open", "incident": "stub-20261120-000002"}\n')
        def read():
            with open(path) as f:
                return f.read()
        before = read()
        inc = self.run_one()
        self.assertEqual(inc["id"], "stub-20261120-000002-2")
        self.assertEqual(read(), before)


if __name__ == "__main__":
    unittest.main()
