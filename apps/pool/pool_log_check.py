#!/usr/bin/python3
"""Pool_Log_Checker (A8): recompute standby node-seconds and availability from published pool logs.

    cd apps/pool && /usr/bin/python3 pool_log_check.py        # every pool log in docs/data/runs.json and sweep.json
    /usr/bin/python3 apps/pool/pool_log_check.py --fields REF NEW   # same tick and scenario_end field names (A7)

It only reads. Lines are taken in file order, which is the causal order (tick, remove and readmit lines carry the
time a manager round started; standby and fault lines the time the action happened), so nothing is sorted by `t`.
A log it cannot check fails with a reason; nothing is repaired or filled in. Exit 0 only if every run passes.
"""
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
DATA = os.path.join(ROOT, "docs", "data")
EVIDENCE = os.path.join(ROOT, "evidence")
sys.path.insert(0, HERE)
import standby  # noqa: E402  (recomputation lives in standby.py)

SECONDS_TOL = 0.1      # node-seconds tolerance (requirement 6.8)
POINTS_TOL = 0.1       # availability tolerance in percentage points (requirement 6.9)
CLOCK_SLACK_S = 5.0    # a scenario whose last tick is later than baseline_s + fault_s by more than this is noted (machine sleep)
LEGACY = "legacy, not rechecked: tick lines count by completion, not send time (gap up to 1.9 points)"
STANDBY_LINES = ("standby_start", "standby_stop", "standby_join", "standby_signal")


def uses_standby(mine, end):
    # Owner definition for 6.12: recorded cost above 0, a join or stop line, or a tick with the standby warming/serving.
    if isinstance(end.get("standby_node_seconds"), (int, float)) and end["standby_node_seconds"] > 0:
        return True
    if any(ln.get("kind") in ("standby_join", "standby_stop") for ln in mine):
        return True
    return any(ln.get("kind") == "tick" and (ln.get("standby") or {}).get("state") in ("warming", "serving")
               for ln in mine)


def pairing_problems(mine):
    # Strict start/stop pairing in file order; standby.node_seconds is lenient, a checker must not be.
    problems, open_start, ended = [], None, False
    for ln in mine:
        kind = ln.get("kind")
        if kind == "scenario_end":
            ended = True
        if kind not in ("standby_start", "standby_stop"):
            continue
        if ended:
            problems.append("%s after scenario_end" % kind)
        if standby._time(ln) is None:
            problems.append("%s without a time" % kind)
        if kind == "standby_start":
            if open_start is not None:
                problems.append("missing standby_stop: second standby_start while one is open")
            open_start = ln
        elif open_start is None:
            problems.append("missing standby_start: standby_stop with no open start")
        else:
            open_start = None
    if open_start is not None:
        problems.append("missing standby_stop: standby_start at t=%s is never closed" % open_start.get("t"))
    return problems


def check_scenario(sid, mine):
    # Return (problems, notes) for one scenario's lines, in file order.
    starts = [ln for ln in mine if ln.get("kind") == "scenario_start"]
    ends = [ln for ln in mine if ln.get("kind") == "scenario_end"]
    if not ends:
        return ["missing scenario_end (incomplete or aborted run)"], []
    problems, notes = [], []
    if len(ends) > 1 or len(starts) > 1:
        problems.append("duplicate scenario_start or scenario_end")
    if not starts:
        problems.append("missing scenario_start")
    end = ends[0]
    ticks = [ln for ln in mine if ln.get("kind") == "tick"]
    # Note, not a failure: the numbers still recompute, but a run that lasted far longer than planned had a clock jump.
    plan = (starts[0].get("baseline_s") or 0) + (starts[0].get("fault_s") or 0) if starts else 0
    times = [standby._time(tk) for tk in ticks if standby._time(tk) is not None]
    if plan and times and max(times) > plan + CLOCK_SLACK_S:
        notes.append("CLOCK JUMP: last tick at t=%.1f s of a planned %s s (machine sleep?); node-seconds and timings are not a clean measurement"
                     % (max(times), plan))
    fault_t = standby._fault_time(mine)
    if fault_t is None:
        problems.append("missing fault")
    elif not any(standby._time(tk) is not None and standby._time(tk) >= fault_t for tk in ticks):
        problems.append("missing tick: no tick line at or after the fault")
    has_start = any(ln.get("kind") == "standby_start" for ln in mine)
    if uses_standby(mine, end) and not has_start:
        problems.append("missing standby_start")
    elif has_start or "standby_node_seconds" in end:
        pairs = pairing_problems(mine)
        problems += pairs
        recorded = end.get("standby_node_seconds")
        if not isinstance(recorded, (int, float)):
            problems.append("scenario_end has no standby_node_seconds")
        elif not pairs:
            again = standby.node_seconds(mine, sid)
            if abs(again - recorded) > SECONDS_TOL:
                problems.append("standby_stop: node-seconds recomputed %.2f, recorded %.2f" % (again, recorded))
            else:
                notes.append("node-seconds %.2f" % recorded)
            joins = [standby._time(ln) for ln in mine if ln.get("kind") == "standby_join"]
            if fault_t is not None:
                # Diagnostic only: the frozen metric stays first_serving_after_fault_s (first serving tick).
                after = [j for j in joins if j is not None and j >= fault_t]
                notes.append("first serving %s s (metric), join %s s after fault (diagnostic)" % (
                    end.get("first_serving_after_fault_s"), round(after[0] - fault_t, 2) if after else None))
    with_f = [tk for tk in ticks if "done_f" in tk and "ok_f" in tk]
    if with_f and len(with_f) != len(ticks):
        problems.append("contradictory tick: done_f and ok_f on %d of %d tick lines" % (len(with_f), len(ticks)))
    elif with_f:
        again = standby.ok_pct_during_fault(mine, sid)
        recorded = end.get("ok_pct_during_fault")
        if not isinstance(recorded, (int, float)) or abs(again - recorded) > POINTS_TOL:
            problems.append("tick: availability recomputed %.1f, recorded %s" % (again, recorded))
        done, ok = sum(tk["done_f"] for tk in with_f), sum(tk["ok_f"] for tk in with_f)
        if (done, ok) != (end.get("sent_during_fault"), end.get("ok_during_fault")):
            problems.append("tick: requests during fault recomputed %d sent / %d ok, recorded %s / %s" % (
                done, ok, end.get("sent_during_fault"), end.get("ok_during_fault")))
        if not problems:
            notes.append("availability %.1f" % recorded)
    else:
        notes.append(LEGACY)
    return problems, notes


MISSING_END = "missing scenario_end (incomplete or aborted run)"


def passes(lines):
    # The log split into passes: a new pass starts when a scenario starts a second time (a post-exit confirm, or a
    # verdict re-run after an interrupted attempt, writes the scenarios into the same log again). One pass for most logs.
    cuts, seen = [0], set()
    for i, ln in enumerate(lines):
        if ln.get("kind") == "scenario_start":
            if ln.get("scenario") in seen:
                cuts.append(i)
                seen = set()
            seen.add(ln.get("scenario"))
    return [lines[a:b] for a, b in zip(cuts, cuts[1:] + [len(lines)])]


def check_lines(run, lines):
    # Check one pool log, one pass at a time; return (ok, one report line naming the run).
    chunks = passes(lines)
    verdict_at = next((i for i, ln in enumerate(lines) if ln.get("kind") == "verdict"), None)
    start = 0
    verdict_pass = len(chunks) - 1                  # no verdict line: every pass must be complete
    for n, chunk in enumerate(chunks):
        if verdict_at is not None and start <= verdict_at:
            verdict_pass = n
        start += len(chunk)
    parts, ok, found = [], True, False
    for n, chunk in enumerate(chunks):
        sids = []
        for ln in chunk:
            if ln.get("kind") in ("scenario_start", "scenario_end", "tick", "fault") + STANDBY_LINES:
                if ln.get("scenario") not in sids:
                    sids.append(ln.get("scenario"))
        found = found or bool(sids)
        for sid in sids:
            problems, notes = check_scenario(sid, [ln for ln in chunk if ln.get("scenario") == sid])
            if n < verdict_pass and problems == [MISSING_END]:     # cut off before the verdict pass: nothing was judged from it
                problems, notes = [], ["interrupted before scenario_end, no verdict drawn from it, not checked"]
            ok = ok and not problems
            parts.append("%s%s: %s" % (sid, " (pass %d)" % (n + 1) if len(chunks) > 1 else "", "; ".join(problems or notes)))
    if not found:
        return False, "FAIL  %s  missing scenario_start: no scenario lines" % run
    return ok, "%s  %s  %s" % ("ok  " if ok else "FAIL", run, " | ".join(parts))


def read_log(path):
    # Parsed lines of a JSONL file; raises ValueError naming the line that does not parse.
    lines = []
    with open(path, encoding="utf-8") as f:
        for n, raw in enumerate(f, 1):
            if raw.strip():
                try:
                    lines.append(json.loads(raw))
                except ValueError:
                    raise ValueError("line %d is not JSON" % n)
    return lines


def read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def published():
    # (run name, path, problem or None) for every published pool log, in runs.json then sweep.json order.
    out = []
    with open(os.path.join(DATA, "runs.json"), encoding="utf-8") as f:
        for entry in json.load(f):
            path = os.path.join(DATA, entry["file"])
            if os.path.exists(path) and b'"scenario_start"' in read_bytes(path):
                out.append((entry["file"], path, None))
    sweep = os.path.join(DATA, "sweep.json")
    if os.path.exists(sweep):
        with open(sweep, encoding="utf-8") as f:
            for entry in json.load(f):
                path = os.path.join(DATA, "sweep", entry["file"])
                src = os.path.join(EVIDENCE, entry["file"])
                problem = None
                if not (os.path.exists(path) and os.path.exists(src)):
                    problem = "published copy or its evidence/ file is missing"
                else:
                    body = read_bytes(path)
                    if body != read_bytes(src) or hashlib.sha256(body).hexdigest() != entry.get("sha256"):
                        problem = "published copy differs from its evidence/ file or sweep.json sha256"
                out.append(("sweep/" + entry["file"], path, problem))
    return out


def fields(ref, new):
    # Compare tick and scenario_end field-name sets of two logs (A7, requirement 9.10); exit status 0 if equal.
    a, b = read_log(ref), read_log(new)
    same = True
    for kind in ("tick", "scenario_end"):
        fa = sorted({k for ln in a if ln.get("kind") == kind for k in ln})
        fb = sorted({k for ln in b if ln.get("kind") == kind for k in ln})
        equal = bool(fa) and fa == fb
        same = same and equal
        print("%s  %s: %s" % ("equal" if equal else "DIFFERENT", kind, fb if equal else
                                "only in REF %s, only in NEW %s" % (sorted(set(fa) - set(fb)), sorted(set(fb) - set(fa)))))
    return 0 if same else 1


def main(argv):
    # Check every published pool log, one line per run; non-zero exit on any failure.
    if argv[:1] == ["--fields"]:
        if len(argv) != 3:
            print("usage: pool_log_check.py --fields REF NEW")
            return 2
        return fields(argv[1], argv[2])
    try:
        runs = published()
    except (OSError, ValueError, KeyError) as e:
        print("FAIL  cannot read the published run lists: %s" % e)
        return 1
    if not runs:
        print("FAIL  no published pool logs found")
        return 1
    failed = 0
    for run, path, problem in runs:
        if problem is None:
            try:
                ok, line = check_lines(run, read_log(path))
            except (OSError, ValueError) as e:
                ok, line = False, "FAIL  %s  unreadable: %s" % (run, e)
        else:
            ok, line = False, "FAIL  %s  %s" % (run, problem)
        failed += not ok
        print(line)
    print("pool logs match their recomputation" if not failed else "%d pool log(s) failed" % failed)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
