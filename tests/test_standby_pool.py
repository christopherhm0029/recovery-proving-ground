# Pool-side standby tests for task 5 (properties 14 and 15 of design.md: `standby` validation and opt-in).
# Reuses the scaffold in test_standby.py (run_cases, require); stdlib only.
# Run: python3 -m unittest tests.test_standby_pool -v
import ast
import json
import os
import socket
import sys
import unittest
from unittest import mock
from collections import Counter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_standby as scaffold  # noqa: E402  (module alias: StandbyProperties is not rerun here)
pool = scaffold.pool
NAMES = ("none", "always_on", "reactive", "prepared")
NEAR = ["Prepared", "NONE", "Always_On", "REACTIVE", " none", "none ", "\tprepared", "reactive\n", "always-on",
        "alwayson", "always_on_", "prepare", "prepared1", "nonee", "", " ", "null", "None", "on", "standby"]
NON_STRINGS = [None, 0, 1, 2.5, [], ["none"], {}, {"none": 1}, True, False, b"none", ("none",)]


def valid_base(rnd):
    """A policy valid per pool.policy_problem: the four existing keys with in-range values."""
    base = {k: rnd.randint(lo, hi) for k, (lo, hi) in pool.POLICY_KEYS.items()}
    base["confirm_with_request"] = rnd.choice([True, False])
    return base


def broken_base(rnd):
    """A base policy with exactly one setting out of range or of the wrong type."""
    base = valid_base(rnd)
    key = rnd.choice(["max_out", "strikes", "readmit_passes", "confirm_with_request"])
    if key == "confirm_with_request":
        base[key] = rnd.choice([0, 1, "true", None])
    else:
        lo, hi = pool.POLICY_KEYS[key]
        base[key] = rnd.choice([lo - 1, hi + 1, -5, 99, 1.0, "3", None, True])
    return base


def bad_standby(rnd):
    """A standby value that is not one of the four names: near-miss string, random string, or non-string."""
    kind = rnd.choice(["near", "random", "case", "space", "non"])
    if kind == "near":
        return rnd.choice(NEAR)
    if kind == "random":
        return "".join(rnd.choice("abcdefghijklmnopqrstuvwxyz_ -") for _ in range(rnd.randint(0, 12)))
    if kind == "case":
        name = rnd.choice(NAMES)
        s = "".join(c.upper() if rnd.random() < 0.5 else c for c in name)
        return s if s not in NAMES else s.upper()
    if kind == "space":
        return rnd.choice([" ", "\t", "\n", ""]) + rnd.choice(NAMES) + rnd.choice([" ", "\t", "\n", "\u00a0"])
    return rnd.choice(NON_STRINGS)


class StandbyPoolProperties(unittest.TestCase):
    def test_property_14(self):
        """Validation accepts exactly the four names; bad values name `standby`; omitting it changes nothing."""
        stats = Counter()

        def case(rnd, i):
            base = valid_base(rnd)
            self.assertIsNone(pool.policy_problem(base))
            stats["omitted"] += 1
            name = rnd.choice(NAMES)
            self.assertIsNone(pool.policy_problem(dict(base, standby=name)), name)
            stats["accepted"] += 1
            bad = bad_standby(rnd)
            if bad in NAMES and isinstance(bad, str):
                return
            msg = pool.policy_problem(dict(base, standby=bad))
            self.assertIsNotNone(msg, repr(bad))
            self.assertIn("standby", msg, repr(bad))
            stats["rejected_str" if isinstance(bad, str) else "rejected_other"] += 1
            if bad == "":
                stats["empty"] += 1
            # standby never rescues an invalid base, and absence gives the same answer as before
            broken = broken_base(rnd)
            before = pool.policy_problem(broken)
            self.assertIsNotNone(before, repr(broken))
            for value in (name, bad):
                self.assertIsNotNone(pool.policy_problem(dict(broken, standby=value)), repr((broken, value)))
            stats["invalid_base"] += 1

        executed = scaffold.run_cases(self, case)
        self.assertGreaterEqual(executed, 1000)
        scaffold.require(self, stats, "omitted", "accepted", "rejected_str", "rejected_other", "empty", "invalid_base")

    def test_property_15(self):
        """Without `standby` tick_extras is {} and decide() is unaffected; with it, exactly the design's keys."""
        stats = Counter()

        def case(rnd, i):
            args = gen_tick_args(rnd)
            plain = gen_policy(rnd, False)
            self.assertEqual(scaffold.standby.tick_extras(plain, *args), {})
            stats["absent"] += 1
            on = gen_policy(rnd, True)
            extras = scaffold.standby.tick_extras(on, *args)
            self.assertTrue(extras)
            self.assertEqual(set(extras), EXTRA_KEYS)
            self.assertEqual((extras["signal"], extras["calm"], extras["done_f"], extras["ok_f"]),
                             (bool(args[1]), args[2], args[3], args[4]))
            stats["present"] += 1
            if pool.policy_problem(plain) is None:       # decide() ignores `standby`
                fails = {n: rnd.randint(0, 4) for n in pool.NODES}
                passes = {n: rnd.randint(0, 4) for n in pool.NODES}
                ins = sorted(rnd.sample(sorted(pool.NODES), rnd.randint(0, 4)))
                wf = set(rnd.sample(sorted(pool.NODES), rnd.randint(0, 2)))
                with_sb = dict(plain, standby=rnd.choice(NAMES))
                a = pool.decide(plain, list(ins), fails, passes, wf)
                b = pool.decide(with_sb, list(ins), fails, passes, wf)
                self.assertEqual(a, b)
                stats["decide"] += 1

        executed = scaffold.run_cases(self, case)
        self.assertGreaterEqual(executed, 1000)
        scaffold.require(self, stats, "absent", "present", "decide")
        OptInChecks.check_all(self)     # pool.py structure: field sets and guards (source and recorded logs)


POOL_SRC = os.path.join(scaffold.ROOT, "apps", "pool", "pool.py")
EXTRA_KEYS = {"standby", "signal", "calm", "done_f", "ok_f"}
TICK_NOW = {"done", "health", "in_service", "kind", "ok", "scenario", "t", "waiting"}   # ts is added by the writer
END_NOW = {"failures", "kind", "min_nodes_in_service", "ok", "ok_during_fault", "ok_pct_during_fault",
           "readmissions", "removals", "scenario", "sent", "sent_during_fault"}
START_NOW = {"baseline_s", "fault", "fault_s", "faulty_nodes", "health_check", "kind", "load_pct", "nodes",
             "policy", "requests_per_second", "scenario", "title"}
NEW_NAMES = {"standby", "signal", "calm", "done_f", "ok_f", "standby_strategy", "standby_warmup_s",
             "standby_node_seconds", "serving_below_four_s", "first_serving_after_fault_s", "signals",
             "signals_before_fault"}
VALIDATION_ONLY = {"policy_problem", "check_standby_port"}   # read the key, write nothing


def gen_policy(rnd, with_standby):
    """A policy dict: valid or not, with random unrelated keys; `standby` present only if asked."""
    pol = valid_base(rnd) if rnd.random() < 0.7 else broken_base(rnd)
    for _ in range(rnd.randint(0, 3)):
        pol[rnd.choice(["note", "Standby", "standby_", "signal", "x"])] = rnd.choice([1, "a", None, [1]])
    if rnd.random() < 0.2:
        pol.pop(rnd.choice(sorted(pol)))
    pol.pop("standby", None)
    if with_standby:
        pol["standby"] = rnd.choice(NAMES + tuple(bad_standby(rnd) for _ in range(1)))
    return pol


def gen_tick_args(rnd):
    """Random tick data for tick_extras (observation may be None or partial)."""
    obs = rnd.choice([None, {}, {"state": rnd.choice(["off", "warming", "serving"]), "passes": rnd.randint(0, 5),
                                "health": rnd.random() < 0.5, "waiting": rnd.choice([None, rnd.randint(0, 20)])}])
    return obs, rnd.random() < 0.5, rnd.randint(0, 30), rnd.randint(0, 50), rnd.randint(0, 50)


def dict_keys(node):
    """Keys of a dict display (constant strings) or of dict(base, k=v...) keywords."""
    if isinstance(node, ast.Dict):
        return {k.value for k in node.keys if isinstance(k, ast.Constant)}
    return {k.arg for k in node.keywords if k.arg}


def guarded(chain, src):
    """True if the node sits in a standby-only branch: if/while on sbr or "standby" in policy, or standby code."""
    for anc in chain:
        if isinstance(anc, ast.ClassDef) and anc.name == "StandbyRun":
            return True
        if isinstance(anc, ast.FunctionDef) and (anc.name == "flush_standby" or anc.name in VALIDATION_ONLY):
            return True
        if isinstance(anc, (ast.If, ast.IfExp, ast.While)):
            test = ast.get_source_segment(src, anc.test) or ""
            if test.strip() in ("sbr", "sbr and not final") or '"standby" in policy' in test:
                return True
    return False


class OptInChecks:
    """Structure of pool.py (no process started): which keys are written, and only under the standby guard.
    Not collected as tests; test_property_15 calls check_all so the suite keeps one test per property."""

    def __getattr__(self, name):
        # assertEqual and friends come from the running test case
        return getattr(self.outer, name)

    @classmethod
    def check_all(cls, outer):
        me = cls()
        me.outer = outer
        with open(POOL_SRC) as f:
            me.src = f.read()
        me.tree = ast.parse(me.src)
        for name in ("literal_field_sets_equal_todays", "new_names_only_in_standby_branches",
                     "tick_extras_call_is_guarded", "recorded_legacy_logs_have_todays_sets"):
            getattr(me, "check_" + name)()

    def run_scenario_dicts(self):
        fn = next(n for n in ast.walk(self.tree) if isinstance(n, ast.FunctionDef) and n.name == "run_scenario")
        found = {}
        for node in ast.walk(fn):
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                if node.targets[0].id in ("start", "tk", "summary", "end"):
                    found[node.targets[0].id] = node.value
        return found

    def check_literal_field_sets_equal_todays(self):
        d = self.run_scenario_dicts()
        self.assertEqual(dict_keys(d["tk"]), TICK_NOW)
        self.assertEqual(dict_keys(d["start"]), START_NOW)
        self.assertEqual(dict_keys(d["summary"]) | dict_keys(d["end"]), END_NOW)

    def check_new_names_only_in_standby_branches(self):
        parents, hits = {}, []
        for node in ast.walk(self.tree):
            for child in ast.iter_child_nodes(node):
                parents[child] = node
        for node in ast.walk(self.tree):
            name = None
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                par = parents[node]
                if isinstance(par, ast.Expr) or isinstance(par, ast.Compare):   # docstring; the guard test itself
                    continue
                if node.value in NEW_NAMES or node.value.startswith("standby_"):
                    name = node.value
            elif isinstance(node, ast.keyword) and node.arg and (node.arg in NEW_NAMES or node.arg.startswith("standby_")):
                name = node.arg
            if name is None:
                continue
            chain, cur = [], node
            while cur in parents:
                cur = parents[cur]
                chain.append(cur)
            hits.append(name)
            line = getattr(node, "lineno", getattr(parents[node], "lineno", 0))
            self.assertTrue(guarded(chain, self.src), "unguarded %r at pool.py line %d" % (name, line))
        self.assertTrue({"standby_strategy", "standby_node_seconds", "signals", "signal"} <= set(hits))
        self.assertTrue(any(h.startswith("standby_") for h in hits))

    def check_tick_extras_call_is_guarded(self):
        calls = [n for n in ast.walk(self.tree) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "tick_extras"]
        self.assertEqual(len(calls), 1)
        parents = {c: p for p in ast.walk(self.tree) for c in ast.iter_child_nodes(p)}
        chain, cur = [], calls[0]
        while cur in parents:
            cur = parents[cur]
            chain.append(cur)
        self.assertTrue(guarded(chain, self.src))

    def check_recorded_legacy_logs_have_todays_sets(self):
        want = {"tick": TICK_NOW | {"ts"}, "scenario_end": END_NOW | {"ts"}, "scenario_start": START_NOW | {"ts"}}
        for name in ("naive", "cap", "never-remove"):
            seen = {}
            with open(os.path.join(scaffold.ROOT, "evidence", "pool-%s.jsonl" % name)) as f:
                for line in f:
                    d = json.loads(line)
                    if d.get("kind") in want:
                        self.assertEqual(set(d), want[d["kind"]], (name, d["kind"]))
                        seen[d["kind"]] = True
            self.assertEqual(set(seen), set(want), name)


class FakeProc:
    """Stands in for a node process: no real process, nothing listens."""
    pid = 4242

    def poll(self):
        return None

    def kill(self):
        pass

    def terminate(self):
        pass

    def wait(self, timeout=None):
        return 0


def fake_get(port, path, timeout):
    """Stands in for pool.get: every node healthy, idle, and answering /work/n with n*n."""
    if path.startswith("/work/"):
        return 200, str(int(path.rsplit("/", 1)[1]) ** 2)
    return 200, "0"


SMALL = {"id": "T", "title": "tiny", "fault": "false_health", "faulty_nodes": 0, "load_pct": 5,
         "health": "shallow", "baseline_s": 0.3, "fault_s": 0.3}
SWEEP = {"max_out": 1, "confirm_with_request": True, "strikes": 2, "readmit_passes": 2}


class PoolStandby(unittest.TestCase):
    """Integration: busy port 8815, failed standby launch, and the five new policy files."""

    def hold_port(self):
        sock = socket.socket()
        self.addCleanup(sock.close)
        try:
            sock.bind(("127.0.0.1", 8815))
            sock.listen(32)               # unaccepted probes queue up; keep room for every check
        except OSError as e:
            self.skipTest("port 8815 is already in use by something else: %s" % e)

    def test_busy_port_raises_before_any_process_starts(self):
        self.hold_port()
        for name in ("always_on", "reactive", "prepared"):
            with mock.patch.object(pool.subprocess, "Popen") as popen:
                with self.assertRaises(pool.StandbyPortBusy) as cm:
                    pool.run_scenario(dict(SWEEP, standby=name), SMALL, lambda e: None)
            self.assertIn("8815", str(cm.exception))
            self.assertEqual(popen.call_count, 0, name)

    def test_busy_port_is_ignored_for_none_and_for_no_standby(self):
        self.hold_port()
        pool.check_standby_port(dict(SWEEP, standby="none"))
        pool.check_standby_port(dict(SWEEP))

    def test_failed_standby_launch_writes_start_then_zero_length_stop(self):
        lines, popens = [], []

        def popen(argv, *a, **k):
            popens.append(argv)
            if str(pool.PORTS["n5"]) in argv:
                raise OSError("no such file")
            return FakeProc()

        with mock.patch.object(pool.subprocess, "Popen", popen), mock.patch.object(pool, "get", fake_get):
            pool.run_scenario(dict(SWEEP, standby="always_on"), SMALL, lines.append)
        self.assertTrue(any(str(pool.PORTS["n5"]) in a for a in popens))   # the n5 launch was attempted
        core = [a for a in popens if str(pool.PORTS["n5"]) not in a]
        self.assertEqual(len(core), len(pool.NODES))            # core nodes started as usual
        kinds = [ln["kind"] for ln in lines]
        i = kinds.index("standby_start")
        start, stop = lines[i], lines[i + 1]
        self.assertIs(start["ok"], False)
        self.assertIn("error", start)
        self.assertEqual(stop["kind"], "standby_stop")
        self.assertEqual(stop["seconds"], 0.0)
        self.assertEqual(stop["started_t"], start["t"])
        self.assertEqual(stop["left_rotation_t"], start["t"])
        self.assertEqual(stop["t"], start["t"])
        self.assertLess(i, kinds.index("scenario_end"))
        ticks = [ln for ln in lines if ln["kind"] == "tick"]
        self.assertTrue(ticks)
        self.assertTrue(all(ln["in_service"] == sorted(pool.NODES) for ln in ticks))
        self.assertEqual([ln for ln in lines if ln["kind"] in ("remove", "readmit")], [])

    def test_five_new_policy_files_exist_and_are_valid(self):
        names = ["policies/sweep-none.json", "policies/sweep-always_on.json", "policies/sweep-reactive.json",
                 "policies/sweep-prepared.json", "examples/standby-prepared.json"]
        for rel in names:
            with open(os.path.join(scaffold.ROOT, "apps", "pool", rel)) as f:
                policy = json.load(f)
            self.assertIsNone(pool.policy_problem(policy), rel)
            self.assertIn(policy.get("standby"), pool.STANDBY_STRATEGIES, rel)


if __name__ == "__main__":
    unittest.main()
