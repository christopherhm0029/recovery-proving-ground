# Tests for the locked apps/pool/standby_requirements.json (task 11): its shape, that its scenarios equal the sweep's,
# and that its thresholds, applied to the MEASURED sweep values in evidence/, give the intended verdict per strategy.
# No pool process and no fixed port: run_scenario is replaced by the recorded scenario_end line. Stdlib only.
# (A new file because tests/test_standby.py is at the 649-line limit.) Run: /usr/bin/python3 -m unittest tests.test_standby_requirements -v
import glob
import importlib.util
import json
import os
import re
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REQ = os.path.join(REPO, "apps", "pool", "standby_requirements.json")


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_pool_app():
    spec = importlib.util.spec_from_file_location("pool_app_for_requirements", os.path.join(REPO, "apps", "pool", "app.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class StandbyRequirements(unittest.TestCase):
    def setUp(self):
        self.req = load(REQ)

    def test_scenarios_equal_the_sweep_scenarios(self):
        self.assertEqual(self.req["scenarios"], load(os.path.join(REPO, "apps", "pool", "sweep_scenarios.json"))["scenarios"])

    def test_thresholds_are_in_range(self):
        pct, secs, nodes = self.req["min_ok_pct"], self.req["max_standby_node_seconds"], self.req["min_nodes_in_service"]
        self.assertTrue(isinstance(pct, (int, float)) and not isinstance(pct, bool) and 0 <= pct <= 100)
        self.assertEqual(round(pct, 2), pct)                                    # at most two decimal places
        self.assertTrue(type(secs) is int and 0 <= secs <= 86400000)
        self.assertTrue(type(nodes) is int and 1 <= nodes <= 4)

    def test_owner_values_as_frozen(self):
        self.assertEqual((self.req["min_ok_pct"], self.req["max_standby_node_seconds"], self.req["min_nodes_in_service"]),
                         (85.0, 18, 3))

    def test_it_is_a_listed_criteria_file_and_labelled_not_held_out(self):
        self.assertIn("apps/pool/standby_requirements.json", load(os.path.join(REPO, "apps", "pool", "app.json"))["criteria"])
        self.assertIn("not held-out", self.req["about"])

    def test_existing_scenarios_file_is_not_changed_by_this_one(self):
        ids = [s["id"] for s in load(os.path.join(REPO, "apps", "pool", "requirements.json"))["scenarios"]]
        self.assertEqual(ids, ["A", "B"])                                       # C and D live only in the standby file


class StandbyThresholdsOnMeasuredSweep(unittest.TestCase):
    """The frozen thresholds against what the sweep measured: which strategies pass, and which check says why."""

    @classmethod
    def setUpClass(cls):
        cls.app, cls.req, cls.runs = load_pool_app(), load(REQ), {}
        for f in sorted(glob.glob(os.path.join(REPO, "evidence", "standby-sweep-v1-*.jsonl"))):
            m = re.search(r"v1-(\w+)-([CD])-r(\d)\.jsonl$", f)
            with open(f, encoding="utf-8") as fh:
                end = next(json.loads(x) for x in fh if '"scenario_end"' in x)
            cls.runs[(m.group(1), m.group(2), int(m.group(3)))] = end

    def verdict(self, strategy, repeat):
        def run(policy, sc, emit):
            end = self.runs[(strategy, sc["id"], repeat)]
            emit(end)
            return end
        with mock.patch.object(self.app.pool, "run_scenario", run):
            return self.app.standby_checks({"standby": strategy}, self.req, lambda e: None)

    def failed(self, strategy, repeat):
        return [c["name"] for c in self.verdict(strategy, repeat) if not c["ok"]]

    def test_the_sweep_files_are_all_there(self):
        self.assertEqual(len(self.runs), 24)

    def test_prepared_passes_in_every_repeat(self):
        for r in (1, 2, 3):
            self.assertEqual(self.failed("prepared", r), [], r)

    def test_none_and_reactive_fail_on_scenario_c_availability(self):
        for s in ("none", "reactive"):
            for r in (1, 2, 3):
                self.assertEqual(self.failed(s, r), ["C: availability at least 85.0%"], (s, r))

    def test_always_on_fails_on_cost_in_both_scenarios(self):
        for r in (1, 2, 3):
            self.assertEqual(self.failed("always_on", r),
                             ["C: standby node-seconds within budget", "D: standby node-seconds within budget"], r)

    def test_the_cost_failure_carries_the_numbers(self):
        c = [x for x in self.verdict("always_on", 1) if x["name"].startswith("C: standby")][0]
        self.assertEqual(c["detail"], {"standby_node_seconds": 23.26, "budget_s": 18})

    def test_min_nodes_threshold_does_not_separate_strategies(self):
        for s in ("none", "reactive", "prepared", "always_on"):
            self.assertTrue(all(c["ok"] for c in self.verdict(s, 1) if "node(s) always in service" in c["name"]), s)


if __name__ == "__main__":
    unittest.main()
