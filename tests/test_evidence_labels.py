# Test for task 19: an automatic incident label never overwrites an existing evidence file; an explicit label may.
# Works only in a tempfile.mkdtemp() directory with all six core paths patched (as tests/test_integrity.py does).
# No process, no port, nothing written in the repository. Run: /usr/bin/python3 -m unittest tests.test_evidence_labels -v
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
STUB = "def inject(fault, emit):\n    return {}\n"


class EvidenceLabels(unittest.TestCase):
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
        os.makedirs(core.ARCHIVE)
        with open(os.path.join(app, "app.json"), "w") as f:
            json.dump({"title": "stub", "writable": ["apps/stub/w.json"], "locked": ["apps/stub"]}, f)
        with open(os.path.join(app, "app.py"), "w") as f:
            f.write(STUB)
        with open(os.path.join(app, "w.json"), "w") as f:
            f.write("{}\n")
        self.time = mock.patch.object(core.time, "strftime", return_value="20261119-120000")   # one second, many runs
        self.time.start()
        self.addCleanup(self.time.stop)

    def open(self, label=None):
        with redirect_stdout(StringIO()):
            return core.open_incident("stub", None, label)["label"]

    def archive(self, label):
        open(os.path.join(core.ARCHIVE, label + ".jsonl"), "w").close()

    def test_automatic_label_takes_the_next_free_name(self):
        self.assertEqual(self.open(), "stub-trial-20261119-120000")
        self.archive("stub-trial-20261119-120000")
        self.assertEqual(self.open(), "stub-trial-20261119-120000-2")
        self.archive("stub-trial-20261119-120000-2")
        self.assertEqual(self.open(), "stub-trial-20261119-120000-3")

    def test_explicit_label_is_kept_even_if_its_file_exists(self):
        self.archive("demo-x")
        self.assertEqual(self.open("demo-x"), "demo-x")


if __name__ == "__main__":
    unittest.main()
