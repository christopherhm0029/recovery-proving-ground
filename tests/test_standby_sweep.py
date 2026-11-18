# Tests for apps/pool/sweep.py (task 9, part one): properties 18, 19 and 20 of design.md and SweepTool examples.
# Reuses the scaffold in test_standby.py (run_cases, require, SEED); stdlib only. No pool process, no fixed port:
# pool.run_scenario is replaced by a fake, and every file is written in a temporary directory.
# Run: /usr/bin/python3 -m unittest tests.test_standby_sweep -v
import hashlib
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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_standby as scaffold  # noqa: E402  (also puts apps/pool on sys.path)
import sweep  # noqa: E402

RELS = ("better", "worse", "tied")
OPPOSITE = {"better": "worse", "worse": "better", "tied": "tied"}


def ref_relation(a, b, tol, higher):
    """Independent restatement of the tie rule, in hundredths, with never larger than any number."""
    if a is None and b is None:
        return "tied"
    if a is None or b is None:
        larger = a is None
    else:
        if abs(round(a * 100) - round(b * 100)) <= round(tol * 100):
            return "tied"
        larger = a > b
    return "better" if larger == higher else "worse"


def gen_run(sid, strategy, k, ok_pct, start=None, join=None, stop=None):
    """A raw sweep file's lines in pool.py's shapes: ticks every 0.25 s, fault at 3.0 s (C: n1 dies at 11.0 s)."""
    lines = [{"kind": "sweep_run", "exploratory": True, "verdict": None, "incident": None, "version": 1,
              "strategy": strategy, "scenario": sid, "repeat": k},
             {"kind": "scenario_start", "scenario": sid, "standby_strategy": strategy}]
    ticks = [round(i * 0.25, 2) for i in range(77)]
    during = [t for t in ticks if t >= 3.0]
    ok_total = round(ok_pct * 10 * len(during) / 100)
    events = [(3.0, {"kind": "fault", "scenario": sid, "t": 3.0, "fault": "slow"})]
    if sid == "C":
        events += [(11.0, {"kind": "fault", "scenario": sid, "t": 11.0, "fault": "dead"}),
                   (11.5, {"kind": "remove", "scenario": sid, "t": 11.5, "node": "n1"})]
    if start is not None:
        events += [(start, {"kind": "standby_start", "scenario": sid, "t": start, "ok": True})]
        if join is not None:
            events += [(join, {"kind": "standby_join", "scenario": sid, "t": join})]
        events += [(stop, {"kind": "standby_stop", "scenario": sid, "t": stop, "started_t": start,
                           "seconds": round(stop - start, 2)})]
    events.sort(key=lambda e: e[0])
    for t in ticks:
        while events and events[0][0] <= t:
            lines.append(events.pop(0)[1])
        state = "off"
        if start is not None and start <= t < stop:
            state = "serving" if join is not None and t >= join else "warming"
        done = 10 if t >= 3.0 else 0
        ok = min(done, max(0, ok_total))
        ok_total -= ok
        in_service = ["n2", "n3", "n4"] if sid == "C" and t >= 11.5 else ["n1", "n2", "n3", "n4"]
        lines.append({"kind": "tick", "scenario": sid, "t": t, "in_service": in_service,
                      "standby": {"state": state}, "done_f": done, "ok_f": ok})
    lines += [ev for _, ev in events]
    lines.append({"kind": "scenario_end", "scenario": sid})
    return lines


# Per strategy: (availability, start, join, stop) giving well separated cost, gap and first-serving values.
PLAN = {"none": (86.5, None, None, None), "always_on": (90.0, -3.7, -0.5, 19.2),
        "reactive": (87.0, 11.5, 15.0, 19.2), "prepared": (88.5, 3.5, 7.0, 19.2)}


class Workdir(unittest.TestCase):
    """A temporary evidence/ and docs/data/ for sweep.py, restored afterwards."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        saved = (sweep.EVIDENCE, sweep.DATA, sweep.DESIGN)
        self.addCleanup(lambda: setattr(sweep, "EVIDENCE", saved[0]) or setattr(sweep, "DATA", saved[1])
                        or setattr(sweep, "DESIGN", saved[2]))
        sweep.EVIDENCE = os.path.join(self.dir, "evidence")
        sweep.DATA = os.path.join(self.dir, "docs", "data")
        os.makedirs(sweep.EVIDENCE)

    def write_logs(self, availability=None):
        # 24 generated raw files; availability(sid, strategy, k) may override the planned value.
        for k in sweep.REPEATS:
            for sid in ("C", "D"):
                for s in sweep.STRATEGIES:
                    ok, start, join, stop = PLAN[s]
                    if sid == "D" and s == "reactive":
                        start = join = stop = None
                    if availability:
                        ok = availability(sid, s, k)
                    with open(os.path.join(sweep.EVIDENCE, sweep.file_name(1, s, sid, k)), "w") as f:
                        f.write("".join(json.dumps(ln) + "\n" for ln in gen_run(sid, s, k, ok, start, join, stop)))

    def files(self):
        return sorted(os.listdir(sweep.EVIDENCE))


class SweepProperties(unittest.TestCase):
    """Properties 18, 19 and 20."""

    def test_property_18(self):
        """Property 18: ordering is reproducible only when every pair agrees in every repeat."""
        stats = scaffold.Counter()

        def case(rnd, i):
            tol = rnd.choice((0.5, 1.0, 2.0))
            higher = rnd.random() < 0.5
            base = round(rnd.uniform(0, 20), 2)
            values = {}
            for s in sweep.STRATEGIES:
                centre = base + rnd.choice((0, 0, tol, 3 * tol, -3 * tol))
                values[s] = [None if rnd.random() < 0.08 else round(centre + rnd.choice((0, 0, 0.01, -0.01,
                                                                                          tol, tol + 0.01)), 2)
                             for _ in sweep.REPEATS]
            pairs, ok = sweep.ordering(values, tol, higher)
            names = sorted(values)
            self.assertEqual(len(pairs), 6)
            expected_ok = True
            for x, a in enumerate(names):
                for b in names[x + 1:]:
                    rels = [ref_relation(p, q, tol, higher) for p, q in zip(values[a], values[b])]
                    self.assertEqual(pairs[(a, b)], rels, (a, b, values, tol))
                    for p, q, r in zip(values[a], values[b], rels):
                        self.assertIn(r, RELS)
                        self.assertEqual(sweep.relation(q, p, tol, higher), OPPOSITE[r])
                    expected_ok = expected_ok and len(set(rels)) == 1
            self.assertEqual(ok, expected_ok)
            shuffled = dict(rnd.sample(list(values.items()), len(values)))      # listing order does not matter
            self.assertEqual(sweep.ordering(shuffled, tol, higher), (pairs, ok))
            stats["reproducible" if ok else "not reproducible"] += 1
            stats["tied"] += sum(r == "tied" for rels in pairs.values() for r in rels)
            stats["never"] += sum(v is None for vs in values.values() for v in vs)

        scaffold.run_cases(self, case)
        scaffold.require(self, stats, "reproducible", "not reproducible", "tied", "never")

    def test_property_19(self):
        """Property 19: the reactive consistency check is symmetric and tolerance-bound (1.0 s)."""
        stats = scaffold.Counter()

        def case(rnd, i):
            warmup, detection = 3.0, round(rnd.uniform(-0.3, 2.0), 2)
            offset = rnd.choice((0.0, 0.99, 1.0, 1.01, round(rnd.uniform(0, 3), 2)))
            for sign in (1, -1):                       # above and below the sum by the same amount
                shortfall = round(warmup + detection + sign * offset, 2)
                diff, ok = sweep.h5_check(shortfall, warmup, detection)
                cents = abs(round(shortfall * 100) - round((warmup + detection) * 100))
                self.assertEqual(ok, cents <= 100, (shortfall, warmup, detection))
                self.assertAlmostEqual(diff, cents / 100.0, places=6)
                stats["consistent" if ok else "inconsistent"] += 1
                stats["at 1.0"] += cents == 100

        scaffold.run_cases(self, case)
        scaffold.require(self, stats, "consistent", "inconsistent", "at 1.0")

    def test_property_20(self):
        """Property 20: raw sweep file names are unique and never start with selftest- or demo-."""
        seen = {}

        def case(rnd, i):
            t = (rnd.randint(1, 99), rnd.choice(sweep.STRATEGIES), rnd.choice(("C", "D")), rnd.randint(1, 9))
            name = sweep.file_name(*t)
            self.assertFalse(name.startswith("selftest-") or name.startswith("demo-"), name)
            self.assertTrue(name.startswith("standby-sweep-v") and name.endswith(".jsonl"))
            self.assertEqual(seen.setdefault(name, t), t)          # a name belongs to one tuple only

        scaffold.run_cases(self, case)
        self.assertGreater(len(seen), 500)
        names = [sweep.file_name(1, s, sc, k) for s in sweep.STRATEGIES for sc in ("C", "D") for k in sweep.REPEATS]
        self.assertEqual(len(set(names)), 24)
        r = subprocess.run(["git", "-C", scaffold.ROOT, "check-ignore"] + ["evidence/" + n for n in names],
                           capture_output=True)
        self.assertEqual(r.stdout, b"")                            # none is ignored by .gitignore


class SweepTool(Workdir):
    """Example tests: run with a fake pool, refusals, table and publish on generated logs."""

    def fake(self, calls, busy_at=None):
        def run_scenario(policy, sc, emit):
            calls.append((policy["standby"], sc["id"]))
            if busy_at is not None and len(calls) == busy_at:
                raise sweep.pool.StandbyPortBusy("standby port 8815 is already in use")
            emit({"kind": "scenario_start", "scenario": sc["id"]})
            emit({"kind": "scenario_end", "scenario": sc["id"]})
            return {}
        return run_scenario

    def run_sweep(self, calls, busy_at=None):
        with mock.patch.object(sweep.pool, "run_scenario", self.fake(calls, busy_at)), redirect_stdout(StringIO()):
            return sweep.main(["run"])

    def test_run_writes_24_exploratory_files_interleaved_by_repeat(self):
        calls = []
        self.assertEqual(self.run_sweep(calls), 0)
        self.assertEqual(len(self.files()), 24)
        self.assertEqual(calls[:8], [(s, sc) for sc in ("C", "D") for s in sweep.STRATEGIES])
        self.assertEqual(calls[8:16], calls[:8])                   # repeat 2 follows all of repeat 1
        with open(os.path.join(sweep.EVIDENCE, sweep.file_name(1, "prepared", "C", 2))) as f:
            first = json.loads(f.readline())
        self.assertEqual((first["kind"], first["exploratory"], first["verdict"], first["incident"]),
                         ("sweep_run", True, None, None))
        self.assertEqual((first["strategy"], first["scenario"], first["repeat"], first["policy"]["standby"]),
                         ("prepared", "C", 2, "prepared"))
        with open(sweep.DESIGN, encoding="utf-8") as f:
            self.assertEqual(first["prereg_sha256"], sweep.prereg_hash(f.read()))
        with open(sweep.SCENARIOS, "rb") as f:
            self.assertEqual(first["config_sha256"], hashlib.sha256(f.read()).hexdigest())
        self.assertEqual(first["git_head"], sweep.git("rev-parse", "HEAD").strip())

    def test_refuses_to_overwrite_and_writes_nothing(self):
        path = os.path.join(sweep.EVIDENCE, sweep.file_name(1, "none", "D", 3))
        with open(path, "w") as f:
            f.write("keep\n")
        calls = []
        self.assertEqual(self.run_sweep(calls), 1)
        self.assertEqual((calls, self.files()), ([], [os.path.basename(path)]))
        with open(path) as f:
            self.assertEqual(f.read(), "keep\n")

    def test_busy_port_stops_without_writing_that_file(self):
        calls = []
        self.assertEqual(self.run_sweep(calls, busy_at=3), 1)
        self.assertEqual(len(calls), 3)
        self.assertEqual(len(self.files()), 2)                     # runs 1 and 2 only; run 3 wrote nothing

    def test_refuses_when_pre_registration_differs(self):
        copy = os.path.join(self.dir, "design.md")
        with open(sweep.DESIGN, encoding="utf-8") as f:
            text = f.read()
        with open(copy, "w", encoding="utf-8") as f:
            f.write(text.replace("## Sweep_Policy", "## Sweep_Policy\nedited", 1))
        sweep.DESIGN = copy
        calls = []
        self.assertEqual(self.run_sweep(calls), 1)
        self.assertEqual((calls, self.files()), ([], []))

    def test_refuses_without_git(self):
        empty = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, empty, True)
        calls = []
        with mock.patch.dict(os.environ, {"PATH": empty}):
            self.assertEqual(self.run_sweep(calls), 1)
        self.assertEqual((calls, self.files()), ([], []))

    def test_table_prints_32_rows_and_reproducibility_and_writes_nothing(self):
        self.write_logs()
        before = self.files()
        with redirect_stdout(StringIO()) as out:
            verdicts = sweep.table(1)
        text = out.getvalue()
        rows = [ln for ln in text.splitlines() if ln.startswith("| C |") or ln.startswith("| D |")]
        self.assertEqual(len(rows), 32)
        self.assertEqual(self.files(), before)
        self.assertFalse(os.path.exists(sweep.DATA))
        self.assertTrue(all(verdicts.values()), verdicts)         # identical repeats: every ordering reproducible
        self.assertIn("| C | reactive | standby node-seconds | 7.7 | 7.7 | 7.7 | yes |", text)
        self.assertIn("| D | none | seconds to first serving | never | never | never | yes |", text)
        self.assertIn("repeat 1: shortfall 4.00 s, Warm_Up 3.0 + detection 0.50 = 3.50 s, difference 0.50 s: "
                      "consistent", text)
        self.assertIn("Diagnostic (not pre-registered, not used for any ordering or check)", text)
        self.assertIn("- C reactive r1: first serving 12.0, join 12.00", text)

    def test_table_reports_a_flip_as_not_reproducible(self):
        # reactive is 2.5 points above none in repeat 2 only: that pair is tied, tied, better -> not reproducible.
        self.write_logs(lambda sid, s, k: PLAN[s][0] + (2.0 if (s, k) == ("reactive", 2) else 0.0))
        with redirect_stdout(StringIO()) as out:
            verdicts = sweep.table(1)
        self.assertFalse(verdicts[("C", "availability %")])
        self.assertTrue(verdicts[("C", "standby node-seconds")])
        self.assertIn("Not reproducible: the strategies do not differ reproducibly on this metric.", out.getvalue())

    def test_table_refuses_when_a_file_is_missing(self):
        self.write_logs()
        os.remove(os.path.join(sweep.EVIDENCE, sweep.file_name(1, "always_on", "D", 2)))
        with redirect_stdout(StringIO()) as out:
            self.assertEqual(sweep.main(["table"]), 1)
        self.assertIn("missing", out.getvalue())

    def test_publish_copies_bytes_and_indexes_them(self):
        self.write_logs()
        with redirect_stdout(StringIO()):
            self.assertEqual(sweep.main(["publish"]), 0)
        with open(os.path.join(sweep.DATA, "sweep.json")) as f:
            index = json.load(f)
        self.assertEqual(len(index), 24)
        for entry in index:
            with open(os.path.join(sweep.EVIDENCE, entry["file"]), "rb") as f:
                src = f.read()
            with open(os.path.join(sweep.DATA, "sweep", entry["file"]), "rb") as f:
                self.assertEqual(f.read(), src)
            self.assertEqual(entry["sha256"], hashlib.sha256(src).hexdigest())
            self.assertEqual(entry["file"], sweep.file_name(1, entry["strategy"], entry["scenario"], entry["repeat"]))


if __name__ == "__main__":
    unittest.main()
