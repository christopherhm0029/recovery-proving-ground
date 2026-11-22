# Tests for apps/pool/pool_log_check.py (task 6): Property 21 and example tests with deliberately broken evidence.
# Also SweepScenarios (task 8.2): apps/pool/sweep_scenarios.json equals the pre-registered scenario table.
# Reuses the scaffold in test_standby.py (run_cases, SEED); stdlib only; logs are built in memory or in a temp dir.
# Run: /usr/bin/python3 -m unittest tests.test_standby_check -v
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_standby as scaffold  # noqa: E402  (also puts apps/pool on sys.path)
import pool_log_check as check  # noqa: E402


def gen_log(rnd, sid="C"):
    """A valid standby log in pool.py's shapes: 1 to 3 start/stop pairs (some failed starts), ticks with done_f/ok_f."""
    lines = [{"kind": "scenario_start", "scenario": sid, "standby_strategy": "prepared"}]
    t, fault_t, sent, ok = 0.0, 3.0, 0, 0
    pairs = rnd.randint(1, 3)
    # Times for the standby actions, inside the fault window, increasing.
    marks = sorted(round(fault_t + rnd.uniform(0.3, 15.0), 2) for _ in range(2 * pairs))
    actions = []
    for p in range(pairs):
        failed = rnd.random() < 0.25
        start = marks[2 * p]
        stop = start if failed else marks[2 * p + 1]
        actions.append({"kind": "standby_start", "scenario": sid, "t": start, "ok": not failed})
        actions.append({"kind": "standby_stop", "scenario": sid, "t": stop, "started_t": start,
                        "seconds": round(stop - start, 2), "reason": "start failed" if failed else "calm for 20 ticks"})
    cost = round(sum(a["seconds"] for a in actions if a["kind"] == "standby_stop"), 2)
    fault_written = False
    while t < 19.0:
        if not fault_written and t + 0.25 > fault_t:
            lines.append({"kind": "fault", "scenario": sid, "t": fault_t, "fault": "slow"})
            fault_written = True
        while actions and actions[0]["t"] <= t:
            lines.append(actions.pop(0))
        during = t >= fault_t
        done = rnd.randint(1, 60) if during else 0      # requests are sent every round of the fault
        good = rnd.randint(0, done)
        sent, ok = sent + done, ok + good
        lines.append({"kind": "tick", "scenario": sid, "t": round(t, 2), "in_service": ["n1", "n2", "n3", "n4"],
                      "standby": {"state": "off"}, "done_f": done, "ok_f": good})
        t += rnd.choice((0.25, 0.26, 0.27, 0.5))
    lines += actions                                      # any action left closes before scenario_end
    lines.append({"kind": "scenario_end", "scenario": sid, "standby_node_seconds": cost,
                  "ok_pct_during_fault": round(100.0 * ok / max(1, sent), 1), "sent_during_fault": sent,
                  "ok_during_fault": ok, "first_serving_after_fault_s": None})
    return lines


def legacy_log(sid="A"):
    """A log shaped like the published pre-feature pool logs: no standby fields, ticks without done_f/ok_f."""
    lines = [{"kind": "scenario_start", "scenario": sid}]
    for i in range(30):
        if i == 12:
            lines.append({"kind": "fault", "scenario": sid, "t": 3.0})
        lines.append({"kind": "tick", "scenario": sid, "t": round(i * 0.25, 2), "done": 30, "ok": 20})
    lines.append({"kind": "scenario_end", "scenario": sid, "ok_pct_during_fault": 66.0,
                  "sent_during_fault": 480, "ok_during_fault": 317})
    return lines


def without(lines, index):
    # A copy of the log with one line removed.
    return lines[:index] + lines[index + 1:]


class StandbyCheckProperties(unittest.TestCase):
    """Property 21 of design.md."""

    def test_property_21(self):
        """Property 21: the checker names what is missing (one standby_start, standby_stop or fault-window tick removed)."""
        removed = {"standby_start": 0, "standby_stop": 0, "tick": 0}

        def case(rnd, i):
            run = "gen-%d" % i
            lines = gen_log(rnd, rnd.choice(("C", "D")))
            ok, line = check.check_lines(run, lines)
            self.assertTrue(ok, line)
            kind = ("standby_start", "standby_stop", "tick")[i % 3]
            fault_t = check.standby._fault_time(lines)
            # Ticks before the fault carry no fault-window requests; their loss is not detectable, so only
            # fault-window ticks are removed (stated in the design's Property 21 test notes in KIRO.md).
            idx = [j for j, ln in enumerate(lines) if ln["kind"] == kind and (kind != "tick" or ln["t"] >= fault_t)]
            ok, line = check.check_lines(run, without(lines, rnd.choice(idx)))
            self.assertFalse(ok, line)
            self.assertIn(run, line)
            self.assertIn(kind, line)
            removed[kind] += 1

        scaffold.run_cases(self, case)
        scaffold.require(self, removed, "standby_start", "standby_stop", "tick")


class PoolLogCheck(unittest.TestCase):
    """Example tests with deliberately broken evidence."""

    def setUp(self):
        self.rnd = scaffold.random.Random(scaffold.SEED)
        self.log = gen_log(self.rnd)
        self.end = self.log[-1]

    def verdict(self, lines, run="run-x"):
        return check.check_lines(run, lines)

    def test_valid_log_passes(self):
        ok, line = self.verdict(self.log)
        self.assertTrue(ok, line)
        self.assertIn("node-seconds", line)
        self.assertIn("availability", line)

    def test_legacy_log_reports_legacy_and_passes(self):
        ok, line = self.verdict(legacy_log("A") + legacy_log("B"), "pool-naive.jsonl")
        self.assertTrue(ok, line)
        self.assertIn("legacy, not rechecked", line)

    def test_node_seconds_mismatch_names_run_and_values(self):
        self.end["standby_node_seconds"] = round(self.end["standby_node_seconds"] + 0.15, 2)
        ok, line = self.verdict(self.log, "run-cost")
        self.assertFalse(ok)
        self.assertIn("run-cost", line)
        self.assertIn("recomputed %.2f" % check.standby.node_seconds(self.log, "C"), line)
        self.assertIn("recorded %.2f" % self.end["standby_node_seconds"], line)

    def test_node_seconds_within_tolerance_passes(self):
        self.end["standby_node_seconds"] = round(self.end["standby_node_seconds"] + 0.09, 2)
        self.assertTrue(self.verdict(self.log)[0])

    def test_availability_mismatch_names_run_and_values(self):
        recorded = self.end["ok_pct_during_fault"]
        self.end["ok_pct_during_fault"] = round(recorded + 0.2 if recorded < 99 else recorded - 0.2, 1)
        ok, line = self.verdict(self.log, "run-avail")
        self.assertFalse(ok)
        self.assertIn("run-avail", line)
        self.assertIn("recomputed %.1f, recorded %s" % (recorded, self.end["ok_pct_during_fault"]), line)

    def test_stop_before_any_start_fails(self):
        i = next(j for j, ln in enumerate(self.log) if ln["kind"] == "standby_start")
        stop = dict(self.log[next(j for j, ln in enumerate(self.log) if ln["kind"] == "standby_stop")])
        ok, line = self.verdict(self.log[:i] + [stop] + self.log[i:])
        self.assertFalse(ok)
        self.assertIn("missing standby_start", line)

    def test_two_starts_one_stop_fails(self):
        i = next(j for j, ln in enumerate(self.log) if ln["kind"] == "standby_start")
        ok, line = self.verdict(self.log[:i + 1] + [dict(self.log[i])] + self.log[i + 1:])
        self.assertFalse(ok)
        self.assertIn("missing standby_stop", line)

    def test_missing_scenario_end_fails(self):
        ok, line = self.verdict(self.log[:-1])
        self.assertFalse(ok)
        self.assertIn("missing scenario_end", line)

    def test_duplicate_scenario_end_fails(self):
        ok, line = self.verdict(self.log + [dict(self.end)])
        self.assertFalse(ok)
        self.assertIn("duplicate", line)

    def test_file_order_not_t_order_passes(self):
        # As in the smoke logs: a cause written before an effect with an earlier `t` (round start time).
        i = next(j for j, ln in enumerate(self.log) if ln["kind"] == "standby_start")
        effect = {"kind": "remove", "scenario": "C", "t": round(self.log[i]["t"] - 0.01, 2), "node": "n1"}
        ok, line = self.verdict(self.log[:i + 1] + [effect] + self.log[i + 1:])
        self.assertTrue(ok, line)

    def test_reactive_without_start_and_zero_cost_passes(self):
        lines = [ln for ln in self.log if ln["kind"] not in ("standby_start", "standby_stop")]
        lines[-1] = dict(lines[-1], standby_node_seconds=0.0)
        ok, line = self.verdict(lines)
        self.assertTrue(ok, line)

    def test_standby_used_without_start_fails(self):
        lines = [ln for ln in self.log if ln["kind"] not in ("standby_start", "standby_stop")]
        lines[-1] = dict(lines[-1], standby_node_seconds=0.0)
        tick = next(j for j, ln in enumerate(lines) if ln["kind"] == "tick")
        lines[tick] = dict(lines[tick], standby={"state": "warming"})
        ok, line = self.verdict(lines)
        self.assertFalse(ok)
        self.assertIn("missing standby_start", line)

    def test_mixed_done_f_presence_fails(self):
        tick = next(j for j, ln in enumerate(self.log) if ln["kind"] == "tick")
        lines = self.log[:tick] + [{k: v for k, v in self.log[tick].items() if k not in ("done_f", "ok_f")}] \
            + self.log[tick + 1:]
        ok, line = self.verdict(lines)
        self.assertFalse(ok)
        self.assertIn("contradictory tick", line)

    def test_no_fault_line_fails(self):
        ok, line = self.verdict([ln for ln in self.log if ln["kind"] != "fault"])
        self.assertFalse(ok)
        self.assertIn("missing fault", line)

    def test_published_sweep_copy_must_equal_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            data, evidence = os.path.join(d, "data"), os.path.join(d, "evidence")
            os.makedirs(os.path.join(data, "sweep"))
            os.makedirs(evidence)
            body = "".join(json.dumps(ln) + "\n" for ln in self.log)
            for path, text in ((os.path.join(evidence, "s.jsonl"), body),
                               (os.path.join(data, "sweep", "s.jsonl"), body.replace('"ok": true', '"ok": false'))):
                with open(path, "w") as f:
                    f.write(text)
            with open(os.path.join(data, "runs.json"), "w") as f:
                json.dump([], f)
            with open(os.path.join(data, "sweep.json"), "w") as f:
                json.dump([{"file": "s.jsonl", "sha256": "0"}], f)
            saved = check.DATA, check.EVIDENCE
            check.DATA, check.EVIDENCE = data, evidence
            try:
                with redirect_stdout(StringIO()) as out:
                    status = check.main([])
            finally:
                check.DATA, check.EVIDENCE = saved
            self.assertEqual(status, 1)
            self.assertIn("FAIL  sweep/s.jsonl  published copy differs", out.getvalue())

    def test_fields_compares_tick_and_scenario_end(self):
        with tempfile.TemporaryDirectory() as d:
            ref, new, extra = (os.path.join(d, n) for n in ("ref.jsonl", "new.jsonl", "extra.jsonl"))
            for path, lines in ((ref, legacy_log()), (new, legacy_log()), (extra, self.log)):
                with open(path, "w") as f:
                    f.write("".join(json.dumps(ln) + "\n" for ln in lines))
            with redirect_stdout(StringIO()):
                self.assertEqual(check.fields(ref, new), 0)
                self.assertEqual(check.fields(ref, extra), 1)



class SweepScenarios(unittest.TestCase):
    """apps/pool/sweep_scenarios.json holds exactly the pre-registered scenarios C and D (design.md, written before the sweep)."""

    def test_matches_pre_registered_table(self):
        with open(os.path.join(scaffold.ROOT, "apps", "pool", "sweep_scenarios.json")) as f:
            scenarios = {sc["id"]: sc for sc in json.load(f)["scenarios"]}
        self.assertEqual(sorted(scenarios), ["C", "D"])
        common = {"fault": "slow", "faulty_nodes": 1, "load_pct": 85, "health": "deep", "baseline_s": 3, "fault_s": 16}
        for sid, slow_s, then in (("C", 8, "dead"), ("D", 4, "none")):
            sc = scenarios[sid]
            self.assertEqual({k: sc[k] for k in common}, common, sid)
            self.assertEqual((sc["slow_s"], sc["then"]), (slow_s, then), sid)
            self.assertNotIn("min_ok_pct", sc)          # exploratory: no thresholds


class Passes(unittest.TestCase):
    """A log can hold several passes of the scenarios (verdict, post-exit confirm, an interrupted attempt): each is checked on its own."""
    def setUp(self):
        self.rnd = scaffold.random.Random(scaffold.SEED)
        self.one = gen_log(self.rnd)
        self.verdict = {"kind": "verdict", "result": "PASS"}
    def copy(self):
        return [dict(x) for x in self.one]
    def test_two_complete_passes_pass_and_say_which_pass(self):
        ok, line = check.check_lines("run-x", self.copy() + [self.verdict] + self.copy())
        self.assertTrue(ok, line)
        self.assertIn("C (pass 1)", line)
        self.assertIn("C (pass 2)", line)
    def test_one_pass_report_is_unchanged(self):
        ok, line = check.check_lines("run-x", self.copy())
        self.assertTrue(ok, line)
        self.assertNotIn("(pass", line)
    def test_a_wrong_number_in_a_later_pass_still_fails(self):
        again = self.copy()
        again[-1]["standby_node_seconds"] = round(again[-1]["standby_node_seconds"] + 0.5, 2)
        ok, line = check.check_lines("run-x", self.copy() + [self.verdict] + again)
        self.assertFalse(ok)
        self.assertIn("C (pass 2)", line)
    def test_a_pass_before_the_verdict_cut_off_before_its_end_is_noted_not_failed(self):
        ok, line = check.check_lines("run-x", self.copy()[:-1] + self.copy() + [self.verdict] + self.copy())
        self.assertTrue(ok, line)
        self.assertIn("interrupted before scenario_end", line)
    def test_the_verdict_pass_must_be_complete(self):
        ok, line = check.check_lines("run-x", self.copy() + self.copy()[:-1] + [self.verdict])
        self.assertFalse(ok)
        self.assertIn("missing scenario_end", line)
    def test_a_pass_after_the_verdict_must_be_complete(self):
        ok, line = check.check_lines("run-x", self.copy() + [self.verdict] + self.copy()[:-1])
        self.assertFalse(ok)
        self.assertIn("missing scenario_end", line)
    def test_a_single_cut_off_log_still_fails(self):
        ok, line = check.check_lines("run-x", self.copy()[:-1])
        self.assertFalse(ok)
        self.assertIn("missing scenario_end", line)
    def test_a_duplicate_end_inside_one_pass_still_fails(self):
        ok, line = check.check_lines("run-x", self.copy() + [dict(self.copy()[-1])])
        self.assertFalse(ok)
        self.assertIn("duplicate", line)
    def test_clock_jump_is_noted_and_does_not_fail_a_consistent_log(self):
        log = self.copy()
        log[0]["baseline_s"], log[0]["fault_s"] = 3, 10        # planned 13 s; the generated ticks run to about 19 s
        ok, line = check.check_lines("run-x", log)
        self.assertTrue(ok, line)
        self.assertIn("CLOCK JUMP", line)
    def test_no_clock_jump_note_for_a_run_of_planned_length(self):
        log = self.copy()
        log[0]["baseline_s"], log[0]["fault_s"] = 3, 16
        ok, line = check.check_lines("run-x", log)
        self.assertTrue(ok, line)
        self.assertNotIn("CLOCK JUMP", line)
if __name__ == "__main__":
    unittest.main()
