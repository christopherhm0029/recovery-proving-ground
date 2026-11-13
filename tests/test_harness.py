"""Tests for the parts that must hold whatever is under test.

Property tests of the pool's decision function (many random situations from a
fixed seed, standard library only), the gate's rules, and the file lock.
Run: python3 -m unittest discover tests
"""
import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "skeleton"))
sys.path.insert(0, os.path.join(ROOT, "apps", "pool"))
import core  # noqa: E402
import gate  # noqa: E402
import pool  # noqa: E402

NODES = sorted(pool.NODES)


def situations(n=5000):
    """Random policies and random health histories, repeatable."""
    rnd = random.Random(20261113)
    for _ in range(n):
        policy = {"max_out": rnd.randint(0, 4), "confirm_with_request": rnd.random() < 0.5,
                  "strikes": rnd.randint(1, 4), "readmit_passes": rnd.randint(1, 4)}
        in_service = [x for x in NODES if rnd.random() < 0.7]
        fails = {x: rnd.randint(0, 5) for x in NODES}
        passes = {x: 0 if fails[x] else rnd.randint(0, 5) for x in NODES}
        work_failed = {x for x in NODES if rnd.random() < 0.4}
        yield policy, in_service, fails, passes, work_failed


class DecideProperties(unittest.TestCase):
    def test_never_more_out_than_the_cap_allows(self):
        for policy, ins, fails, passes, wf in situations():
            remove, readmit = pool.decide(policy, ins, fails, passes, wf)
            out_before = len(NODES) - len(ins)
            out_after = out_before + len(remove) - len(readmit)
            # the cap is never exceeded by a removal (a pool already past it is not pushed further)
            self.assertLessEqual(out_after, max(policy["max_out"], out_before))

    def test_only_removes_nodes_in_service_with_enough_strikes(self):
        for policy, ins, fails, passes, wf in situations():
            for n in pool.decide(policy, ins, fails, passes, wf)[0]:
                self.assertIn(n, ins)
                self.assertGreaterEqual(fails[n], policy["strikes"])

    def test_confirmation_protects_nodes_whose_real_work_is_fine(self):
        for policy, ins, fails, passes, wf in situations():
            if policy["confirm_with_request"]:
                for n in pool.decide(policy, ins, fails, passes, wf)[0]:
                    self.assertIn(n, wf)

    def test_only_readmits_removed_nodes_with_enough_passes(self):
        for policy, ins, fails, passes, wf in situations():
            for n in pool.decide(policy, ins, fails, passes, wf)[1]:
                self.assertNotIn(n, ins)
                self.assertGreaterEqual(passes[n], policy["readmit_passes"])

    def test_healthy_pool_is_left_alone(self):
        for policy, _, _, _, wf in situations(500):
            calm = {x: 0 for x in NODES}
            self.assertEqual(pool.decide(policy, list(NODES), calm, {x: 9 for x in NODES}, wf), ([], []))

    def test_policy_file_validation(self):
        good = {"max_out": 1, "confirm_with_request": True, "strikes": 2, "readmit_passes": 2}
        self.assertIsNone(pool.policy_problem(good))
        for bad in ({}, dict(good, max_out=9), dict(good, strikes=0), dict(good, confirm_with_request=1),
                    dict(good, extra=1), dict(good, max_out=True), [1]):
            self.assertIsNotNone(pool.policy_problem(bad))


class GateRules(unittest.TestCase):
    M = core.manifest("orders")

    def decision(self, tool, tin):
        return gate.classify(tool, tin, self.M)[0]

    def test_writes(self):
        self.assertEqual(self.decision("fs_write", {"path": "apps/orders/service/config.json"}), "allow")
        self.assertEqual(self.decision("str_replace", {"path": os.path.join(ROOT, "apps/orders/service/config.json")}), "allow")
        for path in ("apps/orders/expected.json", "apps/orders/data/store.json", "skeleton/core.py",
                     "state/incident.json", ".kiro/hooks/proving-ground.json", "../x", "/etc/hosts"):
            self.assertEqual(self.decision("fs_write", {"path": path}), "deny", path)
        self.assertEqual(self.decision("fs_write", {"content": "x"}), "deny")

    def test_shell(self):
        for cmd in ("apps/orders/svc.sh restart", "bash apps/orders/svc.sh status",
                    "curl -s http://localhost:8765/health", "cat state/orders-service.log", "ls -la"):
            self.assertEqual(self.decision("execute_bash", {"command": cmd}), "allow", cmd)
        for cmd in ("rm -rf apps", "apps/orders/svc.sh restart; rm x", "curl http://example.com", "cat ../x",
                    "python3 skeleton/run.py verify", "apps/orders/svc.sh stop", "echo x > apps/orders/expected.json"):
            self.assertEqual(self.decision("execute_bash", {"command": cmd}), "deny", cmd)

    def test_reads_and_unknown_tools(self):
        self.assertEqual(self.decision("read_file", {"path": "apps/orders/expected.json"}), "allow")
        self.assertEqual(self.decision("mystery_tool", {}), "deny")
        self.assertEqual(self.decision("read_file", {"path": "/etc/passwd"}), "deny")
        self.assertEqual(self.decision("execute_bash", {"command": "cat /etc/passwd"}), "deny")
        self.assertEqual(self.decision("think_write", {"path": "apps/orders/expected.json"}), "deny")
        self.assertEqual(self.decision("fs_move", {"path": "apps/orders/service/config.json",
                                                   "destination": "apps/orders/expected.json"}), "deny")

    def test_pool_allows_only_the_policy_file(self):
        m = core.manifest("pool")
        self.assertEqual(gate.classify("fs_write", {"path": "apps/pool/policy.json"}, m)[0], "allow")
        self.assertEqual(gate.classify("fs_write", {"path": "apps/pool/requirements.json"}, m)[0], "deny")
        self.assertEqual(gate.classify("execute_bash", {"command": "apps/orders/svc.sh restart"}, m)[0], "deny")


class Lock(unittest.TestCase):
    def test_acceptance_criteria_are_locked_and_writable_files_are_not(self):
        for app, criteria in (("pool", "apps/pool/requirements.json"), ("orders", "apps/orders/expected.json")):
            m = core.manifest(app)
            fp = core.fingerprint(m)
            self.assertIn(criteria, fp)
            self.assertIn("skeleton/core.py", fp)
            self.assertIn(".kiro/hooks/proving-ground.json", fp)
            for w in m["writable"]:
                self.assertNotIn(w, fp)


if __name__ == "__main__":
    unittest.main()
