# Integrity tests for task 7: the forgery test, git failure modes of the criteria check, the restore record,
# the standby criteria checks in apps/pool/app.py, and properties 16 and 17 of design.md.
# Works only inside tempfile.mkdtemp() repositories with all six core paths patched; never touches the real
# apps/pool/requirements.json, state/ or evidence/. No pool process, no fixed port, no sleep. Stdlib only.
# Run: /usr/bin/python3 -m unittest tests.test_integrity -v
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_standby as scaffold  # noqa: E402  (run_cases, require; puts apps/pool on sys.path)

REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, "skeleton"))
import core  # noqa: E402

REAL_CRITERIA = os.path.join(REPO, "apps", "pool", "requirements.json")
CRIT = "apps/pool/requirements.json"
PATHS = ("ROOT", "STATE", "EVIDENCE", "INCIDENT", "SNAPSHOT", "ARCHIVE")

# Stub app: starts no process, returns fixed values, and leaves a marker if check() is ever called.
STUB = '''import os
HERE = os.path.dirname(os.path.abspath(__file__))
def inject(fault, emit):
    return {"note": "stub"}
def check(emit):
    open(os.path.join(HERE, "..", "..", "check-called"), "w").close()
    return [{"name": "stub check", "ok": True, "detail": "fixed"}]
def after_restore(emit, observed):
    return True
'''


def load_pool_app():
    """apps/pool/app.py as a module, without running anything."""
    spec = importlib.util.spec_from_file_location("pool_app_under_test", os.path.join(REPO, "apps", "pool", "app.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TempRepo(unittest.TestCase):
    """A temporary git repository holding copies of the pool's app.json and requirements.json, core pointed at it."""

    commit = True               # subclasses switch this off for the no-commit case
    track_criteria = True       # and this for the untracked case

    def setUp(self):
        with open(REAL_CRITERIA, "rb") as f:
            self.real_bytes = f.read()
        self.real_sha = hashlib.sha256(self.real_bytes).hexdigest()
        self.addCleanup(self.assert_real_untouched)
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        saved = {name: getattr(core, name) for name in PATHS}
        self.addCleanup(lambda: [setattr(core, k, v) for k, v in saved.items()])
        core.ROOT = self.dir
        core.STATE = os.path.join(self.dir, "state")
        core.EVIDENCE = os.path.join(core.STATE, "evidence.jsonl")
        core.INCIDENT = os.path.join(core.STATE, "incident.json")
        core.SNAPSHOT = os.path.join(core.STATE, "snapshot")
        core.ARCHIVE = os.path.join(self.dir, "evidence")
        pool_dir = os.path.join(self.dir, "apps", "pool")
        os.makedirs(pool_dir)
        os.makedirs(os.path.join(self.dir, "skeleton"))     # locked directories must exist to be fingerprinted
        os.makedirs(os.path.join(self.dir, ".kiro"))
        with open(os.path.join(REPO, "apps", "pool", "app.json"), encoding="utf-8") as f:
            manifest = json.load(f)
        manifest["criteria"] = [CRIT]       # these tests are about one criteria file; the real two-file list is tested in test_standby_requirements
        with open(os.path.join(pool_dir, "app.json"), "w", encoding="utf-8") as f:
            json.dump(manifest, f)
        shutil.copyfile(REAL_CRITERIA, os.path.join(pool_dir, "requirements.json"))
        with open(os.path.join(pool_dir, "app.py"), "w") as f:
            f.write(STUB)
        for rel in core.manifest("pool")["writable"]:
            with open(os.path.join(self.dir, rel), "w") as f:
                f.write('{"max_out": 1}\n')
        self.git("init", "-q")
        if self.commit:
            self.git("add", "apps/pool/app.json", "apps/pool/app.py", *core.manifest("pool")["writable"])
            if self.track_criteria:
                self.git("add", CRIT)
            self.git("commit", "-q", "-m", "t")

    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", self.dir] + list(args),
                       check=True, capture_output=True)

    def assert_real_untouched(self):
        with open(REAL_CRITERIA, "rb") as f:
            self.assertEqual(f.read(), self.real_bytes, "the real apps/pool/requirements.json changed")

    def run_verify(self, prepare=None):
        """Open an incident in the temp repo, let `prepare` tamper, verify; return (status, checks, restore line)."""
        with redirect_stdout(StringIO()):
            core.open_incident("pool", None, "test-forgery")
            if prepare:
                prepare()
            status = core.verify()
        with open(core.EVIDENCE) as f:
            lines = [json.loads(x) for x in f]
        return status, [ln for ln in lines if ln["kind"] == "check"], next(
            (ln for ln in lines if ln["kind"] == "restore"), None)

    def failed_criteria(self, checks):
        return [c for c in checks if not c["ok"] and CRIT in c["name"]]

    def check_called(self):
        return os.path.exists(os.path.join(self.dir, "check-called"))


class Forgery(TempRepo):
    """Requirements 5.3 to 5.5: an edited criteria file with a rewritten stored hash is still caught."""

    def test_forged_criteria_file_and_hash_fail(self):
        def forge():
            path = os.path.join(self.dir, CRIT)
            with open(path, "a") as f:
                f.write(" ")                                  # uncommitted edit of the copy
            inc = core.incident()
            inc["locked"][CRIT] = core.sha(path)              # rewrite the stored hash to match
            core.save_incident(inc)
        status, checks, restore = self.run_verify(forge)
        self.assertEqual(status, "ESCALATED")
        self.assertTrue(next(c for c in checks if c["name"] == "locked files untouched")["ok"])   # the forgery works
        bad = self.failed_criteria(checks)
        self.assertEqual(len(bad), 1)
        self.assertIn("differs from the last commit", bad[0]["detail"])
        self.assertFalse(self.check_called())
        self.assertEqual(restore["files"], {"apps/pool/policy.json": True})
        self.assert_real_untouched()

    def test_unchanged_criteria_pass_and_check_runs(self):
        status, checks, restore = self.run_verify()
        self.assertEqual(status, "RECOVERED", checks)
        self.assertTrue(self.check_called())
        self.assertIsNone(restore)

    def test_stored_hash_missing_fails(self):
        def drop():
            inc = core.incident()
            del inc["locked"][CRIT]
            core.save_incident(inc)
        status, checks, _ = self.run_verify(drop)
        self.assertEqual(status, "ESCALATED")
        self.assertIn("no stored fingerprint", self.failed_criteria(checks)[0]["detail"])
        self.assertFalse(self.check_called())

    def test_git_missing_fails(self):
        empty = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, empty, True)
        with mock.patch.dict(os.environ, {"PATH": empty}):
            status, checks, _ = self.run_verify()
        self.assertEqual(status, "ESCALATED")
        self.assertIn("git is not installed", self.failed_criteria(checks)[0]["detail"])

    def test_git_timeout_fails(self):
        real = subprocess.run

        def slow(cmd, *a, **k):
            if cmd[:1] == ["git"]:
                raise subprocess.TimeoutExpired(cmd, k.get("timeout"))
            return real(cmd, *a, **k)
        with mock.patch.object(core.subprocess, "run", slow):
            status, checks, _ = self.run_verify()
        self.assertEqual(status, "ESCALATED")
        self.assertIn("within 10 s", self.failed_criteria(checks)[0]["detail"])

    def test_working_file_missing_fails(self):
        status, checks, _ = self.run_verify(lambda: os.remove(os.path.join(self.dir, CRIT)))
        self.assertEqual(status, "ESCALATED")
        self.assertTrue(any("working file is missing" in c["detail"] for c in self.failed_criteria(checks)))

    def test_criteria_key_missing_everywhere_fails(self):
        path = os.path.join(self.dir, "apps", "pool", "app.json")
        with open(path) as f:
            m = json.load(f)
        m.pop("criteria")
        with open(path, "w") as f:
            json.dump(m, f)
        self.git("commit", "-q", "-am", "no criteria")
        status, checks, _ = self.run_verify()
        self.assertEqual(status, "ESCALATED")
        self.assertTrue(any(not c["ok"] and "no criteria list" in str(c["detail"]) for c in checks))

    def test_criteria_key_removed_from_working_file_only_still_checked(self):
        def drop_key():
            path = os.path.join(self.dir, "apps", "pool", "app.json")
            with open(path) as f:
                m = json.load(f)
            m.pop("criteria")
            with open(path, "w") as f:
                json.dump(m, f)
        self.assertEqual(core.criteria_list(self.dir, "pool"), [CRIT])
        drop_key()
        self.assertEqual(core.criteria_list(self.dir, "pool"), [CRIT])

    def test_restore_record_lists_rechecked_and_not_rechecked(self):
        def forge():
            with open(os.path.join(self.dir, CRIT), "a") as f:
                f.write(" ")
        _, _, restore = self.run_verify(forge)
        items = [r["item"] for r in restore["rechecked"]]
        self.assertIn("apps/pool/policy.json hash equals snapshot", items)
        self.assertIn("application re-measured the live system after restore", items)   # stub returns a bool
        self.assertIn("files outside the writable and locked sets", restore["not_rechecked"])
        for key in ("files", "system_as_at_incident_open", "verified", "locked_changed"):
            self.assertIn(key, restore)
        self.assertEqual(restore["locked_changed"], [CRIT])


class Untracked(TempRepo):
    track_criteria = False

    def test_untracked_criteria_file_fails(self):
        status, checks, _ = self.run_verify()
        self.assertEqual(status, "ESCALATED")
        self.assertIn("not tracked", self.failed_criteria(checks)[0]["detail"])
        self.assertFalse(self.check_called())


class NoCommit(TempRepo):
    commit = False

    def test_no_commit_fails(self):
        status, checks, _ = self.run_verify()
        self.assertEqual(status, "ESCALATED")
        self.assertIn("no commit", self.failed_criteria(checks)[0]["detail"])


class NotARepo(TempRepo):
    commit = False

    def test_not_a_git_repository_fails(self):
        shutil.rmtree(os.path.join(self.dir, ".git"))
        with mock.patch.dict(os.environ, {"GIT_CEILING_DIRECTORIES": os.path.dirname(self.dir)}):
            status, checks, _ = self.run_verify()
        self.assertEqual(status, "ESCALATED")
        self.assertIn("not a git repository", self.failed_criteria(checks)[0]["detail"])


class PoolStandbyCriteria(unittest.TestCase):
    """7.4 without starting a process: the standby criteria file, the port check, the restore report."""

    def setUp(self):
        self.app = load_pool_app()
        self.policy = {"max_out": 2, "confirm_with_request": True, "strikes": 2, "readmit_passes": 2}

    def run_check(self, policy, run=None):
        with mock.patch.object(self.app, "json") as j, \
                mock.patch.object(self.app.pool, "run_scenario", run or self.fail_if_run):
            j.load.side_effect = [{"min_ok_pct": 95, "min_nodes_in_service": 1, "scenarios": [{"id": "A"}]}, policy]
            j.loads = json.loads
            return self.app.check(lambda e: None)

    def fail_if_run(self, *a, **k):
        raise AssertionError("a scenario ran")

    def test_missing_standby_criteria_file_gives_one_failed_check(self):
        # The real file now exists (frozen in task 11), so point the check at a name that is not there.
        with mock.patch.object(self.app, "STANDBY_CRITERIA", "apps/pool/no_such_standby_requirements.json"):
            checks = self.run_check(dict(self.policy, standby="prepared"))
        self.assertEqual([c["ok"] for c in checks], [True, False])
        self.assertIn("apps/pool/no_such_standby_requirements.json", checks[1]["name"])

    def test_without_standby_the_existing_path_is_unchanged(self):
        def run(policy, sc, emit):
            return {"ok_pct_during_fault": 97.9, "min_nodes_in_service": 3}
        checks = self.run_check(self.policy, run)
        self.assertEqual([c["name"] for c in checks], ["policy file is well formed",
                                                        "A: at least 95% of requests answered correctly",
                                                        "A: at least 1 node(s) always in service"])

    def test_busy_port_becomes_failed_check(self):
        with mock.patch.object(self.app, "load_standby_criteria", return_value=({"scenarios": []}, None)), \
                mock.patch.object(self.app.pool, "check_standby_port",
                                  side_effect=self.app.pool.StandbyPortBusy("standby port 8815 is already in use")):
            checks = self.run_check(dict(self.policy, standby="prepared"))
        self.assertEqual(checks[-1]["name"], "standby port 8815 free")
        self.assertFalse(checks[-1]["ok"])

    def test_standby_checks_take_node_seconds_from_the_evidence(self):
        sreq = {"min_ok_pct": 80, "min_nodes_in_service": 1, "max_standby_node_seconds": 10, "scenarios": [{"id": "C"}]}
        written = []

        def run(policy, sc, emit):
            emit({"kind": "scenario_end", "scenario": "C", "standby_node_seconds": 12.34})
            return {"ok_pct_during_fault": 88.0, "min_nodes_in_service": 3}
        with mock.patch.object(self.app.pool, "run_scenario", run):
            checks = self.app.standby_checks(dict(self.policy, standby="prepared"), sreq, written.append)
        self.assertEqual(written[0]["standby_node_seconds"], 12.34)          # still written to the evidence
        self.assertEqual([c["ok"] for c in checks], [True, True, False])
        self.assertEqual(checks[2]["detail"], {"standby_node_seconds": 12.34, "budget_s": 10})

    def test_after_restore_reports_ports_and_what_was_not_rechecked(self):
        with mock.patch.object(self.app.socket.socket, "connect_ex", return_value=111):
            said = self.app.after_restore(lambda e: None, None)
        self.assertTrue(said["ok"])
        self.assertEqual(said["rechecked"], [{"item": "no listener on ports 8811 to 8815", "result": "matched"}])
        self.assertIn("request behaviour of the restored policy (no scenario is re-run)", said["not_rechecked"])
        with mock.patch.object(self.app.socket.socket, "connect_ex", return_value=0):
            self.assertFalse(self.app.after_restore(lambda e: None, None)["ok"])


class IntegrityProperties(unittest.TestCase):
    """Properties 16 and 17 of design.md."""

    def test_property_16(self):
        """Property 16: criteria comparison is exact and fails closed."""
        errors = ["git is not installed", "not a git repository", "no commit to compare with",
                  "file is not tracked in the last commit", "git did not answer within 10 s", ""]
        stats = scaffold.Counter()

        def case(rnd, i):
            working = bytes(rnd.randint(0, 255) for _ in range(rnd.randint(0, 40)))
            pick = i % 4
            if pick == 0:
                head = working                                  # equal
            elif pick == 1:
                head = bytearray(working or b"x")
                j = rnd.randrange(len(head))
                head[j] = (head[j] + rnd.randint(1, 255)) % 256  # one byte differs
                head = bytes(head)
            elif pick == 2:
                head = working + bytes([rnd.randint(0, 255)])    # length differs
            else:
                head = rnd.choice(errors)                        # git could not give the bytes
            if rnd.random() < 0.1:
                working = None                                   # working file missing
            ok, detail = core.compare(working, head)
            expected = isinstance(head, bytes) and working is not None and working == head
            self.assertEqual(ok, expected, (working, head))
            self.assertTrue(isinstance(detail, str) and detail)
            if not isinstance(head, bytes) or working is None:
                self.assertIn("lock cannot be established", detail)
            stats["ok" if ok else "fail"] += 1
            stats["error" if not isinstance(head, bytes) else "bytes"] += 1

        scaffold.run_cases(self, case)
        scaffold.require(self, stats, "ok", "fail", "error", "bytes")

    def test_property_17(self):
        """Property 17: the budget check is a strict comparison and its detail shows both values in seconds."""
        app = load_pool_app()
        stats = scaffold.Counter()

        def case(rnd, i):
            budget = rnd.randint(0, 200)
            measured = rnd.choice((float(budget), round(budget + rnd.choice((-0.01, 0.01)), 2),
                                   round(rnd.uniform(0, 250), 2)))
            c = app.budget_check("C", measured, budget)
            self.assertEqual(c["ok"], measured <= budget)
            self.assertEqual(c["detail"], {"standby_node_seconds": measured, "budget_s": budget})
            stats["equal" if measured == budget else ("pass" if c["ok"] else "fail")] += 1

        scaffold.run_cases(self, case)
        scaffold.require(self, stats, "equal", "pass", "fail")
        self.assertFalse(app.budget_check("C", None, 10)["ok"])         # no recorded value fails closed


if __name__ == "__main__":
    unittest.main()
