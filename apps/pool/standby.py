# Pure decision logic for the optional fifth (standby) pool node.
# It decides once per tick whether to start, admit or stop the standby, and
# builds the extra tick fields. It reads no clock, process or network, so the
# same inputs always give the same answer and tests can check it exhaustively.
# The manager in pool.py observes the system and carries out each decision.
# Standard library only. Values come from design.md (Standby_Decider specification).

STRATEGIES = ("none", "always_on", "reactive", "prepared")
LINE_HIGH = 8            # waiting-line length that counts as high (20% of 40 places)
LINE_TICKS = 2           # consecutive ticks a line must stay high
HEALTH_FAIL_TICKS = 1    # one failed health check is enough for the health rule
CALM_TICKS = 20          # calm ticks (5.0 s) before reactive/prepared stop the standby
READY_TIMEOUT_TICKS = 40  # ticks (10 s) a warming standby may take before it is stopped

CORE_NODES = 4           # nodes that must be in service for a tick to count as calm


def new_state():
    # Fresh standby state: no process, no passes, no age, no calm ticks.
    return {"phase": "off", "passes": 0, "age": 0, "calm": 0}


def _line_hit(history):
    # Return a reason if an in-service node kept a high line for LINE_TICKS ticks.
    if len(history) < LINE_TICKS:
        return None
    window = history[-LINE_TICKS:]
    for node in sorted(window[-1].get("in_service", [])):
        values = [(obs.get("waiting") or {}).get(node) for obs in window]
        if all(v is not None and v >= LINE_HIGH for v in values):
            nums = " and ".join(str(v) for v in values)
            return "%s line %s for %d ticks" % (node, nums, LINE_TICKS)
    return None


def _health_hit(history):
    # Return a reason if an in-service node failed its health check this tick.
    if len(history) < HEALTH_FAIL_TICKS or not history:
        return None
    cur = history[-1]
    health = cur.get("health", {})
    for node in sorted(cur.get("in_service", [])):
        if health.get(node) is False:
            return "%s health check failed" % node
    return None


def leading_signal(history):
    # Return (signal, reason) from the last LINE_TICKS observations only.
    if not history:
        return False, None
    reason = _line_hit(history) or _health_hit(history)
    return (True, reason) if reason else (False, None)


def _counters(settings, history, state, signal):
    # Update passes, age and calm for this tick; returns a new state dict.
    st = dict(state)
    cur = history[-1]
    sb = cur.get("standby") or {}
    if st["phase"] == "warming":
        ok = sb.get("health") is True and sb.get("work_ok") is not False
        st["passes"] = st["passes"] + 1 if ok else 0
    if st["phase"] != "off":
        st["age"] += 1
    all_core = len(cur.get("in_service", [])) == CORE_NODES
    st["calm"] = st["calm"] + 1 if (not signal and all_core) else 0
    return st


def _stop_reason(strategy, st, sb):
    # Return why the standby must stop now, or None if it should stay.
    if st["phase"] == "off":
        return None
    if sb.get("alive") is False:
        return "standby process exited"
    if strategy in ("reactive", "prepared"):
        if st["calm"] >= CALM_TICKS:
            return "calm for %d ticks" % st["calm"]
        if st["phase"] == "warming" and st["age"] >= READY_TIMEOUT_TICKS:
            return "not ready after %d ticks" % st["age"]
    return None


def _start_reason(strategy, cur, signal, why):
    # Return why a standby should start now, or None if it should not.
    if strategy == "always_on":
        return "always_on setup"
    if strategy == "reactive" and cur.get("removed"):
        return "removed %s" % ", ".join(cur["removed"])
    if strategy == "prepared" and signal:
        return why
    return None


def standby_decide(settings, history, state):
    # Pick exactly one decision for this tick: returns (decision, reason, new_state).
    strategy = settings["strategy"]
    if strategy not in STRATEGIES:
        raise ValueError("unknown standby strategy: %r" % (strategy,))
    if not history:
        return "no_action", "", dict(state)
    cur = history[-1]
    sb = cur.get("standby") or {}
    signal, why = leading_signal(history)
    st = _counters(settings, history, state, signal)

    reason = _stop_reason(strategy, st, sb)
    if reason:
        st.update(phase="off", passes=0, age=0)
        return "stop", reason, st
    if (st["phase"] == "warming" and st["passes"] >= settings["readmit_passes"]
            and sb.get("work_ok") is True):
        st["phase"] = "serving"
        return "join", "%d passes and one correct work request" % st["passes"], st
    if st["phase"] == "off":
        reason = _start_reason(strategy, cur, signal, why)
        if reason:
            st.update(phase="warming", passes=0, age=0)
            return "start", reason, st
    prev_signal, _ = leading_signal(history[:-1])
    if signal and not prev_signal:
        return "raise_signal", why, st
    return "no_action", "", st


def tick_extras(policy, standby_obs, signal, calm, done_f, ok_f):
    # Extra tick-line fields; empty unless the policy has a standby setting.
    if "standby" not in policy:
        return {}
    obs = standby_obs or {}
    return {
        "standby": {"state": obs.get("state", "off"), "passes": obs.get("passes", 0),
                    "health": obs.get("health", False), "waiting": obs.get("waiting")},
        "signal": bool(signal), "calm": calm, "done_f": done_f, "ok_f": ok_f,
    }


# Log metrics. They read parsed evidence lines (dicts) and nothing else.
# "scenario" is a scenario id string, a dict with an "id" key, or None for all lines.

SERVING_TARGET = 4       # nodes that must be serving for a tick not to count as short


def _scenario_lines(lines, scenario):
    # Keep only the lines of one scenario, in their original order.
    sid = scenario.get("id") if isinstance(scenario, dict) else scenario
    return [ln for ln in lines if sid is None or ln.get("scenario") == sid]


def _time(line):
    # The scenario-relative time of a line as a float, or None if it has none.
    t = line.get("t")
    return float(t) if isinstance(t, (int, float)) and not isinstance(t, bool) else None


def _ticks(lines):
    # Tick lines that carry a time, in file order.
    return [ln for ln in lines if ln.get("kind") == "tick" and _time(ln) is not None]


def _fault_time(lines):
    # Time of the first fault line, or None when the run has none.
    for ln in lines:
        if ln.get("kind") == "fault" and _time(ln) is not None:
            return _time(ln)
    return None


def _serving(tick):
    # Nodes serving at a tick: core nodes in service plus the standby when it serves.
    state = (tick.get("standby") or {}).get("state")
    return len(tick.get("in_service") or []) + (1 if state == "serving" else 0)


def node_seconds(lines, scenario):
    # Cost: sum of stop.t - start.t over standby_start/standby_stop pairs (0.0 with no start).
    # A start with no stop is closed at the latest tick time, so the cost is not lost.
    mine = _scenario_lines(lines, scenario)
    total, start = 0.0, None
    for ln in mine:
        t = _time(ln)
        if t is None:
            continue
        if ln.get("kind") == "standby_start" and start is None:
            start = t
        elif ln.get("kind") == "standby_stop" and start is not None:
            total += max(0.0, t - start)
            start = None
    if start is not None:
        ends = [_time(tk) for tk in _ticks(mine)]
        total += max(0.0, max(ends) - start) if ends else 0.0
    return round(total, 2)


def ok_pct_during_fault(lines, scenario):
    # Availability as pool.py defines it (requests sent at or after baseline_s), from done_f and ok_f.
    ticks = [ln for ln in _scenario_lines(lines, scenario) if ln.get("kind") == "tick"]
    done = sum(int(tk.get("done_f") or 0) for tk in ticks)
    ok = sum(int(tk.get("ok_f") or 0) for tk in ticks)
    return round(100.0 * ok / max(1, done), 1)


def serving_below_four_s(lines, scenario):
    # Seconds with fewer than four nodes serving; each tick at or after the fault holds until the next tick.
    mine = _scenario_lines(lines, scenario)
    fault_t = _fault_time(mine)
    if fault_t is None:
        return 0.0
    ticks = [tk for tk in _ticks(mine) if _time(tk) >= fault_t]
    total = 0.0
    for tk, nxt in zip(ticks, ticks[1:]):
        if _serving(tk) < SERVING_TARGET:
            total += max(0.0, _time(nxt) - _time(tk))
    return round(total, 2)


def first_serving_after_fault_s(lines, scenario):
    # Seconds from the first fault line to the first tick with the standby serving; None if never.
    mine = _scenario_lines(lines, scenario)
    fault_t = _fault_time(mine)
    if fault_t is None:
        return None
    ticks = _ticks(mine)
    before = [tk for tk in ticks if _time(tk) <= fault_t]
    if before and (before[-1].get("standby") or {}).get("state") == "serving":
        return 0.0
    for tk in ticks:
        if _time(tk) >= fault_t and (tk.get("standby") or {}).get("state") == "serving":
            return round(_time(tk) - fault_t, 2)
    return None
