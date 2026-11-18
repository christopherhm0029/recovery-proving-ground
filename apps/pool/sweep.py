#!/usr/bin/python3
"""Exploratory standby sweep (task 9): run, table and publish. Opens no incident and gives no verdict.

    /usr/bin/python3 apps/pool/sweep.py run [--version N]      # 4 strategies x C, D x 3 repeats -> evidence/
    /usr/bin/python3 apps/pool/sweep.py table [--version N]    # summary rows and ordering analysis; writes nothing
    /usr/bin/python3 apps/pool/sweep.py publish [--version N]  # copy raw files to docs/data/sweep/, write sweep.json

Every value comes from the pre-registration in design.md (frozen at commit `kiro: 1`), sweep_scenarios.json and the
policies/sweep-<strategy>.json files. Logs are read in file order (the causal order) and every metric is recomputed
with the functions in standby.py.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import pool  # noqa: E402
import standby  # noqa: E402

DESIGN_REL = ".kiro/specs/verified-adaptive-resilience/design.md"
DESIGN = os.path.join(ROOT, DESIGN_REL)
SCENARIOS = os.path.join(HERE, "sweep_scenarios.json")
POLICIES = os.path.join(HERE, "policies")
EVIDENCE = os.path.join(ROOT, "evidence")
DATA = os.path.join(ROOT, "docs", "data")
STRATEGIES = ("none", "always_on", "reactive", "prepared")
REPEATS = (1, 2, 3)
WARMUP_S = pool.WARMUP_S                  # 3.0 s, the pre-registered Warm_Up (a stand-in)
H5_TOLERANCE_S = 1.0
# (key, label, higher is better, tie tolerance), from "Metrics and tie tolerances" in the pre-registration.
METRICS = (("availability", "availability %", True, 2.0),
           ("below_four", "seconds below four serving", False, 0.5),
           ("first_serving", "seconds to first serving", False, 0.5),
           ("node_seconds", "standby node-seconds", False, 1.0))


class Refused(Exception):
    """The sweep cannot run or report safely; nothing is written."""


def file_name(version, strategy, scenario, repeat):
    # Raw file name: unique per (version, strategy, scenario, repeat); never selftest-* or demo-* (git-ignored).
    return "standby-sweep-v%d-%s-%s-r%d.jsonl" % (version, strategy, scenario, repeat)


def prereg_hash(text):
    # sha256 of the Pre-registration section, exactly as the awk command of task 1.5 prints it.
    out, on = [], False
    for line in text.splitlines():
        if line.startswith("## Pre-registration"):
            on = True
            continue
        if line.startswith("## Sweep results"):
            on = False
        if on:
            out.append(line + "\n")
    return hashlib.sha256("".join(out).encode("utf-8")).hexdigest()


def git(*args):
    # Output of a git command in ROOT; any failure refuses (fail closed).
    try:
        r = subprocess.run(["git", "-C", ROOT] + list(args), capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Refused("git is not available: %s" % e)
    if r.returncode != 0:
        raise Refused("git %s failed: %s" % (" ".join(args), r.stderr.decode("utf-8", "replace").strip()[:200]))
    return r.stdout.decode("utf-8")


def frozen_prereg():
    # Hash of the working Pre-registration section; refuses unless it equals the one at commit `kiro: 1`.
    commits = git("log", "--format=%H", "--grep=^kiro: 1$").split()
    if len(commits) != 1:
        raise Refused("expected exactly one commit 'kiro: 1', found %d" % len(commits))
    with open(DESIGN, encoding="utf-8") as f:
        working = prereg_hash(f.read())
    frozen = prereg_hash(git("show", "%s:%s" % (commits[0], DESIGN_REL)))
    if working != frozen:
        raise Refused("pre-registration changed: working %s, kiro: 1 %s" % (working, frozen))
    return working


def plan(version):
    # The 24 runs in order: interleaved by repeat, so drift on the machine does not line up with one strategy.
    with open(SCENARIOS, "rb") as f:
        raw = f.read()
    scenarios = json.loads(raw.decode("utf-8"))["scenarios"]
    runs = [(k, sc, s) for k in REPEATS for sc in scenarios for s in STRATEGIES]
    return hashlib.sha256(raw).hexdigest(), [(k, sc, s, os.path.join(EVIDENCE, file_name(version, s, sc["id"], k)))
                                             for k, sc, s in runs]


def run(version):
    """Run the whole sweep. Refuses before any run if a check fails or any output file exists."""
    prereg, head = frozen_prereg(), git("rev-parse", "HEAD").strip()
    config, runs = plan(version)
    existing = [p for *_, p in runs if os.path.exists(p)]
    if existing:
        raise Refused("refusing to overwrite %s" % ", ".join(os.path.relpath(p, ROOT) for p in existing))
    os.makedirs(EVIDENCE, exist_ok=True)
    for n, (k, sc, strategy, path) in enumerate(runs, 1):
        with open(os.path.join(POLICIES, "sweep-%s.json" % strategy)) as f:
            policy = json.load(f)
        lines = [{"kind": "sweep_run", "exploratory": True, "verdict": None, "incident": None, "version": version,
                  "strategy": strategy, "scenario": sc["id"], "repeat": k, "policy": policy,
                  "config_sha256": config, "prereg_sha256": prereg, "git_head": head}]
        try:
            pool.run_scenario(policy, sc, lines.append)
        except pool.StandbyPortBusy as e:
            raise Refused("run %d of %d (%s) stopped, no file written: %s" % (n, len(runs), file_name(
                version, strategy, sc["id"], k), e))
        with open(path, "x", encoding="utf-8") as f:       # "x": never overwrite, even if one appeared meanwhile
            f.write("".join(json.dumps(ln) + "\n" for ln in lines))
        print("%2d/%d  %s" % (n, len(runs), os.path.relpath(path, ROOT)))


def read_log(path):
    # Lines of one raw file, in file order.
    with open(path, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


def measure(lines, sid):
    # The four pre-registered metrics of one run, recomputed from its lines by standby.py.
    return {"availability": standby.ok_pct_during_fault(lines, sid),
            "below_four": standby.serving_below_four_s(lines, sid),
            "first_serving": standby.first_serving_after_fault_s(lines, sid),
            "node_seconds": standby.node_seconds(lines, sid)}


def relation(a, b, tolerance, higher_better):
    """'better', 'worse' or 'tied' for a against b. None means never and is larger than any number; two Nones tie."""
    if a is None or b is None:
        if a is None and b is None:
            return "tied"
        a_is_larger = a is None
    else:
        if round(abs(a - b), 6) <= tolerance:
            return "tied"
        a_is_larger = a > b
    return "better" if a_is_larger == higher_better else "worse"


def ordering(values, tolerance, higher_better):
    """Per pair of strategies (sorted names), the relation in each repeat; reproducible only if all pairs agree."""
    names = sorted(values)
    pairs = {}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            pairs[(a, b)] = [relation(x, y, tolerance, higher_better) for x, y in zip(values[a], values[b])]
    return pairs, all(len(set(rels)) == 1 for rels in pairs.values())


def h5_check(shortfall, warmup, detection):
    """Reactive consistency (H5): consistent exactly when |shortfall - (warmup + detection)| <= 1.0 s."""
    diff = round(abs(shortfall - (warmup + detection)), 6)
    return diff, diff <= H5_TOLERANCE_S


def reactive_times(lines, sid):
    # (shortfall, detection) for a reactive C run: death = second fault line; detection ends at the next remove line.
    faults = [i for i, ln in enumerate(lines) if ln.get("kind") == "fault" and ln.get("scenario") == sid]
    if len(faults) < 2:
        return None
    death = lines[faults[1]]["t"]
    remove = next((ln for ln in lines[faults[1] + 1:] if ln.get("kind") == "remove" and ln.get("scenario") == sid),
                  None)
    first = standby.first_serving_after_fault_s(lines, sid)
    if remove is None or first is None:
        return None
    return round(first - (death - lines[faults[0]]["t"]), 2), round(remove["t"] - death, 2)


def collect(version):
    # Read all 24 raw files; refuses if any is missing or its first line does not name the same run.
    _, runs = plan(version)
    logs = {}
    for k, sc, strategy, path in runs:
        if not os.path.exists(path):
            raise Refused("missing %s" % os.path.relpath(path, ROOT))
        lines = read_log(path)
        head = lines[0] if lines else {}
        if (head.get("kind"), head.get("strategy"), head.get("scenario"), head.get("repeat")) != (
                "sweep_run", strategy, sc["id"], k):
            raise Refused("%s does not start with its sweep_run line" % os.path.basename(path))
        logs[(sc["id"], strategy, k)] = lines
    return logs


def show(v):
    return "never" if v is None else ("%.1f" % v if isinstance(v, float) and v == round(v, 1) else str(v))


def table(version):
    """Print the 32 summary rows, the relation per pair, reproducibility per metric, the H5 lines and diagnostics."""
    logs = collect(version)
    sids = sorted({sid for sid, _, _ in logs})
    m = {key: measure(lines, key[0]) for key, lines in logs.items()}
    print("| Scenario | Strategy | Metric | Repeat 1 | Repeat 2 | Repeat 3 | Reproducible ordering |")
    print("|---|---|---|---|---|---|---|")
    verdicts, details = {}, []
    for sid in sids:
        for key, label, higher, tol in METRICS:
            values = {s: [m[(sid, s, k)][key] for k in REPEATS] for s in STRATEGIES}
            pairs, ok = ordering(values, tol, higher)
            verdicts[(sid, label)] = ok
            details.append((sid, label, tol, pairs, ok))
            for s in STRATEGIES:
                print("| %s | %s | %s | %s | %s |" % (sid, s, label, " | ".join(show(v) for v in values[s]),
                                                       "yes" if ok else "no"))
    print("\nRelation per pair (first against second, repeats 1 to 3):")
    for sid, label, tol, pairs, ok in details:
        print("- %s, %s (tie tolerance %s): %s. %s" % (sid, label, tol, "; ".join(
            "%s vs %s %s" % (a, b, "/".join(r)) for (a, b), r in pairs.items()),
            "Reproducible in 3 of 3 repeats." if ok else "Not reproducible: the strategies do not differ "
            "reproducibly on this metric."))
    print("\nH5, reactive shortfall versus Warm_Up plus detection delay (scenario C, tolerance 1.0 s):")
    for k in REPEATS:
        times = reactive_times(logs[("C", "reactive", k)], "C") if ("C", "reactive", k) in logs else None
        if times is None:
            print("- repeat %d: cannot be computed (no node death, removal or serving standby in the log)" % k)
            continue
        diff, ok = h5_check(times[0], WARMUP_S, times[1])
        print("- repeat %d: shortfall %.2f s, Warm_Up %.1f + detection %.2f = %.2f s, difference %.2f s: %s" % (
            k, times[0], WARMUP_S, times[1], WARMUP_S + times[1], diff, "consistent" if ok else "inconsistent"))
    print("\nDiagnostic (not pre-registered, not used for any ordering or check): seconds from the first fault to "
          "the standby_join line, beside the frozen metric (first tick with the standby serving).")
    for (sid, s, k), lines in sorted(logs.items()):
        fault_t = standby._fault_time([ln for ln in lines if ln.get("scenario") == sid])
        join = next((ln["t"] for ln in lines if ln.get("kind") == "standby_join"), None)
        print("- %s %s r%d: first serving %s, join %s" % (sid, s, k, show(m[(sid, s, k)]["first_serving"]),
                                                           "never" if join is None or fault_t is None
                                                           else "%.2f" % (join - fault_t)))
    return verdicts


def publish(version):
    """Copy the 24 raw files byte for byte to docs/data/sweep/ and write docs/data/sweep.json."""
    _, runs = plan(version)
    missing = [p for *_, p in runs if not os.path.exists(p)]
    if missing:
        raise Refused("missing %s" % ", ".join(os.path.relpath(p, ROOT) for p in missing))
    out = os.path.join(DATA, "sweep")
    os.makedirs(out, exist_ok=True)
    index = []
    for k, sc, strategy, path in runs:
        shutil.copyfile(path, os.path.join(out, os.path.basename(path)))
        with open(path, "rb") as f:
            digest = hashlib.sha256(f.read()).hexdigest()
        index.append({"file": os.path.basename(path), "sha256": digest, "strategy": strategy,
                      "scenario": sc["id"], "repeat": k})
    with open(os.path.join(DATA, "sweep.json"), "w") as f:
        json.dump(index, f, indent=1)
        f.write("\n")
    print("published %d sweep files to docs/data/sweep/" % len(index))


def main(argv):
    # Command line: run | table | publish, with an optional --version N (default 1).
    if not argv or argv[0] not in ("run", "table", "publish"):
        print(__doc__.strip())
        return 2
    version = 1
    if "--version" in argv:
        try:
            version = int(argv[argv.index("--version") + 1])
        except (IndexError, ValueError):
            print("--version needs a whole number")
            return 2
    try:
        {"run": run, "table": table, "publish": publish}[argv[0]](version)
    except Refused as e:
        print("REFUSED  %s" % e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
