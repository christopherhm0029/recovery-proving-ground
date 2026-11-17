"""Tests for the standby decider in apps/pool/standby.py (stdlib only).
Scaffold: seeded generators, ModelManager (applies decisions to a model standby), run_cases.
Run: python3 -m unittest tests.test_standby -v
"""
import ast
import copy
from collections import Counter
import glob
import json
import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "apps", "pool"))
import pool  # noqa: E402
import standby  # noqa: E402

SEED = 20261116      # every test builds its own random.Random(SEED), so runs repeat and stay independent
CASES = 1000         # minimum generated cases per property
CORE = ["n1", "n2", "n3", "n4"]
CALM_RUN_MIN = standby.CALM_TICKS + 5   # shortest calm run used to go beyond CALM_TICKS
WARM_TICKS = 12      # model warm-up: 3.0 s at 0.25 s per tick, health fails until then


def run_cases(test, gen_and_check, cases=CASES):
    """Run gen_and_check(rnd, i) for `cases` cases from a fresh Random(SEED); assert the executed count >= CASES."""
    rnd = random.Random(SEED)
    executed = 0
    for i in range(cases):
        gen_and_check(rnd, i)
        executed += 1
    test.assertGreaterEqual(executed, CASES)
    return executed


def require(test, stats, *keys):
    """Non-vacuity: every named counter in stats must be positive."""
    for key in keys:
        test.assertGreater(stats[key], 0, key)


def gen_settings(rnd, strategy=None):
    """Random decider settings; pass strategy to fix it."""
    return {"strategy": strategy or rnd.choice(standby.STRATEGIES), "readmit_passes": rnd.randint(1, 4)}


def rand_standby(rnd, alive=0.9, health=0.6, work=(None, True, False)):
    """A random standby observation field."""
    return {"alive": rnd.random() < alive, "health": rnd.random() < health, "work_ok": rnd.choice(work)}


def gen_obs(rnd, t=0.0):
    """One random observation: 0-4 core nodes in service, random health, lines, removals, standby."""
    return {
        "t": round(t, 2),
        "in_service": sorted(rnd.sample(CORE, rnd.randint(0, 4))),
        "health": {n: rnd.random() < 0.7 for n in CORE},
        "waiting": {n: (None if rnd.random() < 0.15 else rnd.randint(0, 20)) for n in CORE},
        "removed": sorted(rnd.sample(CORE, rnd.choice([0, 0, 0, 1, 2]))),
        "standby": rand_standby(rnd, work=(None, None, True, False)),
    }


def calm_obs(rnd, t, wait=2, removed=(), standby_obs=None):
    """A calm tick: all four core nodes in service and healthy, short lines."""
    return {"t": round(t, 2), "in_service": list(CORE), "health": {n: True for n in CORE},
            "waiting": {n: rnd.randint(0, wait) for n in CORE}, "removed": list(removed),
            "standby": standby_obs or {"alive": True, "health": True, "work_ok": None}}


def gen_history(rnd, min_len=1, max_len=30):
    """A random history, oldest first, with uniformly random standby fields (no feedback)."""
    return [gen_obs(rnd, 0.25 * k) for k in range(rnd.randint(min_len, max_len))]


def run_decider(settings, history):
    """Feed a history one tick at a time with no feedback.
    Returns [(decision, reason, state)] per tick, state threaded through."""
    state, out = standby.new_state(), []
    for k in range(len(history)):
        decision, reason, state = standby.standby_decide(settings, history[:k + 1], state)
        out.append((decision, reason, state))
    return out


def nofb(settings, history):
    """No-feedback run: ([decision], [phase at tick start]) for a history."""
    out = run_decider(settings, history)
    return [d for d, _, _ in out], phases_before([s for _, _, s in out])


def trigger_at(strategy, history, k):
    """Whether the strategy's start trigger holds at tick k (reactive: a removal; prepared: the signal)."""
    if strategy == "reactive":
        return bool(history[k]["removed"])
    if strategy == "prepared":
        return standby.leading_signal(history[:k + 1])[0]
    return strategy == "always_on"


def check_start_rule(test, stats, strategy, history, decisions, phases):
    """A `start` needs the trigger and phase off; trigger with phase off decides `start`; trigger with a
    standby present never does. Counts starts, trigger_off and trigger_on in stats."""
    for k, decision in enumerate(decisions):
        trigger, ctx = trigger_at(strategy, history, k), (strategy, k, history[k])
        if decision == "start":
            stats["starts"] += 1
            test.assertTrue(trigger, ctx)
            test.assertEqual(phases[k], "off", ctx)
        if trigger and phases[k] == "off":
            stats["trigger_off"] += 1
            test.assertEqual(decision, "start", ctx)
        elif trigger:
            stats["trigger_on"] += 1
            test.assertNotEqual(decision, "start", ctx)


def phases_before(states):
    """Decider phase at the start of each tick, from the per-tick states (off before tick 0)."""
    return [states[k - 1]["phase"] if k else "off" for k in range(len(states))]


class ModelManager:
    """Applies decisions to a model standby process and rotation, and feeds consistent observations back.

    `proc` is True after start, False after stop; `in_rotation` is True after join. A stop leaves
    rotation first, then ends the process. Health is False for the first WARM_TICKS ticks. The
    manager probes one work request only while warming and healthy: work_ok True (or
    `work_ok_script(tick)`), otherwise None. Join takes effect the next tick, so user traffic
    reaches the standby only if it was in rotation at the start of the tick.
    Records: starts, decisions [(tick, decision, reason)], traffic [(tick, got_user_traffic)],
    rotation [(tick, in_rotation_at_start, proc_at_start)], states (decider state per tick).
    """

    def __init__(self, settings, work_ok_script=None):
        self.settings = settings
        self.work_ok_script = work_ok_script
        self.proc = self.in_rotation = False
        self.proc_age = self.starts = 0
        self.history = []
        self.state = standby.new_state()
        self.decisions, self.traffic, self.rotation, self.states = [], [], [], []

    def standby_obs(self):
        """What the manager sees of the model standby right now."""
        if not self.proc:
            return {"alive": False, "health": False, "work_ok": None}
        healthy = self.proc_age >= WARM_TICKS
        work_ok = None
        if not self.in_rotation and healthy:
            k = len(self.history)
            work_ok = self.work_ok_script(k) if self.work_ok_script else True
        return {"alive": True, "health": healthy, "work_ok": work_ok}

    def tick(self, core_obs):
        """Run one tick: observe, decide, apply. core_obs is a gen_obs dict; its standby field is replaced."""
        k = len(self.history)
        self.rotation.append((k, self.in_rotation, self.proc))
        self.traffic.append((k, self.in_rotation and self.proc))   # user traffic reaches it only in rotation
        if self.proc:
            self.proc_age += 1
        obs = dict(core_obs, standby=self.standby_obs())
        self.history.append(obs)
        decision, reason, self.state = standby.standby_decide(self.settings, self.history, self.state)
        self.decisions.append((k, decision, reason))
        self.states.append(self.state)
        if decision == "start":
            self.proc, self.in_rotation, self.proc_age = True, False, 0
            self.starts += 1
        elif decision == "join":
            self.in_rotation = True
        elif decision == "stop":
            self.in_rotation = False      # leave rotation first, then end the process
            self.proc, self.proc_age = False, 0
        return decision, reason

    def run(self, core_history):
        """Run a whole core history (ignoring its standby fields); returns the decisions list."""
        for obs in core_history:
            self.tick(obs)
        return self.decisions

    def decision_names(self):
        return [d for _, d, _ in self.decisions]


def gen_run(rnd, strategy=None, min_len=1, max_len=60, work_ok_script=None):
    """A fresh ModelManager (random settings unless strategy fixed) run over a random core history."""
    mm = ModelManager(gen_settings(rnd, strategy), work_ok_script=work_ok_script)
    mm.run(gen_history(rnd, min_len, max_len))
    return mm


class StandbyProperties(unittest.TestCase):
    """Properties 1-14 of design.md, added by sub-tasks 3.4 to 3.16."""

    def test_property_01(self):
        """Property 1: Leading signal is a deterministic function of recent history.

        **Validates: Requirements 1.1**
        """
        def reference(history):
            # Independent restatement of the design rule.
            if not history:
                return False
            cur = history[-1]
            if len(history) >= standby.LINE_TICKS:
                window = history[-standby.LINE_TICKS:]
                for n in cur["in_service"]:
                    if all(o["waiting"].get(n) is not None and o["waiting"][n] >= standby.LINE_HIGH
                           for o in window):
                        return True
            return any(cur["health"].get(n) is False for n in cur["in_service"])

        def check(rnd, i):
            history = gen_history(rnd, 1, 30)
            before = copy.deepcopy(history)
            first = standby.leading_signal(history)
            second = standby.leading_signal(history)
            self.assertEqual((first, history), (second, before))   # (a) deterministic, (d) input not mutated
            prefix = gen_history(rnd, 0, 10)
            prefix_before = copy.deepcopy(prefix)
            longer = prefix + history
            self.assertEqual(standby.leading_signal(longer),     # (b) only the last LINE_TICKS count
                             standby.leading_signal(history) if len(history) >= standby.LINE_TICKS
                             else standby.leading_signal(longer[-standby.LINE_TICKS:]))
            self.assertEqual(standby.leading_signal(longer),
                             standby.leading_signal(longer[-standby.LINE_TICKS:]))
            self.assertEqual(prefix, prefix_before)
            signal, reason = first                               # (c) matches the reference
            self.assertEqual(signal, reference(history), history)
            self.assertEqual(reason is not None, signal)

        run_cases(self, check)
        self.assertEqual(standby.leading_signal([]), (False, None))

    def test_property_02(self):
        """Property 2: The decider returns exactly one decision and is pure.

        **Validates: Requirements 1.2, 1.13**
        """
        decisions = {"no_action", "raise_signal", "start", "join", "stop"}
        triggers = ("line", "health check failed", "calm for", "not ready", "exited",
                    "always_on", "removed", "passes")
        seen = set()

        def check_one(settings, history, state):
            s0, h0, st0 = copy.deepcopy(settings), copy.deepcopy(history), copy.deepcopy(state)
            result = standby.standby_decide(settings, history, state)
            self.assertIsInstance(result, tuple)
            self.assertEqual(len(result), 3)
            decision, reason, new_state = result
            self.assertIn(decision, decisions)
            seen.add(decision)
            self.assertIsInstance(reason, str)
            if decision != "no_action":
                self.assertTrue(reason.strip(), (decision, history[-1:]))
                self.assertTrue(any(t in reason for t in triggers) or any(n in reason for n in CORE),
                                (decision, reason))
            self.assertEqual((settings, history, state), (s0, h0, st0))     # inputs not mutated
            self.assertIsNot(new_state, state)
            self.assertEqual(standby.standby_decide(settings, history, state), result)  # same in, same out
            self.assertEqual((settings, history, state), (s0, h0, st0))

        def check(rnd, i):
            settings = gen_settings(rnd)
            if i % 2:
                # states reachable through the decider and the model manager
                mm = gen_run(rnd, settings["strategy"], 1, 40)
                settings = mm.settings
                k = rnd.randrange(len(mm.history))
                history = mm.history[:k + 1]
                state = mm.states[k - 1] if k else standby.new_state()
            else:
                # random history with the state threaded without feedback, cut at a random tick
                history = gen_history(rnd, 1, 30)
                state = standby.new_state()
                for k in range(len(history) - 1):
                    state = standby.standby_decide(settings, history[:k + 1], state)[2]
            check_one(settings, history, state)

        run_cases(self, check)
        self.assertEqual(seen, decisions)

        # Purity by construction: standby.py imports no clock, process, network or random module.
        with open(standby.__file__.replace(".pyc", ".py")) as f:
            source = f.read()
        banned = {"time", "os", "subprocess", "socket", "urllib", "threading", "random",
                  "datetime", "http", "requests"}
        imported = set()
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Import):
                imported |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                imported.add((node.module or "").split(".")[0])
        self.assertFalse(imported & banned, imported & banned)

    def test_property_03(self):
        """Property 3: `none` never starts a standby.

        **Validates: Requirements 1.7, 7.16**
        """
        stats = Counter()

        def check(rnd, i):
            mm = gen_run(rnd, "none", 1, 60)
            self.assertEqual(mm.settings["strategy"], "none")
            self.assertEqual(mm.starts, 0)
            self.assertNotIn("start", mm.decision_names())
            self.assertFalse(any(proc or rot for _, rot, proc in mm.rotation))   # no process, never in rotation
            self.assertFalse(any(got for _, got in mm.traffic))                  # never gets traffic
            self.assertFalse(mm.proc or mm.in_rotation)
            stats["signal"] += "raise_signal" in mm.decision_names()
            stats["removal"] += any(o["removed"] for o in mm.history)

            # no-feedback decider on random histories, with random standby fields, signals and removals
            history = gen_history(rnd, 1, 40)
            self.assertNotIn("start", nofb(gen_settings(rnd, "none"), history)[0])
            if any(standby.leading_signal(history[:k + 1])[0] or history[k]["removed"]
                   for k in range(len(history))):
                stats["strong"] += 1

        run_cases(self, check)
        require(self, stats, "strong")
        self.assertGreater(stats["signal"] + stats["removal"], 0)

    def test_property_04(self):
        """Property 4: `always_on` starts first and never stops.

        First decision is `start` (tick 0), exactly one start, no `stop`, including calm runs far
        beyond CALM_TICKS and warm-ups beyond READY_TIMEOUT_TICKS. (A dead process stops any strategy.)
        **Validates: Requirements 1.6**
        """
        stats = Counter()

        def check(rnd, i):
            kind = i % 4
            settings = gen_settings(rnd, "always_on")
            script = None
            if kind == 0:      # random observations
                core = gen_history(rnd, 1, 60)
            elif kind == 1:    # fully calm, long
                core = [calm_obs(rnd, 0.25 * k) for k in range(rnd.randint(CALM_RUN_MIN, 120))]
            elif kind == 2:    # standby never passes its work check: never ready, long warm-up
                core = gen_history(rnd, 50, 120)
                script = lambda k: False
            else:              # calm after a stretch of trouble
                core = gen_history(rnd, 1, 20)
                core += [calm_obs(rnd, 0.25 * (len(core) + k)) for k in range(rnd.randint(CALM_RUN_MIN, 100))]
                script = lambda k: rnd.random() < 0.5
            mm = ModelManager(settings, work_ok_script=script)
            mm.run(core)
            decisions = mm.decision_names()
            self.assertEqual(decisions[0], "start", mm.decisions[:3])      # first tick, before traffic
            self.assertEqual(decisions.count("start"), 1)
            self.assertEqual(mm.starts, 1)
            self.assertNotIn("stop", decisions)
            self.assertTrue(mm.proc)                                       # still running at the end
            self.assertTrue(all(proc for _, _, proc in mm.rotation[1:]))   # process exists from tick 1 on
            stats["long"] += len(core) > standby.CALM_TICKS
            stats["timeout_over"] += len(core) > standby.READY_TIMEOUT_TICKS
            run = best = 0
            for o in mm.history:
                calm = len(o["in_service"]) == standby.CORE_NODES and not o["removed"] and all(o["health"].values())
                run = run + 1 if calm else 0
                best = max(best, run)
            stats["calm_over"] += best > standby.CALM_TICKS
            stats["signal"] += "raise_signal" in decisions
            stats["removal"] += any(o["removed"] for o in mm.history)

            # no-feedback decider with the process always observed alive: first start, never stop
            history = gen_history(rnd, 1, 120)
            for o in history:
                o["standby"]["alive"] = True
            decisions = nofb(settings, history)[0]
            self.assertEqual(decisions[0], "start")
            self.assertNotIn("stop", decisions)

        run_cases(self, check)
        require(self, stats, "long", "calm_over", "timeout_over", "signal", "removal")

    def test_property_05(self):
        """Property 5: `reactive` starts only in a tick with a removal.
        Forward: every `start` is in a tick with a removal and phase off. Converse: a removal tick with
        phase off decides `start` (stop and join need a phase other than off). No removal, no start.
        **Validates: Requirements 1.5**
        """
        stats = Counter()

        def check(rnd, i):
            settings = gen_settings(rnd, "reactive")
            mm = gen_run(rnd, "reactive", 1, 60)                   # ModelManager run with feedback
            self.assertEqual(mm.settings["strategy"], "reactive")
            check_start_rule(self, stats, "reactive", mm.history, mm.decision_names(), phases_before(mm.states))
            history = gen_history(rnd, 1, 40)                      # no-feedback decider
            if i % 5 == 0:                                         # a stream with no removal never starts
                for o in history:
                    o["removed"] = []
                stats["no_removal_streams"] += 1
            decisions, phases = nofb(settings, history)
            check_start_rule(self, stats, "reactive", history, decisions, phases)
            if i % 5 == 0:
                self.assertNotIn("start", decisions)

        run_cases(self, check)
        require(self, stats, "starts", "trigger_off", "trigger_on", "no_removal_streams")

    def test_property_06(self):
        """Property 6: `prepared` starts only on a raised signal.
        Forward: every `start` is in a tick whose leading_signal is True, none before the first signal
        tick. Converse: signal True and phase off decides `start`. No signal, no start.
        **Validates: Requirements 1.4, 7.17**
        """
        stats = Counter()

        def quiet_obs(rnd, t):
            return calm_obs(rnd, t, 7, rnd.choice([[], [], ["n1"]]), rand_standby(rnd))

        def check_stream(history, decisions, phases, quiet):
            check_start_rule(self, stats, "prepared", history, decisions, phases)
            signals = [standby.leading_signal(history[:k + 1])[0] for k in range(len(decisions))]
            first_signal = signals.index(True) if True in signals else None
            starts = [k for k, d in enumerate(decisions) if d == "start"]
            if quiet:
                self.assertFalse(any(signals))
                stats["quiet_ticks"] += len(signals)
            if first_signal is None:
                self.assertEqual(starts, [])
            else:
                self.assertTrue(not starts or starts[0] == first_signal, (starts, first_signal))  # first start at first signal
                stats["first_signal_start"] += bool(starts)
                stats["later_starts"] += max(len(starts) - 1, 0)

        def check(rnd, i):
            settings = gen_settings(rnd, "prepared")
            mm = gen_run(rnd, "prepared", 1, 60)                # ModelManager run with feedback
            self.assertEqual(mm.settings["strategy"], "prepared")
            check_stream(mm.history, mm.decision_names(), phases_before(mm.states), False)
            stats["mm_starts"] += mm.starts
            quiet = i % 4 == 0                                  # no-feedback decider; every 4th stream has no signal
            stats["quiet_streams"] += quiet
            history = ([quiet_obs(rnd, 0.25 * k) for k in range(rnd.randint(1, 40))]
                       if quiet else gen_history(rnd, 1, 40))
            check_stream(history, *nofb(settings, history), quiet)

        run_cases(self, check)
        require(self, stats, "starts", "mm_starts", "trigger_off", "trigger_on", "first_signal_start",
                "later_starts", "quiet_streams", "quiet_ticks")

    def test_property_07(self):
        """Property 7: At most one standby process.
        All four strategies: model process count never exceeds 1; no `start` while the phase is not
        off; a `stop` lies between two starts (also in no-feedback streams).
        **Validates: Requirements 1.8, 7.14**
        """
        stats, strategies = Counter(), set()

        def trigger_obs(rnd, t):
            # trigger-heavy tick: removal and/or an unhealthy in-service node, often a high line
            obs = gen_obs(rnd, t)
            obs["in_service"] = sorted(rnd.sample(CORE, rnd.randint(2, 4)))
            if rnd.random() < 0.7:
                obs["removed"] = sorted(rnd.sample(CORE, rnd.randint(1, 2)))
            if rnd.random() < 0.5:
                obs["health"][rnd.choice(obs["in_service"])] = False
            if rnd.random() < 0.5:
                for n in CORE:
                    obs["waiting"][n] = rnd.randint(standby.LINE_HIGH, 20)
            return obs

        def check_stream(strategy, history, decisions, phases, nofb_run):
            check_start_rule(self, stats, strategy, history, decisions, phases)   # no start with a standby present
            start_open = False
            for k, decision in enumerate(decisions):
                if decision == "start":
                    self.assertFalse(start_open, (strategy, k))         # a stop lies between two starts
                    start_open = True
                elif decision == "stop":
                    start_open = False
            stats["nofb_multi_start"] += nofb_run and decisions.count("start") > 1

        def check(rnd, i):
            strategy = standby.STRATEGIES[i % 4]
            strategies.add(strategy)
            kind = (i // 4) % 3
            settings = gen_settings(rnd, strategy)
            if kind == 0:
                core = gen_history(rnd, 1, 60)
            elif kind == 1:      # long run
                core = gen_history(rnd, 100, 200)
            else:                # trigger-heavy run
                core = [trigger_obs(rnd, 0.25 * k) for k in range(rnd.randint(30, 150))]
                stats["heavy"] += 1
            stats["long"] += len(core) > 2 * standby.CALM_TICKS
            script = None if i % 2 else (lambda k: rnd.random() < 0.5)
            mm = ModelManager(settings, work_ok_script=script)
            mm.run(core)
            procs = 0
            for k, decision in enumerate(mm.decision_names()):
                self.assertEqual(mm.rotation[k][2], procs > 0, (strategy, k))   # model agrees with decisions
                procs += {"start": 1, "stop": -1}.get(decision, 0)
                self.assertTrue(0 <= procs <= 1, (strategy, k, procs))
            check_stream(strategy, mm.history, mm.decision_names(), phases_before(mm.states), False)
            stats["multi_cycle"] += mm.starts >= 2 and "stop" in mm.decision_names()

            # no-feedback decider: random standby fields (alive flips cause stops and restarts)
            history = [dict(o, standby=rand_standby(rnd)) for o in core]
            check_stream(strategy, history, *nofb(settings, history), True)

        run_cases(self, check)
        self.assertEqual(strategies, set(standby.STRATEGIES))
        require(self, stats, "multi_cycle", "trigger_on", "starts", "long", "heavy", "nofb_multi_start")

    def test_property_08(self):
        """Property 8: A standby joins only when it is ready, and receives no user traffic before.
        Reference count since the last `start`: a tick with health True and work_ok not False adds 1,
        any other resets to 0. `join` needs count >= readmit_passes and work_ok True; when ready while
        warming the decision is `join` (stop may take precedence). In ModelManager runs there is no
        user traffic at or before the join tick, none in warm-up, and no join before WARM_TICKS after
        the start. The manager's work probe is not user traffic: a probe tick is never in rotation.
        **Validates: Requirements 1.9, 1.10, 1.15, 7.15**
        """
        # Feature: verified-adaptive-resilience, Property 8: A standby joins only when it is ready
        stats, passes = Counter(), set()

        def check_stream(settings, history, decisions, mm=None):
            need = settings["readmit_passes"]
            phase, count, start_tick = "off", 0, None
            for k, decision in enumerate(decisions):
                sb = history[k]["standby"]
                ready = False
                if phase == "warming":
                    if sb["health"] is True and sb["work_ok"] is not False:
                        count += 1
                    else:
                        stats["resets"] += count > 0
                        count = 0
                    ready = count >= need and sb["work_ok"] is True
                if ready and decision != "join":
                    self.assertEqual(decision, "stop", (k, count, need))   # only stop may take precedence
                if decision == "join":
                    self.assertEqual(phase, "warming", k)                  # preceded by a start
                    self.assertTrue(ready, (k, count, need, sb))
                    self.assertGreaterEqual(count, need)
                    self.assertIs(sb["work_ok"], True)                     # one correct real work request
                    for j in range(k - need + 1, k + 1):                   # consecutive passes ending now
                        self.assertGreater(j, start_tick)
                        self.assertIs(history[j]["standby"]["health"], True, j)
                        self.assertIsNot(history[j]["standby"]["work_ok"], False, j)
                    stats["joins"] += 1
                    passes.add(need)
                    if mm is not None:
                        self.assertGreaterEqual(k - start_tick, WARM_TICKS + need - 1, k)   # never in warm-up
                        stats["warm_checked"] += 1
                if decision == "start":
                    phase, count, start_tick = "warming", 0, k
                elif decision == "join":
                    phase = "serving"
                elif decision == "stop":
                    phase, count = "off", 0
            return decisions.count("join")

        def check(rnd, i):
            kind = i % 5
            strategy = rnd.choice(("always_on", "reactive", "prepared"))
            if kind in (0, 1):    # model runs with feedback; trouble present, work check sometimes fails
                settings = gen_settings(rnd, strategy)
                script = None if kind == 0 else (lambda k: rnd.random() < 0.8)
                core = gen_history(rnd, 1, 80)
            elif kind == 2:       # work check always fails: never joins
                settings = gen_settings(rnd, strategy)
                script = lambda k: False
                core = gen_history(rnd, 20, 80)
            elif kind == 3:       # long calm always_on run so joins happen with every readmit_passes
                settings = gen_settings(rnd, "always_on")
                script = lambda k: rnd.random() < 0.9
                core = [calm_obs(rnd, 0.25 * k, 1) for k in range(rnd.randint(30, 90))]
            else:                 # any strategy, any script
                settings = gen_settings(rnd)
                script = rnd.choice([None, lambda k: False, lambda k: rnd.random() < 0.7])
                core = gen_history(rnd, 1, 80)
            mm = ModelManager(settings, work_ok_script=script)
            mm.run(core)
            decisions = mm.decision_names()
            joins = check_stream(settings, mm.history, decisions, mm)
            if kind == 2:
                self.assertEqual(joins, 0)
                stats["never_join"] += mm.starts > 0
            # no user traffic to an unverified standby; the manager's probe is not user traffic
            joined = False
            for k, d in enumerate(decisions):
                got = mm.traffic[k][1]
                if mm.history[k]["standby"]["work_ok"] is not None:
                    self.assertFalse(mm.rotation[k][1], k)        # a probe tick never has it in rotation
                if not joined:
                    self.assertFalse(got, (k, d))                 # zero user traffic before join takes effect
                    self.assertFalse(mm.rotation[k][1], k)
                if d == "join":
                    joined = True
                    stats["mm_joins"] += 1
                    self.assertFalse(got, k)                      # none at the join tick either
                elif d in ("start", "stop"):
                    joined = False
                elif joined:
                    self.assertTrue(mm.rotation[k][1], k)         # in rotation from the tick after the join
                    self.assertTrue(got, k)

            # no-feedback streams: random standby fields, and a mostly-healthy variant that can join
            history = gen_history(rnd, 1, 60)
            if i % 2:
                for o in history:
                    o["standby"] = rand_standby(rnd, 0.97, 0.85, (True, True, None, False))
            stats["nofb_joins"] += check_stream(settings, history, nofb(settings, history)[0])

        run_cases(self, check)
        self.assertEqual(passes, {1, 2, 3, 4})
        require(self, stats, "joins", "mm_joins", "nofb_joins", "resets", "never_join", "warm_checked")


class PolicyFiles(unittest.TestCase):
    def test_every_policy_and_example_file_is_valid(self):
        paths = sorted(glob.glob(os.path.join(ROOT, "apps", "pool", "policies", "*.json"))
                       + glob.glob(os.path.join(ROOT, "apps", "pool", "examples", "*.json")))
        self.assertGreaterEqual(len(paths), 3)
        for path in paths:
            with open(path) as f:
                policy = json.load(f)
            self.assertIsNone(pool.policy_problem(policy), path)


if __name__ == "__main__":
    unittest.main()
