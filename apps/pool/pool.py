#!/usr/bin/python3
"""The four-node pool: recovery decision function and one real scenario run.

decide() is the recovery policy logic. It is a pure function of the policy
settings and what the health checks said, so it can be tested on its own.

run_scenario() starts four node processes, sends steady generated traffic
through a round-robin balancer, injects one fault, and lets a manager apply
decide() every quarter second. Nothing scripts the outcome: a node leaves
service only when decide() says so, and a request fails only if it really
failed. Every step is emitted as an evidence line.

Try one run by hand (outside any incident):
  pool.py --policy policies/naive.json --fault false_health --load 70 --health shallow
"""
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
NODES = {"n1": 8811, "n2": 8812, "n3": 8813, "n4": 8814}
NODE_RPS = 40.0            # 4 workers x 100 ms, see node.py
DEADLINE_S = 1.0           # a user request slower than this counts as failed
TICK_S = 0.25              # how often the manager checks health
HEALTH_TIMEOUT_S = 0.4
POLICY_KEYS = {"max_out": (0, len(NODES)), "strikes": (1, 10), "readmit_passes": (1, 10)}


def policy_problem(policy):
    """Why a policy file is not acceptable, or None. Keeps proposals inside the four settings."""
    if not isinstance(policy, dict) or set(policy) != set(POLICY_KEYS) | {"confirm_with_request"}:
        return "must have exactly: max_out, confirm_with_request, strikes, readmit_passes"
    if type(policy["confirm_with_request"]) is not bool:
        return "confirm_with_request must be true or false"
    for k, (lo, hi) in POLICY_KEYS.items():
        if type(policy[k]) is not int or not lo <= policy[k] <= hi:
            return "%s must be a whole number from %d to %d" % (k, lo, hi)
    return None


def decide(policy, in_service, fails, passes, work_failed):
    """Which nodes to remove and which to bring back, given the latest health results.

    in_service: nodes taking traffic. fails/passes: consecutive health results per node.
    work_failed: nodes where a real request also failed outright (only consulted when
    the policy asks for confirmation). Returns (remove, readmit) lists.
    """
    remove, readmit = [], []
    out = len(NODES) - len(in_service)
    for n in sorted(NODES):
        if n in in_service and fails.get(n, 0) >= policy["strikes"]:
            if policy["confirm_with_request"] and n not in work_failed:
                continue                  # the check says unhealthy but real work is fine
            if out + 1 > policy["max_out"]:
                continue                  # the cap: never take more capacity out than allowed
            remove.append(n)
            out += 1
        elif n not in in_service and passes.get(n, 0) >= policy["readmit_passes"]:
            readmit.append(n)
            out -= 1
    return remove, readmit


def get(port, path, timeout):
    """(status, body). Status 0 means no answer: timeout or connection failure."""
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d%s" % (port, path), timeout=timeout) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:
        return 0, str(e)


def run_scenario(policy, sc, emit):
    """One real run of scenario sc under policy. Returns the measured summary."""
    sid = sc["id"]
    procs = [subprocess.Popen([sys.executable, os.path.join(HERE, "node.py"), str(p), sc["health"]])
             for p in NODES.values()]
    try:
        for p in NODES.values():
            for _ in range(100):
                if get(p, "/health", 0.2)[0] == 200:
                    break
                time.sleep(0.05)
        faulty = sorted(NODES)[:sc["faulty_nodes"]]
        rate = NODE_RPS * len(NODES) * sc["load_pct"] / 100.0
        emit({"kind": "scenario_start", "scenario": sid, "title": sc["title"], "policy": policy,
              "nodes": sorted(NODES), "fault": sc["fault"], "faulty_nodes": faulty, "load_pct": sc["load_pct"],
              "requests_per_second": rate, "health_check": sc["health"],
              "baseline_s": sc["baseline_s"], "fault_s": sc["fault_s"]})
        in_service, lock = sorted(NODES), threading.Lock()
        fails, passes = {n: 0 for n in NODES}, {n: 0 for n in NODES}
        results, counted, low, moves = [], [0], [len(NODES)], {"remove": 0, "readmit": 0}
        stop, t0 = threading.Event(), time.time()
        checkers = ThreadPoolExecutor(len(NODES) * 2)

        def tick(final=False):
            """One manager round: check health, apply the policy, write what happened."""
            t = round(time.time() - t0, 2)
            names = sorted(NODES)
            health = dict(zip(names, checkers.map(lambda n: get(NODES[n], "/health", HEALTH_TIMEOUT_S)[0] == 200, names)))
            line = dict(zip(names, checkers.map(lambda n: get(NODES[n], "/stats", 0.2)[1], names)))
            with lock:
                for n in names:
                    fails[n], passes[n] = (0, passes[n] + 1) if health[n] else (fails[n] + 1, 0)
                suspects = [n for n in names if n in in_service and fails[n] >= policy["strikes"]]
            work_failed = set()
            if policy["confirm_with_request"]:
                for n in suspects:        # a real request straight to the suspect node
                    code, why = get(NODES[n], "/work/3", HEALTH_TIMEOUT_S)
                    if code == 500 or "refused" in why.lower():
                        work_failed.add(n)
            with lock:
                remove, readmit = decide(policy, in_service, fails, passes, work_failed) if not final else ([], [])
                for n in remove:
                    in_service.remove(n)
                for n in readmit:
                    in_service.append(n)
                now_in = sorted(in_service)
            for n in remove:
                emit({"kind": "remove", "scenario": sid, "t": t, "node": n,
                      "reason": "%d failed health checks in a row" % fails[n]})
            for n in readmit:
                emit({"kind": "readmit", "scenario": sid, "t": t, "node": n,
                      "reason": "%d passed health checks in a row" % passes[n]})
            moves["remove"] += len(remove)
            moves["readmit"] += len(readmit)
            if t >= sc["baseline_s"]:
                low[0] = min(low[0], len(now_in))
            new = results[counted[0]:]
            counted[0] += len(new)
            emit({"kind": "tick", "scenario": sid, "t": t, "in_service": now_in, "health": health,
                  "waiting": {n: int(line[n]) if line[n].isdigit() else None for n in names},
                  "done": len(new), "ok": sum(1 for r in new if r[1])})

        def manager():
            while not stop.is_set():
                tick()
                time.sleep(TICK_S)

        turn = [0]

        def one_request(i):
            sent = time.time() - t0
            with lock:
                node = in_service[turn[0] % len(in_service)] if in_service else None
                turn[0] += 1
            if node is None:
                results.append((sent, False, "no node in service"))
                return
            code, body = get(NODES[node], "/work/%d" % (i % 50), DEADLINE_S)
            ok = code == 200 and body == str((i % 50) ** 2)
            results.append((sent, ok, "ok" if ok else ("no answer in time" if code == 0 else "HTTP %d" % code)))

        mgr = threading.Thread(target=manager, daemon=True)
        mgr.start()
        total = int(rate * (sc["baseline_s"] + sc["fault_s"]))
        users, injected = ThreadPoolExecutor(600), False
        for i in range(total):            # steady traffic that does not slow down when the pool struggles
            due = t0 + i / rate
            if not injected and due - t0 >= sc["baseline_s"]:
                for n in faulty:
                    get(NODES[n], "/admin/fault/" + sc["fault"], 1.0)
                emit({"kind": "fault", "scenario": sid, "t": round(time.time() - t0, 2),
                      "fault": sc["fault"], "nodes": faulty})
                injected = True
            wait = due - time.time()
            if wait > 0:
                time.sleep(wait)
            users.submit(one_request, i)
        users.shutdown(wait=True)
        stop.set()
        mgr.join()
        tick(final=True)                  # count the requests that finished after the last round
    finally:
        for pr in procs:
            pr.kill()
        for pr in procs:
            pr.wait()

    during = [r for r in results if r[0] >= sc["baseline_s"]]
    why = {}
    for r in during:
        if not r[1]:
            why[r[2]] = why.get(r[2], 0) + 1
    summary = {"sent": len(results), "ok": sum(1 for r in results if r[1]),
               "sent_during_fault": len(during), "ok_during_fault": sum(1 for r in during if r[1]),
               "ok_pct_during_fault": round(100.0 * sum(1 for r in during if r[1]) / max(1, len(during)), 1),
               "min_nodes_in_service": low[0], "removals": moves["remove"], "readmissions": moves["readmit"],
               "failures": why}
    emit(dict(summary, kind="scenario_end", scenario=sid))
    return summary


if __name__ == "__main__":
    a = sys.argv[1:]

    def opt(name, default):
        return a[a.index(name) + 1] if name in a else default

    with open(opt("--policy", os.path.join(HERE, "policy.json"))) as f:
        pol = json.load(f)
    if policy_problem(pol):
        sys.exit("policy not valid: " + policy_problem(pol))
    scenario = {"id": "manual", "title": "manual run", "fault": opt("--fault", "false_health"),
                "faulty_nodes": int(opt("--nodes", 2)), "load_pct": float(opt("--load", 70)),
                "health": opt("--health", "shallow"), "baseline_s": 3, "fault_s": float(opt("--seconds", 10))}
    print(json.dumps(run_scenario(pol, scenario, lambda e: None), indent=1))
