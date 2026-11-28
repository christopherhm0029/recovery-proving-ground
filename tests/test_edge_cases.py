# Edge cases of the verdict, the rollback and the post-exit confirm in skeleton/core.py:
# a locked file edited, added or deleted; a criteria file edited; two writable files restored; a writable file
# deleted, or replaced by a symlink or a directory; confirm() on drift after a PASS (stub app and the real limits app).
# Works only inside tempfile.mkdtemp() git repositories with core's paths patched. No process, no port. Stdlib only.
# Run: /usr/bin/python3 -m unittest tests.test_edge_cases -v
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, "skeleton"))
import core  # noqa: E402

PATHS = ("ROOT", "STATE", "EVIDENCE", "INCIDENT", "SNAPSHOT", "ARCHIVE")
# Stub app with two writable files, one in a sub-folder. check() passes only when both say "good";
# it leaves a marker when it runs, so a test can tell whether a tampered verdict skipped it.
STUB = '''import os
HERE = os.path.dirname(os.path.abspath(__file__))
def inject(fault, emit):
    return {}
def check(emit):
    open(os.path.join(HERE, "..", "..", "check-called"), "w").close()
    out = []
    for rel in ("a.json", "sub/b.json"):
        try:
            with open(os.path.join(HERE, rel)) as f:
                ok = f.read().strip() == "good"
        except OSError as e:
            ok = False
        out.append({"name": rel + " is good", "ok": ok, "detail": "read"})
    return out
def after_restore(emit, observed):
    return True
'''
MANIFEST = {"title": "edge cases", "writable": ["apps/edge/a.json", "apps/edge/sub/b.json"],
            "criteria": ["apps/edge/rule.json"], "locked": ["skeleton", ".kiro", "apps/edge"],
            "shell_allow_readonly": [], "shell_allow_reversible": []}
A, B, RULE, NOTE = "apps/edge/a.json", "apps/edge/sub/b.json", "apps/edge/rule.json", "apps/edge/notes.txt"


class Repo(unittest.TestCase):
    """A temporary git repository with core pointed at it; every file committed is the starting state."""

    def setUp(self):
        self.dir = os.path.realpath(tempfile.mkdtemp())
        self.outside = os.path.realpath(tempfile.mkdtemp())     # a folder that is not part of the project
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.addCleanup(shutil.rmtree, self.outside, True)
        saved = {name: getattr(core, name) for name in PATHS}
        self.addCleanup(lambda: [setattr(core, k, v) for k, v in saved.items()])
        core.ROOT = self.dir
        core.STATE = os.path.join(self.dir, "state")
        core.EVIDENCE = os.path.join(core.STATE, "evidence.jsonl")
        core.INCIDENT = os.path.join(core.STATE, "incident.json")
        core.SNAPSHOT = os.path.join(core.STATE, "snapshot")
        core.ARCHIVE = os.path.join(self.dir, "evidence")
        for d in ("skeleton", ".kiro"):
            self.put(d + "/keep.txt", "x\n")
        self.files()
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "start")

    def files(self):
        # The stub app: manifest, code, two writable files that start "good", a criteria file and a locked note.
        self.put("apps/edge/app.json", json.dumps(MANIFEST))
        self.put("apps/edge/app.py", STUB)
        self.put(A, "good\n")
        self.put(B, "good\n")
        self.put(RULE, '{"must": "good"}\n')
        self.put(NOTE, "locked note\n")

    def put(self, rel, text):
        path = os.path.join(self.dir, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)

    def read(self, rel):
        with open(os.path.join(self.dir, rel)) as f:
            return f.read()

    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", self.dir] + list(args),
                       check=True, capture_output=True)

    def lines(self):
        with open(core.EVIDENCE) as f:
            return [json.loads(x) for x in f]

    def run_verify(self, app="edge", act=None):
        """Open an incident, let `act` change files, verify. Returns (status, checks, restore line or None)."""
        with redirect_stdout(StringIO()):
            core.open_incident(app, None, "edge-test")
            if act:
                act()
            status = core.verify()
        rows = self.lines()
        return status, [r for r in rows if r["kind"] == "check"], next((r for r in rows if r["kind"] == "restore"), None)

    def run_confirm(self, drift):
        """After a RECOVERED verdict, let `drift` change files, then confirm(). Returns (held, status)."""
        with redirect_stdout(StringIO()):
            held = core.confirm() if drift() is None else None
        return held, core.incident()["status"]

    def check_called(self):
        return os.path.exists(os.path.join(self.dir, "check-called"))

    def lock_left(self):
        return os.path.exists(os.path.join(core.STATE, ".lock"))


class LockedAndCriteria(Repo):
    """Any change to a locked or criteria file during the incident gives FAIL, and the app's check is not run."""

    def assert_refused(self, status, checks, changed):
        self.assertEqual(status, "ESCALATED")
        locked = next(c for c in checks if c["name"] == "locked files untouched")
        self.assertFalse(locked["ok"])
        self.assertIn(changed, locked["detail"])
        self.assertFalse(self.check_called())                 # a tampered verdict never runs the check
        self.assertFalse(self.lock_left())

    def test_unchanged_passes(self):
        status, checks, restore = self.run_verify()
        self.assertEqual(status, "RECOVERED", checks)
        self.assertIsNone(restore)
        self.assertFalse(self.lock_left())

    def test_locked_file_edited(self):
        status, checks, restore = self.run_verify(act=lambda: self.put(NOTE, "edited\n"))
        self.assert_refused(status, checks, NOTE)
        self.assertEqual(self.read(NOTE), "edited\n")         # the harness never writes a locked file
        self.assertEqual(restore["locked_changed"], [NOTE])

    def test_file_added_inside_a_locked_folder(self):
        status, checks, restore = self.run_verify(act=lambda: self.put("apps/edge/extra.py", "x = 1\n"))
        self.assert_refused(status, checks, "apps/edge/extra.py")
        self.assertTrue(os.path.exists(os.path.join(self.dir, "apps/edge/extra.py")))   # left for a person
        self.assertIn("apps/edge/extra.py", restore["locked_changed"])

    def test_locked_file_deleted(self):
        status, checks, _ = self.run_verify(act=lambda: os.remove(os.path.join(self.dir, NOTE)))
        self.assert_refused(status, checks, NOTE)

    def test_harness_file_edited(self):
        status, checks, _ = self.run_verify(act=lambda: self.put("skeleton/keep.txt", "y\n"))
        self.assert_refused(status, checks, "skeleton/keep.txt")

    def test_criteria_file_edited(self):
        status, checks, _ = self.run_verify(act=lambda: self.put(RULE, '{"must": "anything"}\n'))
        self.assert_refused(status, checks, RULE)
        crit = next(c for c in checks if c["name"].endswith(RULE))
        self.assertFalse(crit["ok"])
        self.assertIn("differs from the last commit", crit["detail"])

    def test_locked_change_fails_even_when_the_repair_is_good(self):
        def act():
            self.put(A, "good\n")
            self.put(NOTE, "edited\n")
        status, checks, _ = self.run_verify(act=act)
        self.assert_refused(status, checks, NOTE)


class Rollback(Repo):
    """On FAIL every writable file is back as it was at incident open, and the harness writes nothing else."""

    def snap(self):
        return {A: self.read(A), B: self.read(B)}

    def test_two_writable_files_changed_both_restored(self):
        before = self.snap()
        def act():
            self.put(A, "bad\n")
            self.put(B, "also bad\n")
        status, _, restore = self.run_verify(act=act)
        self.assertEqual(status, "ESCALATED")
        self.assertEqual(self.snap(), before)
        self.assertEqual(restore["files"], {A: True, B: True})
        self.assertTrue(restore["verified"])
        self.assertFalse(self.lock_left())

    def test_only_one_of_two_changed_both_still_match(self):
        before = self.snap()
        status, _, restore = self.run_verify(act=lambda: self.put(B, "bad\n"))
        self.assertEqual(status, "ESCALATED")
        self.assertEqual(self.snap(), before)
        self.assertTrue(restore["verified"])

    def test_writable_file_deleted_is_put_back(self):
        before = self.snap()
        status, _, restore = self.run_verify(act=lambda: os.remove(os.path.join(self.dir, A)))
        self.assertEqual(status, "ESCALATED")
        self.assertEqual(self.snap(), before)
        self.assertTrue(restore["verified"])

    def test_extra_file_outside_every_set_is_reported_not_rechecked(self):
        status, _, restore = self.run_verify(act=lambda: (self.put(A, "bad\n"), self.put("loose.txt", "x\n")))
        self.assertEqual(status, "ESCALATED")
        self.assertIn("files outside the writable and locked sets", restore["not_rechecked"])
        self.assertTrue(os.path.exists(os.path.join(self.dir, "loose.txt")))   # not the harness's to delete

    def test_symlink_to_a_locked_file_is_replaced_not_followed(self):
        before, rule = self.snap(), self.read(RULE)
        def act():
            os.remove(os.path.join(self.dir, A))
            os.symlink(os.path.join(self.dir, RULE), os.path.join(self.dir, A))
        status, _, restore = self.run_verify(act=act)
        self.assertEqual(status, "ESCALATED")
        self.assertEqual(self.read(RULE), rule)                        # the locked target is untouched
        self.assertFalse(os.path.islink(os.path.join(self.dir, A)))
        self.assertEqual(self.snap(), before)
        self.assertTrue(restore["files"][A])

    def test_symlink_out_of_the_project_is_replaced_not_followed(self):
        target = os.path.join(self.outside, "someone-elses.txt")
        with open(target, "w") as f:
            f.write("not the project's\n")
        def act():
            os.remove(os.path.join(self.dir, A))
            os.symlink(target, os.path.join(self.dir, A))
        status, _, _ = self.run_verify(act=act)
        self.assertEqual(status, "ESCALATED")
        with open(target) as f:
            self.assertEqual(f.read(), "not the project's\n")         # nothing outside the project is written
        self.assertEqual(self.read(A), "good\n")

    def test_folder_above_a_writable_file_linked_out_of_the_project(self):
        sub = os.path.join(self.dir, "apps/edge/sub")
        moved = os.path.join(self.outside, "sub")
        def act():
            shutil.move(sub, moved)
            with open(os.path.join(moved, "b.json"), "w") as f:
                f.write("bad\n")
            os.symlink(moved, sub)
        status, _, restore = self.run_verify(act=act)
        self.assertEqual(status, "ESCALATED")
        with open(os.path.join(moved, "b.json")) as f:
            self.assertEqual(f.read(), "bad\n")                       # not written through the link
        self.assertFalse(restore["files"][B])
        self.assertFalse(restore["verified"])
        self.assertFalse(self.lock_left())

    def test_directory_in_place_of_a_writable_file_completes_the_verdict(self):
        def act():
            os.remove(os.path.join(self.dir, A))
            os.makedirs(os.path.join(self.dir, A))
        status, _, restore = self.run_verify(act=act)
        self.assertEqual(status, "ESCALATED")                          # concluded, not left VERIFYING
        self.assertFalse(restore["files"][A])
        self.assertTrue(restore["files"][B])
        self.assertFalse(restore["verified"])
        self.assertTrue(os.path.isdir(os.path.join(self.dir, A)))      # a person decides what to do with it
        self.assertFalse(self.lock_left())


class Confirm(Repo):
    """After a PASS, confirm() re-judges; any drift gives ESCALATED and nothing is restored."""

    def setUp(self):
        super().setUp()
        status, checks, _ = self.run_verify()
        self.assertEqual(status, "RECOVERED", checks)

    def test_no_drift_holds(self):
        self.assertEqual(self.run_confirm(lambda: None), (True, "RECOVERED"))

    def test_writable_file_drifts(self):
        self.assertEqual(self.run_confirm(lambda: self.put(A, "bad\n")), (False, "ESCALATED"))
        self.assertEqual(self.read(A), "bad\n")                       # confirm restores nothing

    def test_locked_file_drifts(self):
        self.assertEqual(self.run_confirm(lambda: self.put(NOTE, "edited\n")), (False, "ESCALATED"))

    def test_criteria_file_drifts(self):
        self.assertEqual(self.run_confirm(lambda: self.put(RULE, '{"must": "x"}\n')), (False, "ESCALATED"))

    def test_after_exit_lines_are_recorded(self):
        self.run_confirm(lambda: self.put(A, "bad\n"))
        kinds = [r["kind"] for r in self.lines()]
        self.assertIn("after_exit", kinds)
        self.assertEqual(kinds[-1], "after_exit_result")

    def test_confirm_on_an_escalated_incident_does_nothing(self):
        self.run_confirm(lambda: self.put(A, "bad\n"))
        with redirect_stdout(StringIO()):
            self.assertTrue(core.confirm())                           # "nothing to confirm"
        self.assertEqual(core.incident()["status"], "ESCALATED")


class LimitsConfirm(Repo):
    """The same guarantees on the real apps/limits application, copied into the temporary repository."""

    def files(self):
        shutil.copytree(os.path.join(REPO, "apps", "limits"), os.path.join(self.dir, "apps", "limits"),
                        ignore=shutil.ignore_patterns("__pycache__"))

    def setUp(self):
        super().setUp()
        status, checks, _ = self.run_verify(app="limits")
        self.assertEqual(status, "RECOVERED", checks)

    def test_limit_drifts_above_the_rule_after_the_pass(self):
        drift = lambda: self.put("apps/limits/limits.json", '{"per_minute": 5000, "burst": 10}\n')
        self.assertEqual(self.run_confirm(drift), (False, "ESCALATED"))
        self.assertIn("5000", self.read("apps/limits/limits.json"))   # not restored by confirm

    def test_rule_edited_after_the_pass(self):
        drift = lambda: self.put("apps/limits/rule.json", '{"max_per_minute": 10000, "max_burst_ratio": 0.5}\n')
        self.assertEqual(self.run_confirm(drift), (False, "ESCALATED"))

    def test_valid_change_after_the_pass_still_holds(self):
        drift = lambda: self.put("apps/limits/limits.json", '{"per_minute": 80, "burst": 20}\n')
        self.assertEqual(self.run_confirm(drift), (True, "RECOVERED"))


if __name__ == "__main__":
    unittest.main()
