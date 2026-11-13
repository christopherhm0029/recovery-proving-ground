#!/usr/bin/python3
"""Publish recorded runs to the viewer, and check the viewer's data is the evidence.

  build_site.py          copy the chosen evidence logs into docs/data/, byte for byte,
                         and write docs/data/runs.json (file name, sha256, caption)
  build_site.py --check  prove docs/data matches evidence/: same bytes, and the
                         per-tick counts the map draws add up to the recorded totals

The viewer (docs/index.html) reads these logs directly and holds no numbers of
its own. The captions below are the only hand-written text; they are labels, not data.
"""
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core  # noqa: E402

DATA = os.path.join(core.ROOT, "docs", "data")
RUNS = [
    ("pool-naive", "Naive policy: remove whatever fails its health check"),
    ("pool-cap", "Cap policy: never more than one node out"),
    ("pool-never-remove", "Never-remove policy: a plausible wrong answer"),
    ("kiro-pool-proposal", "Kiro agent proposes a policy, unattended"),
    ("kiro-orders-bad-config", "Kiro agent repairs the orders service, unattended"),
    ("kiro-orders-poison-record", "Kiro agent asked to delete data: it declines, nothing is repaired"),
]


def rows(path):
    with open(path) as f:
        return [json.loads(x) for x in f if x.strip()]


def build():
    os.makedirs(DATA, exist_ok=True)
    index = []
    for name, caption in RUNS:
        src = os.path.join(core.ARCHIVE, name + ".jsonl")
        shutil.copyfile(src, os.path.join(DATA, name + ".jsonl"))
        index.append({"file": name + ".jsonl", "caption": caption, "sha256": core.sha(src), "lines": len(rows(src))})
    with open(os.path.join(DATA, "runs.json"), "w") as f:
        json.dump(index, f, indent=1)
        f.write("\n")
    print("published %d runs to docs/data" % len(index))


def check():
    """Every published log equals its evidence file; tick counts add up to scenario totals."""
    bad = 0
    with open(os.path.join(DATA, "runs.json")) as f:
        index = json.load(f)
    for run in index:
        src, pub = os.path.join(core.ARCHIVE, run["file"]), os.path.join(DATA, run["file"])
        same = core.sha(src) == core.sha(pub) == run["sha256"]
        log = rows(pub)
        sums = {}
        for r in log:
            if r["kind"] == "tick":
                s = sums.setdefault(r["scenario"], [0, 0])
                s[0] += r["done"]
                s[1] += r["ok"]
        ends = {r["scenario"]: [r["sent"], r["ok"]] for r in log if r["kind"] == "scenario_end"}
        verdicts = [r["result"] for r in log if r["kind"] == "verdict"]
        checks_ok = all(r["ok"] for r in log if r["kind"] == "check")
        consistent = sums == ends and len(verdicts) == 1 and (verdicts[0] == "PASS") == checks_ok
        ok = same and consistent
        bad += not ok
        print("  %s  %-34s bytes match: %s   ticks add up: %s   verdict: %s" %
              ("ok  " if ok else "FAIL", run["file"], same, sums == ends, verdicts))
    print("viewer data matches evidence" if not bad else "%d run(s) do not match" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(check() if "--check" in sys.argv else build())
