#!/usr/bin/python3
"""The four-node pool: recovery decision function and one real scenario run.

decide() is the recovery policy logic. It is a pure function of the policy
settings and what the health checks said, so it can be tested on its own.

run_scenario() starts four node processes, sends steady generated traffic
through a round-robin balancer, injects one fault, and lets a manager apply
decide() every quarter second. A policy may also name an optional standby
strategy (fifth node, port 8815): StandbyRun asks standby.py what to do each
tick and carries it out; without the key none of that runs. Nothing scripts the outcome: a node leaves
service only when decide() says so, and a request fails only if it really
failed. Every step is emitted as an evidence line.

Try one run by hand (outside any incident):
  pool.py --policy policies/naive.json --fault false_health --load 70 --health shallow
Optional: --scenarios FILE --id ID runs that scenario from the file unchanged;
--out PATH writes the evidence lines to PATH.
"""
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from standby import (leading_signal, new_state, standby_decide, tick_extras, node_seconds,  # noqa: E402
                     serving_below_four_s, first_serving_after_fault_s)
NODES = {"n1": 8811, "n2": 8812, "n3": 8813, "n4": 8814}
NODE_RPS = 40.0            # 4 workers x 100 ms, see node.py
DEADLINE_S = 1.0           # a user request slower than this counts as failed
TICK_S = 0.25              # how often the manager checks health
HEALTH_TIMEOUT_S = 0.4
POLICY_KEYS = {"max_out": (0, len(NODES)), "strikes": (1, 10), "readmit_passes": (1, 10)}
STANDBY = {"n5": 8815}     # optional fifth node, kept out of NODES so decide() arithmetic is unchanged
PORTS = dict(NODES, **STANDBY)
WARMUP_S = 3.0             # stand-in for real start-up cost: the standby answers 503 this long
STANDBY_DRAIN_S = 0.3      # wait after leaving rotation so in-flight requests finish
STANDBY_STRATEGIES = ("none", "always_on", "reactive", "prepared")
STANDBY_SETUP_S = 10.0     # always_on: longest wait for the standby to join before traffic starts
STANDBY_PROBE_S = 0.4      # the manager's join probe (GET /work/7, body 49) must answer within this


class StandbyPortBusy(Exception):
    """Port 8815 is already in use, so a standby run cannot start."""


def policy_problem(policy):
    """Why a policy file is not acceptable, or None. Keeps proposals inside the allowed settings."""
    four = set(POLICY_KEYS) | {"confirm_with_request"}
    if not isinstance(policy, dict) or not four <= set(policy) <= four | {"standby"}:
        return "must have exactly: max_out, confirm_with_request, strikes, readmit_passes (and optionally standby)"
    if "standby" in policy and policy["standby"] not in STANDBY_STRATEGIES:
        return "standby must be one of: " + ", ".join(STANDBY_STRATEGIES)
    if type(policy["confirm_with_request"]) is not bool:
        return "confirm_with_request must be true or false"
    for k, (lo, hi) in POLICY_KEYS.items():
        if type(policy[k]) is not int or not lo <= policy[k] <= hi:
            return "%s must be a whole number from %d to %d" % (k, lo, hi)
    return None


def check_standby_port(policy):
    """Raise StandbyPortBusy if a standby strategy is set and something already listens on 8815."""
    if policy.get("standby", "none") == "none":
        return
    port = STANDBY["n5"]
    with socket.socket() as s:
        s.settimeout(0.3)
        if s.connect_ex(("127.0.0.1", port)) == 0:
            raise StandbyPortBusy("standby port %d is already in use; free it and run again" % port)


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


class StandbyRun:
    """The manager's side of the standby: observes n5, asks standby_decide, carries the decision out."""

    def __init__(self, policy, health, lock):
        self.settings = {"strategy": policy["standby"], "readmit_passes": policy["readmit_passes"]}
        self.health, self.lock = health, lock
        self.state, self.history, self.signal = new_state(), [], False
        self.proc, self.procs = None, []      # procs: every n5 ever started, so none can be missed
        self.serving = False                  # True only after the join rule; read by one_request
        self.obs = {}                         # latest standby observation (5.4 builds tick fields from it)
        self.notes = []                       # 5.3 turns these into evidence lines (times are time.time())
        self.started_at = self.left_at = None

    def note(self, kind, **fields):
        # Remember a standby event with its wall-clock time; 5.3 writes it as an evidence line.
        self.notes.append(dict(fields, kind=kind, at=time.time()))

    def alive(self):
        # True while the n5 process runs.
        return self.proc is not None and self.proc.poll() is None

    def observe(self):
        # Look at n5: alive, health, line length, and (while warming) the real work probe.
        if not self.alive():
            return {"alive": False, "health": False, "work_ok": None, "waiting": None}
        port = PORTS["n5"]
        obs = {"alive": True, "health": get(port, "/health", HEALTH_TIMEOUT_S)[0] == 200, "work_ok": None}
        if self.state["phase"] == "warming":      # the probe is the manager's own request, not user traffic
            code, body = get(port, "/work/7", STANDBY_PROBE_S)
            obs["work_ok"] = code == 200 and body == "49"
        line = get(port, "/stats", 0.2)[1]
        obs["waiting"] = int(line) if line.isdigit() else None
        return obs

    def step(self, core):
        # One decision round: record the observation, call the pure decider, carry out its answer.
        self.obs = self.observe()
        self.history.append(dict(core, standby=self.obs))
        decision, reason, self.state = standby_decide(self.settings, self.history, self.state)
        self.signal = leading_signal(self.history)[0]
        if decision == "start":
            self.launch(reason)
        elif decision == "join":
            with self.lock:
                self.serving = True           # the only place the standby enters the rotation
            self.note("join", reason=reason, passes=self.state["passes"])
        elif decision == "stop":
            self.stop(reason)
        elif decision == "raise_signal":
            self.note("signal", reason=reason)
        return decision

    def launch(self, reason):
        # Start the n5 process; a failed start leaves the decider state off and the core nodes alone.
        argv = [sys.executable, os.path.join(HERE, "node.py"), str(PORTS["n5"]), self.health, str(WARMUP_S)]
        try:
            self.proc = subprocess.Popen(argv)
        except Exception as e:
            self.proc = None
            self.state = dict(self.state, phase="off", passes=0, age=0)
            self.note("start", ok=False, reason=reason, error=str(e))
            return
        self.procs.append(self.proc)
        self.started_at, self.left_at = time.time(), None
        self.note("start", ok=True, reason=reason, pid=self.proc.pid)

    def stop(self, reason):
        # Leave the rotation, let in-flight requests finish (drain), then stop the process.
        was_alive = self.alive()
        with self.lock:
            self.serving = False
        self.left_at = time.time()
        if was_alive:
            time.sleep(STANDBY_DRAIN_S)
        self.kill()
        self.note("stop", reason=reason, started_at=self.started_at, left_rotation_at=self.left_at)
        self.state = dict(self.state, phase="off", passes=0, age=0)
        self.proc = None

    def kill(self):
        # Stop every n5 process still running (terminate, then kill if it does not exit).
        for pr in self.procs:
            if pr.poll() is None:
                pr.terminate()
                try:
                    pr.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    pr.kill()
                    pr.wait()

    def begin(self):
        # always_on only: start n5 before the core nodes so its warm-up overlaps their start-up.
        if self.settings["strategy"] == "always_on":
            self.step(self.idle_core())

    def wait_until_joined(self):
        # always_on only: wait up to STANDBY_SETUP_S for n5 to join before traffic starts.
        end = time.time() + STANDBY_SETUP_S
        while self.settings["strategy"] == "always_on" and self.state["phase"] == "warming" and time.time() < end:
            time.sleep(TICK_S)
            self.step(self.idle_core())

    @staticmethod
    def idle_core():
        # The core observation before traffic: all four in service, healthy, empty lines.
        return {"t": None, "in_service": sorted(NODES), "health": {n: True for n in NODES},
                "waiting": {n: 0 for n in NODES}, "removed": []}

    def close(self, reason):
        # Run end or abort: if n5 is still up, leave the rotation and stop it. Safe to call twice.
        if self.state["phase"] != "off" or self.alive():
            self.stop(reason)
        else:
            self.kill()


def run_scenario(policy, sc, emit):
    """One real run of scenario sc under policy. Returns the measured summary."""
    sid = sc["id"]
    check_standby_port(policy)            # before any process starts
    emit_out, written = emit, []

    def emit(line):
        # Keep every line written for this scenario so scenario_end can be recomputed from them.
        written.append(line)
        emit_out(line)

    in_service, lock = sorted(NODES), threading.Lock()
    sbr = StandbyRun(policy, sc["health"], lock) if "standby" in policy else None
    procs = []
    t0, open_start = None, []             # open_start: started_t of the one unclosed standby_start

    def flush_standby():
        # Write queued standby notes as evidence lines, t = at - t0; waits while t0 does not exist yet.
        while sbr and t0 is not None and sbr.notes:
            n = sbr.notes.pop(0)
            t = round(n["at"] - t0, 2)
            base = {"scenario": sid, "t": t}
            if n["kind"] == "signal":
                emit(dict(base, kind="standby_signal", reason=n["reason"]))
            elif n["kind"] == "join":
                emit(dict(base, kind="standby_join", passes=n["passes"], work_probe=True, reason=n["reason"]))
            elif n["kind"] == "start":
                line = dict(base, kind="standby_start", strategy=policy["standby"], port=PORTS["n5"],
                            pid=n.get("pid"), warmup_s=WARMUP_S, reason=n["reason"], ok=n["ok"])
                if not n["ok"]:
                    line["error"] = n["error"]
                emit(line)
                if n["ok"]:
                    open_start.append(t)
                else:                     # a failed start is closed at once by a zero-length stop
                    emit(dict(base, kind="standby_stop", started_t=t, left_rotation_t=t, seconds=0.0,
                              reason="start failed"))
            elif n["kind"] == "stop" and open_start:
                s0 = open_start.pop()
                left = round(n["left_rotation_at"] - t0, 2) if n.get("left_rotation_at") else t
                emit(dict(base, kind="standby_stop", started_t=s0, left_rotation_t=left,
                          seconds=round(t - s0, 2), reason=n["reason"]))

    try:
        if sbr:
            sbr.begin()                   # always_on: n5 first, so its warm-up overlaps the core start-up
        procs += [subprocess.Popen([sys.executable, os.path.join(HERE, "node.py"), str(p), sc["health"]])
                  for p in NODES.values()]
        for p in NODES.values():
            for _ in range(100):
                if get(p, "/health", 0.2)[0] == 200:
                    break
                time.sleep(0.05)
        if sbr:
            sbr.wait_until_joined()
        faulty = sorted(NODES)[:sc["faulty_nodes"]]
        rate = NODE_RPS * len(NODES) * sc["load_pct"] / 100.0
        start = {"kind": "scenario_start", "scenario": sid, "title": sc["title"], "policy": policy,
                 "nodes": sorted(NODES), "fault": sc["fault"], "faulty_nodes": faulty, "load_pct": sc["load_pct"],
                 "requests_per_second": rate, "health_check": sc["health"],
                 "baseline_s": sc["baseline_s"], "fault_s": sc["fault_s"]}
        if sbr:
            start.update(standby_strategy=policy["standby"], standby_warmup_s=WARMUP_S)
        start.update({k: sc[k] for k in ("slow_s", "then") if k in sc})   # only scenarios that have them
        emit(start)
        fails, passes = {n: 0 for n in NODES}, {n: 0 for n in NODES}
        results, counted, low, moves = [], [0], [len(NODES)], {"remove": 0, "readmit": 0}
        stop, t0 = threading.Event(), time.time()
        flush_standby()                   # setup-phase notes (e.g. always_on start) get negative t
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
            waiting = {n: int(line[n]) if line[n].isdigit() else None for n in names}
            if sbr and not final:         # standby step: one decision per tick, after the core decision
                sbr.step({"t": t, "in_service": now_in, "health": health, "waiting": waiting, "removed": remove})
                flush_standby()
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
            tk = {"kind": "tick", "scenario": sid, "t": t, "in_service": now_in, "health": health,
                  "waiting": waiting,
                  "done": len(new), "ok": sum(1 for r in new if r[1])}
            if sbr:                       # done_f/ok_f: requests finishing this tick that were SENT at or after baseline_s
                sent_f = [r for r in new if r[0] >= sc["baseline_s"]]
                obs = {"state": sbr.state["phase"], "passes": sbr.state["passes"],
                       "health": sbr.obs.get("health", False), "waiting": sbr.obs.get("waiting")}
                tk.update(tick_extras(policy, obs, sbr.signal, sbr.state["calm"],
                                      len(sent_f), sum(1 for r in sent_f if r[1])))
            emit(tk)

        def manager():
            while not stop.is_set():
                tick()
                time.sleep(TICK_S)

        turn = [0]

        # One user request: round-robin over the core nodes, plus n5 only while it is serving.
        def one_request(i):
            sent = time.time() - t0
            with lock:
                rotation = in_service + sorted(STANDBY) if sbr and sbr.serving else in_service
                node = rotation[turn[0] % len(rotation)] if rotation else None
                turn[0] += 1
            if node is None:
                results.append((sent, False, "no node in service"))
                return
            code, body = get(PORTS[node], "/work/%d" % (i % 50), DEADLINE_S)
            ok = code == 200 and body == str((i % 50) ** 2)
            results.append((sent, ok, "ok" if ok else ("no answer in time" if code == 0 else "HTTP %d" % code)))

        mgr = threading.Thread(target=manager, daemon=True)
        mgr.start()
        total = int(rate * (sc["baseline_s"] + sc["fault_s"]))
        users, injected, then_done = ThreadPoolExecutor(600), False, "then" not in sc
        for i in range(total):            # steady traffic that does not slow down when the pool struggles
            due = t0 + i / rate
            if not injected and due - t0 >= sc["baseline_s"]:
                for n in faulty:
                    get(NODES[n], "/admin/fault/" + sc["fault"], 1.0)
                emit({"kind": "fault", "scenario": sid, "t": round(time.time() - t0, 2),
                      "fault": sc["fault"], "nodes": faulty})
                injected = True
            if injected and not then_done and due - t0 >= sc["baseline_s"] + sc["slow_s"]:
                for n in faulty:          # second fault: the node dies ("dead") or recovers ("none")
                    get(NODES[n], "/admin/fault/" + sc["then"], 1.0)
                emit({"kind": "fault", "scenario": sid, "t": round(time.time() - t0, 2),
                      "fault": sc["then"], "nodes": faulty})
                then_done = True
            wait = due - time.time()
            if wait > 0:
                time.sleep(wait)
            users.submit(one_request, i)
        users.shutdown(wait=True)
        stop.set()
        mgr.join()
        tick(final=True)                  # count the requests that finished after the last round
        if sbr:
            sbr.close("run ended")        # leave rotation, drain, stop
            flush_standby()               # standby_stop goes out before scenario_end
    finally:
        try:
            for pr in procs:
                pr.kill()
            for pr in procs:
                pr.wait()
        finally:
            if sbr:
                sbr.close("run aborted")  # no-op after a normal end; otherwise stops n5
                try:
                    flush_standby()       # abort path: close any open interval if t0 exists
                except Exception:
                    pass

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
    end = dict(summary, kind="scenario_end", scenario=sid)
    if sbr:                               # recomputed from the lines written above, so the log reproduces it
        fault_t = next((ln["t"] for ln in written if ln.get("kind") == "fault"), None)
        edges, prev = [], False
        for ln in written:
            if ln.get("kind") == "tick":
                if ln.get("signal") and not prev:
                    edges.append(ln["t"])
                prev = bool(ln.get("signal"))
        end.update(standby_node_seconds=node_seconds(written, sid),
                   serving_below_four_s=serving_below_four_s(written, sid),
                   first_serving_after_fault_s=first_serving_after_fault_s(written, sid),
                   signals=len(edges),
                   signals_before_fault=sum(1 for t in edges if fault_t is None or t < fault_t))
    emit(end)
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
    if "--scenarios" in a and "--id" in a:    # take one scenario unchanged from a file
        with open(opt("--scenarios", None)) as f:
            found = [x for x in json.load(f)["scenarios"] if x.get("id") == opt("--id", None)]
        if not found:
            sys.exit("scenario id not found: " + opt("--id", None))
        scenario = found[0]
    out = open(opt("--out", None), "w") if "--out" in a else None

    def sink(e):
        if out:
            out.write(json.dumps(e) + "\n")
            out.flush()

    try:
        print(json.dumps(run_scenario(pol, scenario, sink), indent=1))
    except StandbyPortBusy as e:
        sys.exit(str(e))
    finally:
        if out:
            out.close()
