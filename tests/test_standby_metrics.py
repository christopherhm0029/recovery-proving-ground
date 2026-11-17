# Standby stop-rule and log-metric property tests (properties 9 to 13 of design.md).
# Reuses the scaffold in test_standby.py (generators, ModelManager, run_cases); stdlib only.
# Run: python3 -m unittest tests.test_standby_metrics -v
import os
import sys
import unittest
from collections import Counter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_standby as scaffold  # noqa: E402  (module alias: StandbyProperties is not rerun here)
standby = scaffold.standby


def trigger_obs(rnd, t, with_signal=True):
    """A tick that starts either calm strategy: a removal, and a failed health check on a core node."""
    obs = scaffold.calm_obs(rnd, t, removed=["n1"])
    if with_signal:
        obs["health"]["n2"] = False
    return obs


def calm_history(rnd, first_trigger=False):
    """A core history of calm runs (some long enough to pass CALM_TICKS) broken by disturbances."""
    out = []
    if first_trigger:
        out.append(trigger_obs(rnd, 0.0))
    for _ in range(rnd.randint(1, 4)):
        for _ in range(rnd.choice([rnd.randint(1, 10), scaffold.CALM_RUN_MIN, standby.CALM_TICKS,
                                   standby.CALM_TICKS - 1, 30])):
            out.append(scaffold.calm_obs(rnd, 0.25 * len(out)))
        kind = rnd.choice(["trigger", "random", "short"])
        t = 0.25 * len(out)
        if kind == "trigger":
            out.append(trigger_obs(rnd, t))
        elif kind == "random":
            out.append(scaffold.gen_obs(rnd, t))
        else:
            obs = scaffold.calm_obs(rnd, t)
            obs["in_service"] = obs["in_service"][:3]
            out.append(obs)
    return out


def reference_calm(history):
    """Independent calm counter after each tick: +1 with no leading signal and all CORE_NODES in service."""
    calm, out = 0, []
    for k, obs in enumerate(history):
        quiet = not standby.leading_signal(history[:k + 1])[0]
        calm = calm + 1 if quiet and len(obs["in_service"]) == standby.CORE_NODES else 0
        out.append(calm)
    return out


class ExitingManager(scaffold.ModelManager):
    """ModelManager plus injected process exits and failed starts (the model never fails by itself)."""

    def __init__(self, settings, rnd, work_ok_script=None, exit_p=0.0, fail_p=0.0):
        super().__init__(settings, work_ok_script)
        self.rnd, self.exit_p, self.fail_p = rnd, exit_p, fail_p
        self.failed_starts = set()

    def tick(self, core_obs):
        if self.proc and self.rnd.random() < self.exit_p:
            self.proc = False            # the process dies; rotation is unchanged until the manager sees it
        k = len(self.history)
        decision, reason = super().tick(core_obs)
        if decision == "start" and self.rnd.random() < self.fail_p:
            self.proc = False            # Popen failed: nothing is running
            self.failed_starts.add(k)
        return decision, reason


TICK_S, DRAIN_S = 0.25, 0.2


def manager_lines(mm, scenario="s"):
    """Evidence-like standby lines for a model run, as the design's manager writes them.
    Closing an interval still open at the end of the run (reason `run ended`) is the manager's job in
    the design (its `finally`); this helper emulates it. A drained stop leaves rotation at the tick time
    and ends the process DRAIN_S later; an exited process was already gone, so both times are the tick time.
    A failed start writes `ok: false` and a zero-length stop at once.
    """
    lines, started = [], None
    for k, decision, reason in mm.decisions:
        t = round(TICK_S * k, 2)
        if decision == "start":
            ok = k not in mm.failed_starts
            lines.append({"kind": "standby_start", "scenario": scenario, "t": t, "ok": ok, "reason": reason})
            if ok:
                started = t
            else:
                lines.append({"kind": "standby_stop", "scenario": scenario, "t": t, "started_t": t,
                              "left_rotation_t": t, "reason": "start failed"})
        elif decision == "stop" and started is not None:
            exited = reason.startswith("standby process exited")
            lines.append({"kind": "standby_stop", "scenario": scenario, "t": t if exited else round(t + DRAIN_S, 2),
                          "started_t": started, "left_rotation_t": t, "reason": reason})
            started = None
    end_t = round(TICK_S * len(mm.decisions), 2)
    if started is not None:
        lines.append({"kind": "standby_stop", "scenario": scenario, "t": round(end_t + DRAIN_S, 2),
                      "started_t": started, "left_rotation_t": end_t, "reason": "run ended"})
    last = max([ln["t"] for ln in lines] + [end_t])
    lines.append({"kind": "scenario_end", "scenario": scenario, "t": round(last + 0.5, 2)})
    return lines


class StandbyStopAndMetricProperties(unittest.TestCase):
    """Properties 9 to 13 of design.md, added by sub-tasks 3.12 to 3.16."""

    def test_property_09(self):
        """Property 9: Calm stop is the same for `reactive` and `prepared`.
        **Validates: Requirements 1.11, 1.16**
        """
        stats = Counter()
        calm_prefix = "calm for"

        def check(rnd, i):
            strategy = ("reactive", "prepared", "always_on", "none")[i % 4]
            mm = scaffold.ModelManager(scaffold.gen_settings(rnd, strategy))
            history = calm_history(rnd, first_trigger=strategy in ("reactive", "prepared") and i % 8 < 4)
            mm.run(history)
            calm = reference_calm(history)
            phases = scaffold.phases_before(mm.states)
            for k, (_, decision, reason) in enumerate(mm.decisions):
                ctx = (strategy, k)
                is_calm_stop = decision == "stop" and reason.startswith(calm_prefix)
                if k and calm[k] == 0 and calm[k - 1] > 0:
                    stats["resets"] += 1
                if strategy in ("none", "always_on"):
                    self.assertFalse(is_calm_stop, ctx)
                    continue
                # exactly when the counter reaches CALM_TICKS (or is already past it) with a standby present
                self.assertEqual(is_calm_stop, phases[k] != "off" and calm[k] >= standby.CALM_TICKS, ctx)
                if is_calm_stop:
                    stats["calm_stop_" + strategy] += 1
                    self.assertEqual(reason, "calm for %d ticks" % calm[k], ctx)
                    if calm[k] == standby.CALM_TICKS:
                        stats["at_threshold"] += 1
                if phases[k] != "off" and calm[k] == standby.CALM_TICKS - 1:
                    stats["held_below"] += 1
                    self.assertFalse(is_calm_stop, ctx)

            # Paired: both strategies start on tick 0, then see the same core history.
            if strategy == "reactive":
                paired = [trigger_obs(rnd, 0.0)] + calm_history(rnd)
                paired = [dict(o, t=round(0.25 * j, 2)) for j, o in enumerate(paired)]
                stops = {}
                for name in ("reactive", "prepared"):
                    pm = scaffold.ModelManager(scaffold.gen_settings(rnd, name))
                    pm.settings["readmit_passes"] = 2
                    pm.run(paired)
                    self.assertEqual(pm.decisions[0][1], "start", name)
                    stops[name] = next(((k, r) for k, d, r in pm.decisions if d == "stop"), None)
                self.assertEqual(stops["reactive"], stops["prepared"], paired)
                stats["paired"] += 1
                stats["paired_stop"] += stops["reactive"] is not None
                # Same phase and calm count on the same history gives the same decision.
                hist = scaffold.gen_history(rnd, 1, 30)
                for h in (hist, calm_history(rnd)):
                    state = {"phase": rnd.choice(["warming", "serving"]), "passes": rnd.randint(0, 3),
                             "age": rnd.randint(1, 30), "calm": rnd.randint(0, standby.CALM_TICKS + 2)}
                    settings = {"readmit_passes": rnd.randint(1, 4)}
                    results = [standby.standby_decide(dict(settings, strategy=s), h, state)
                               for s in ("reactive", "prepared")]
                    self.assertEqual(results[0], results[1], (state, h[-1]))
                    stats["same_state"] += 1
                    stats["same_state_calm_stop"] += results[0][0] == "stop" and results[0][1].startswith(calm_prefix)

        scaffold.run_cases(self, check)
        scaffold.require(self, stats, "calm_stop_reactive", "calm_stop_prepared", "resets", "at_threshold",
                         "held_below", "paired", "paired_stop", "same_state", "same_state_calm_stop")

    def test_property_10(self):
        """Property 10: Rotation leaves before the process stops, and every start is closed.
        **Validates: Requirements 1.12, 2.15, 2.16**
        The end-of-run close is emulated in `manager_lines` (the real manager does it in `finally`).
        """
        stats = Counter()

        def check(rnd, i):
            strategy = standby.STRATEGIES[i % len(standby.STRATEGIES)]
            script = (lambda k: False) if i % 5 == 0 else None     # never ready: stays warming
            mm = ExitingManager(scaffold.gen_settings(rnd, strategy), rnd, script,
                                exit_p=rnd.choice([0.0, 0.01, 0.05]), fail_p=rnd.choice([0.0, 0.3]))
            if i % 3 == 2:
                mm.run(scaffold.gen_history(rnd, 1, 60))
            else:
                mm.run(calm_history(rnd, first_trigger=i % 2 == 0))
            phases = scaffold.phases_before(mm.states)
            n = len(mm.decisions)

            # Manager state: a stop leaves rotation and ends the process in one tick; no traffic afterwards.
            out = False
            for k, decision, reason in mm.decisions:
                _, in_rot, proc = mm.rotation[k]
                if mm.traffic[k][1]:
                    self.assertTrue(in_rot and proc, (strategy, k))
                if decision == "stop":
                    self.assertNotEqual(phases[k], "off", (strategy, k))
                    stats["stops"] += 1
                    stats["stop_" + ("serving" if phases[k] == "serving" else "warming")] += 1
                    if reason.startswith("standby process exited"):
                        stats["stop_exit"] += 1
                        stats["exit_in_rotation"] += in_rot
                    if k + 1 < n:
                        self.assertEqual(mm.rotation[k + 1][1:], (False, False), (strategy, k))
                    out = True
                elif decision in ("join", "start"):
                    out = False
                if out and k + 1 < n:
                    stats["post_removal_ticks"] += 1
                    self.assertFalse(mm.traffic[k + 1][1], (strategy, k + 1))

            # Evidence-like lines: every start has exactly one later stop, in order and with consistent times.
            lines = manager_lines(mm)
            open_t = None
            for j, ln in enumerate(lines[:-1]):
                if ln["kind"] == "standby_start":
                    self.assertIsNone(open_t, (strategy, ln))
                    stats["starts"] += 1
                    if ln["ok"]:
                        open_t = ln["t"]
                    else:
                        stats["failed_starts"] += 1
                        self.assertEqual(lines[j + 1]["kind"], "standby_stop")
                    continue
                self.assertEqual(ln["kind"], "standby_stop")
                if ln["reason"] != "start failed":
                    self.assertEqual(ln["started_t"], open_t, (strategy, ln))
                self.assertLessEqual(ln["left_rotation_t"], ln["t"], (strategy, ln))
                self.assertLessEqual(ln["started_t"], ln["left_rotation_t"], (strategy, ln))
                self.assertGreaterEqual(ln["t"], ln["started_t"], (strategy, ln))
                open_t = None
                stats["end_close"] += ln["reason"] == "run ended"
            self.assertIsNone(open_t, (strategy, lines))
            kinds = [ln["kind"] for ln in lines]
            self.assertEqual(kinds.count("standby_start"), kinds.count("standby_stop"))
            stops = [ln["t"] for ln in lines if ln["kind"] == "standby_stop"]
            self.assertTrue(all(t < lines[-1]["t"] for t in stops))

        scaffold.run_cases(self, check)
        scaffold.require(self, stats, "stops", "stop_serving", "stop_warming", "stop_exit", "exit_in_rotation",
                         "end_close", "failed_starts", "starts", "post_removal_ticks")

    def test_property_11(self):
        """Property 11: Cost is recomputable from the start and stop lines.
        **Validates: Requirements 2.12, 2.14, 6.8**
        """
        stats = Counter()
        names = ["alpha", "beta", "gamma"]

        def gen_scenario(rnd, name, intervals):
            """Lines of one scenario from disjoint intervals in centiseconds; returns (lines, expected_cs)."""
            lines, expected, cs = [], 0, rnd.randint(0, 300)
            for _ in range(intervals):
                start = cs + rnd.randint(0, 500)
                failed = rnd.random() < 0.2
                length = 0 if failed else rnd.choice([0, 1, rnd.randint(1, 3000)])
                stop = start + length
                lines.append({"kind": "standby_start", "scenario": name, "t": start / 100.0, "ok": not failed,
                              "reason": "r"})
                if rnd.random() < 0.5:    # unrelated lines inside and around the interval
                    lines.append({"kind": rnd.choice(["tick", "fault"]), "scenario": name,
                                  "t": (start + length // 2) / 100.0})
                lines.append({"kind": "standby_stop", "scenario": name, "t": stop / 100.0,
                              "started_t": start / 100.0, "left_rotation_t": stop / 100.0,
                              "reason": "start failed" if failed else "calm"})
                expected += length
                stats["failed"] += failed
                cs = stop + 1
            if rnd.random() < 0.7:
                lines.append({"kind": "tick", "scenario": name, "t": cs / 100.0})
            lines.append({"kind": "scenario_end", "scenario": name, "t": (cs + 50) / 100.0})
            return lines, expected

        def merge(rnd, parts):
            """Interleave per-scenario line lists at random, keeping each list's own order."""
            parts, out = [list(p) for p in parts if p], []
            while parts:
                p = rnd.choice(parts)
                out.append(p.pop(0))
                parts = [q for q in parts if q]
            return out

        def check(rnd, i):
            parts, want = [], {}
            for name in rnd.sample(names, rnd.randint(1, 3)):
                n = rnd.choice([0, 1, 2, 3, 6])
                lines, want[name] = gen_scenario(rnd, name, n)
                parts.append(lines)
                stats["zero_start"] += n == 0
                stats["multi_interval"] += n >= 2
            if len(parts) > 1:
                stats["multi_scenario"] += 1
            log = merge(rnd, parts)
            for name in names:
                got = standby.node_seconds(log, name)
                exp = want.get(name, 0) / 100.0
                self.assertGreaterEqual(got, 0.0, name)
                self.assertLessEqual(abs(got - exp), 1e-6, (name, got, exp))
                self.assertLessEqual(abs(got - exp), 0.1, (name, got, exp))
                if name not in want:
                    self.assertEqual(got, 0.0, name)
                    stats["absent_scenario"] += 1
                # Ignoring other scenarios: the scenario's own lines alone give the same total.
                own = [ln for ln in log if ln["scenario"] == name]
                self.assertEqual(standby.node_seconds(own, name), got, name)
            self.assertEqual(standby.node_seconds([], "alpha"), 0.0)

            # A log from a model manager run recomputes from the stop lines' own started_t.
            if i % 4 == 0:
                strategy = standby.STRATEGIES[(i // 4) % len(standby.STRATEGIES)]
                mm = ExitingManager(scaffold.gen_settings(rnd, strategy), rnd, None,
                                    exit_p=rnd.choice([0.0, 0.05]), fail_p=rnd.choice([0.0, 0.3]))
                mm.run(calm_history(rnd, first_trigger=i % 8 < 4))
                mlines = manager_lines(mm, "m")
                exp = sum(ln["t"] - ln["started_t"] for ln in mlines if ln["kind"] == "standby_stop")
                got = standby.node_seconds(mlines, "m")
                self.assertLessEqual(abs(got - exp), 0.01, (strategy, got, exp))
                self.assertGreaterEqual(got, 0.0)
                stats["mm_logs"] += 1
                stats["mm_cost"] += got > 0
                stats["mm_zero"] += not any(ln["kind"] == "standby_start" for ln in mlines)
                if any(not ln.get("ok", True) for ln in mlines):
                    stats["mm_failed"] += 1
                    failed_only = [ln for ln in mlines if ln.get("ok") is False or ln.get("reason") == "start failed"]
                    self.assertEqual(standby.node_seconds(failed_only, "m"), 0.0)

        scaffold.run_cases(self, check)
        scaffold.require(self, stats, "multi_interval", "multi_scenario", "zero_start", "absent_scenario",
                         "failed", "mm_logs", "mm_cost", "mm_zero", "mm_failed")

    def test_property_12(self):
        """Property 12: Availability is recomputable from tick fields.
        **Validates: Requirements 2.9, 6.9**
        """
        stats = Counter()
        names = ["alpha", "beta", "gamma"]

        def gen_ticks(rnd, name, mode):
            """Tick lines of one scenario; returns (lines, sum_done, sum_ok, request outcomes)."""
            lines, outcomes, done_sum, ok_sum = [], [], 0, 0
            for k in range(rnd.choice([0, 1, 3, 8, 20])):
                tick = {"kind": "tick", "scenario": name, "t": 0.25 * k}
                if mode != "legacy":
                    done = rnd.choice([0, 0, rnd.randint(1, 25)])
                    ok = {"all_ok": done, "all_fail": 0}.get(mode, rnd.randint(0, done))
                    tick["done_f"], tick["ok_f"] = done, ok
                    if mode == "mixed" and rnd.random() < 0.2:
                        # The design allows None or a missing field on a line; it counts as 0 there.
                        # Keep 0 <= ok_f <= done_f: dropping done_f drops ok_f too.
                        keys = rnd.choice([["ok_f"], ["done_f", "ok_f"]])
                        for key in keys:
                            if rnd.random() < 0.5:
                                tick[key] = None
                            else:
                                del tick[key]
                        stats["none_or_missing"] += 1
                    d, o = tick.get("done_f") or 0, tick.get("ok_f") or 0
                    done_sum, ok_sum = done_sum + d, ok_sum + o
                    outcomes += [True] * o + [False] * (d - o)
                    stats["zero_done_tick"] += d == 0
                lines.append(tick)
                if rnd.random() < 0.4:
                    lines.append({"kind": rnd.choice(["fault", "standby_start", "scenario_end"]),
                                  "scenario": name, "t": 0.25 * k, "done_f": 99, "ok_f": 99})
            return lines, done_sum, ok_sum, outcomes

        def check(rnd, i):
            parts, want = [], {}
            for name in rnd.sample(names, rnd.randint(1, 3)):
                mode = rnd.choice(["mixed", "mixed", "all_ok", "all_fail", "legacy"])
                lines, done_sum, ok_sum, outcomes = gen_ticks(rnd, name, mode)
                want[name] = (mode, done_sum, ok_sum, outcomes)
                parts.append(lines)
                stats["mode_" + mode] += 1
            stats["multi_scenario"] += len(parts) > 1
            log = []
            parts = [p for p in parts if p]
            while parts:                      # random interleave, keeping each scenario's own order
                p = rnd.choice(parts)
                log.append(p.pop(0))
                parts = [q for q in parts if q]
            for name in names:
                got = standby.ok_pct_during_fault(log, name)
                self.assertGreaterEqual(got, 0.0, name)
                self.assertLessEqual(got, 100.0, name)
                if name not in want:
                    self.assertEqual(got, 0.0, name)
                    stats["absent_scenario"] += 1
                    continue
                mode, done_sum, ok_sum, outcomes = want[name]
                self.assertEqual(got, round(100 * ok_sum / max(1, done_sum), 1), (name, got))
                # Recorded value built as pool.py builds ok_pct_during_fault from request outcomes.
                during = [(0.0, r) for r in outcomes]
                recorded = round(100.0 * sum(1 for r in during if r[1]) / max(1, len(during)), 1)
                self.assertLessEqual(abs(got - recorded), 0.1, (name, got, recorded))
                own = [ln for ln in log if ln["scenario"] == name]
                self.assertEqual(standby.ok_pct_during_fault(own, name), got, name)
                if mode == "legacy":
                    self.assertEqual(got, 0.0, name)
                    stats["legacy"] += 1
                elif done_sum:
                    stats["pct_100"] += got == 100.0
                    stats["pct_0"] += got == 0.0
                    stats["pct_mid"] += 0.0 < got < 100.0
                else:
                    self.assertEqual(got, 0.0, name)
                    stats["zero_done_total"] += 1
            self.assertEqual(standby.ok_pct_during_fault([], "alpha"), 0.0)

        scaffold.run_cases(self, check)
        scaffold.require(self, stats, "multi_scenario", "zero_done_tick", "zero_done_total", "legacy",
                         "pct_100", "pct_0", "pct_mid", "none_or_missing", "absent_scenario")

    def test_property_13(self):
        """Property 13: Capacity-gap and first-serving metrics follow the tick lines.
        **Validates: Requirements 2.10, 2.11**
        """
        stats = Counter()
        names = ["alpha", "beta", "gamma"]
        nodes = ["n1", "n2", "n3", "n4"]
        states = ["off", "warming", "serving", "stopped"]

        def gen_scenario(rnd, name, mode):
            """Lines of one scenario in centisecond times; returns (lines, ticks, fault_cs) for the reference."""
            count = rnd.choice([0, 1, 2, 3, 8, 20, 40])
            cs, times = rnd.randint(0, 50), []
            for _ in range(count):
                times.append(cs)
                cs += 25 + rnd.randint(-3, 3)           # 0.25 s with jitter at 0.01 resolution
            fault = None
            if mode != "nofault":
                if times and rnd.random() < 0.7:
                    fault = rnd.choice([rnd.choice(times), rnd.choice(times) + rnd.randint(1, 20),
                                        times[0] - rnd.randint(1, 20) if times[0] > 20 else times[0]])
                else:
                    fault = rnd.randint(0, cs + 30)
            ticks = []
            for t in times:
                if mode == "all_four":
                    if rnd.random() < 0.5:
                        in_service, state = list(nodes), rnd.choice(states)
                        if state == "serving":
                            in_service = in_service[:rnd.randint(3, 4)]
                    else:
                        in_service, state = rnd.sample(nodes, 3), "serving"
                else:
                    in_service = rnd.sample(nodes, rnd.randint(0, 4))
                    state = rnd.choice(states)
                    if mode == "never":
                        state = rnd.choice([s for s in states if s != "serving"])
                    elif mode == "serving_before" and fault is not None and t <= fault:
                        state = "serving"
                ticks.append((t, sorted(in_service), state))
            lines = []
            pending = [("tick", t, i, s) for t, i, s in ticks]
            if fault is not None:
                pending.append(("fault", fault, None, None))
                if rnd.random() < 0.3:                   # a later fault line must not move the first one
                    pending.append(("fault", fault + rnd.randint(1, 80), None, None))
            pending.sort(key=lambda p: (p[1], p[0] != "fault" if rnd.random() < 0.5 else p[0] == "fault"))
            for kind, t, in_service, state in pending:
                if kind == "tick":
                    lines.append({"kind": "tick", "scenario": name, "t": t / 100.0, "in_service": in_service,
                                  "standby": {"state": state}, "done_f": rnd.randint(0, 9)})
                else:
                    lines.append({"kind": "fault", "scenario": name, "t": t / 100.0})
                if rnd.random() < 0.3:
                    lines.append({"kind": rnd.choice(["standby_start", "standby_stop", "request"]),
                                  "scenario": name, "t": t / 100.0, "in_service": [], "standby": {"state": "serving"}})
            return lines, ticks, fault

        def reference(ticks, fault):
            """(gap_cs, first_serving_cs or None) straight from the definitions, in integer centiseconds."""
            if fault is None:
                return 0, None
            after = [k for k in ticks if k[0] >= fault]
            gap = sum(nxt[0] - tk[0] for tk, nxt in zip(after, after[1:])
                      if len(tk[1]) + (tk[2] == "serving") < 4)
            before = [k for k in ticks if k[0] <= fault]
            if before and before[-1][2] == "serving":
                return gap, 0
            first = next((k[0] - fault for k in after if k[2] == "serving"), None)
            return gap, first

        def check(rnd, i):
            parts, want = [], {}
            for name in rnd.sample(names, rnd.randint(1, 3)):
                mode = rnd.choice(["random", "random", "random", "all_four", "serving_before", "never", "nofault"])
                lines, ticks, fault = gen_scenario(rnd, name, mode)
                want[name] = (mode, ticks, fault)
                parts.append(lines)
                stats["mode_" + mode] += 1
            stats["multi_scenario"] += len(parts) > 1
            log, parts = [], [p for p in parts if p]
            while parts:                      # random interleave, keeping each scenario's own order
                p = rnd.choice(parts)
                log.append(p.pop(0))
                parts = [q for q in parts if q]
            for name in names:
                gap = standby.serving_below_four_s(log, name)
                first = standby.first_serving_after_fault_s(log, name)
                self.assertGreaterEqual(gap, 0.0, name)
                if name not in want:
                    self.assertEqual(gap, 0.0, name)
                    self.assertIsNone(first, name)
                    stats["absent_scenario"] += 1
                    continue
                mode, ticks, fault = want[name]
                gap_cs, first_cs = reference(ticks, fault)
                self.assertEqual(gap, round(gap_cs / 100.0, 2), (name, mode, gap, gap_cs))
                if first_cs is None:
                    self.assertIsNone(first, (name, mode))
                else:
                    self.assertEqual(first, round(first_cs / 100.0, 2), (name, mode, first, first_cs))
                own = [ln for ln in log if ln["scenario"] == name]
                self.assertEqual(standby.serving_below_four_s(own, name), gap, name)
                self.assertEqual(standby.first_serving_after_fault_s(own, name), first, name)
                if fault is not None and ticks:
                    self.assertLessEqual(gap, round(max(0, ticks[-1][0] - fault) / 100.0, 2), (name, gap))
                if fault is None or len(ticks) < 2:
                    self.assertEqual(gap, 0.0, name)
                    stats["no_fault_or_short"] += 1
                if fault is None:
                    self.assertIsNone(first, name)
                    stats["no_fault"] += 1
                if mode == "all_four":
                    self.assertEqual(gap, 0.0, name)
                    stats["all_four"] += 1
                elif gap > 0.0:
                    stats["gap_positive"] += 1
                if mode == "serving_before" and fault is not None and any(k[0] <= fault for k in ticks):
                    self.assertEqual(first, 0.0, name)
                    stats["serving_before"] += 1
                if mode == "never" and fault is not None:
                    self.assertIsNone(first, name)
                    stats["never_serving"] += 1
                if first is not None and first > 0.0:
                    stats["first_positive"] += 1
                stats["first_zero"] += first == 0.0

        scaffold.run_cases(self, check)
        scaffold.require(self, stats, "multi_scenario", "absent_scenario", "no_fault", "no_fault_or_short",
                         "all_four", "gap_positive", "serving_before", "never_serving", "first_positive",
                         "first_zero")


if __name__ == "__main__":
    unittest.main()
