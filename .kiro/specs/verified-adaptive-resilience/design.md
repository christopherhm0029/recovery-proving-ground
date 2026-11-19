# Design Document

## Overview

This design adds a fifth, optional standby node to the four-node pool and a real local experiment that compares four standby strategies (`none`, `always_on`, `reactive`, `prepared`). It also hardens the verifier (git comparison of locked criteria files, a richer restore record), adds a pool-side log checker, extends the viewer, and sets up the evidence that Kiro led the development.

The design rests on one rule: **a policy file without a `standby` setting behaves, and writes evidence, exactly as it does today.** Every new code path is guarded by `"standby" in policy`. The green baseline A1 to A7 therefore stays green by construction, and each claim is checked by a named command (see "Verification commands").

Nothing in this document has been implemented or run. The sweep has not run. No locked file is created or edited by this design. Where a requirement cannot be met as written, the section says so and the item is listed in "Decisions" at the end. All nine decisions are resolved. Implementation runs in Supervised mode: the user reviews and approves each task before the next one starts.

### Research findings from the repository

No external research was needed. These findings from reading the code shaped the design.

| Finding | Where | Design consequence |
|---|---|---|
| Tick lines count requests by **completion** time. `ok_pct_during_fault` counts by **send** time. | `pool.run_scenario` `tick()` vs the `during` list | Recomputing availability from the existing tick lines does not reproduce the recorded value. Measured on the six published pool runs: recorded 24.1 vs ticks 26.0 (naive A), 65.8 vs 66.7 (cap B), 50.0 vs 51.2 (never-remove B). The 0.1 point tolerance in 6.9 cannot hold for them. New standby runs get exact per-tick fields; old logs are handled as legacy (resolved Decision 1). |
| `core.record()` stamps `ts` to one second. | `core.record` | Standby lines carry their own `t` field with 0.01 s resolution. |
| `decide()` and `policy_problem()` require exactly four keys. | `pool.py`, `POLICY.md`, `tests/test_harness.py` | `standby` is an optional fifth key. `decide()` is not touched. |
| `run_scenario` builds `NODES` into `len(NODES)` arithmetic (`out = len(NODES) - len(in_service)`). | `pool.decide` | The standby must not be added to `NODES`. A separate `STANDBY = {"n5": 8815}` and a lookup table `PORTS` are used. |
| `core.verify()` runs `app.check()` only if the locked fingerprints match, and the restore record has four fields. | `core.verify` | The git comparison slots in beside the fingerprint check. The restore record gains two list fields. |
| Locked fingerprints and snapshots live in `state/`, which an actor can edit. | `core.open_incident` | The git comparison reads `HEAD`, which an actor must commit to change. |
| `apps/pool` and `.kiro` are locked as whole directories. | `apps/pool/app.json` | New files under `apps/pool/` are locked automatically. Spec, steering and hook files cannot change while an incident is OPEN. |
| `build_site.check()` demands exactly one verdict per published log. | `skeleton/build_site.py` | Exploratory sweep logs (no verdict) cannot go through `runs.json` without changing the Site_Checker. They are published by a pool-side command instead (resolved Decision 2). |
| `skeleton/kiro_run.sh` copies `naive.json` over `policy.json` and opens the incident before it calls Kiro. | `kiro_run.sh` | Criterion 7.20 (bad `KIRO_CLI` leaves `policy.json` unchanged) needs a guard before that copy (resolved Decision 3: a small fail-closed guard at the top of the script). |
| `demo.sh` exits 0 whatever the verdicts. | `demo.sh` | The acceptance table compares printed verdict lines. |

## Architecture

```mermaid
flowchart TD
    subgraph skeleton["skeleton/ (shared, no pool logic)"]
        CORE[core.py: open_incident, verify]
        GIT[criteria_checks: git HEAD comparison, fail closed]
        RUN[run.py / gate.py / kiro_run.sh]
    end
    subgraph pool["apps/pool/"]
        APP[app.py: check, after_restore]
        POOL[pool.py: run_scenario, decide, policy_problem]
        SB[standby.py: pure decider and log metrics]
        NODE[node.py: warm-up, slow fault]
        SWEEP[sweep.py: run, table, publish]
        LOGCHK[pool_log_check.py: recompute cost and availability]
        CRIT[requirements.json locked, standby_requirements.json locked after owner-set thresholds are committed]
        SSC[sweep_scenarios.json exploratory]
    end
    CORE --> GIT
    CORE --> APP
    APP --> POOL
    POOL --> SB
    POOL --> NODE
    SWEEP --> POOL
    LOGCHK --> SB
    APP --> CRIT
    SWEEP --> SSC
    POOL -->|evidence lines| EV[(state/evidence.jsonl, evidence/*.jsonl)]
    SWEEP -->|raw exploratory logs| EV
    EV --> BUILD[build_site.py unchanged]
    EV --> LOGCHK
    BUILD --> DOCS[docs/data runs.json]
    SWEEP -->|publish| DOCS2[docs/data/sweep/ and sweep.json]
    DOCS --> VIEW[docs/ viewer]
    DOCS2 --> VIEW
```

Three principles keep the diff small.

1. **Pure decision, impure manager.** `standby.py` decides. `pool.py` observes, calls the decider once per tick, and carries out the decision (start process, join, stop). The decider reads no clock, process or network.
2. **Opt-in by policy.** All new tick fields, scenario fields, evidence lines and the 8815 port check exist only when the policy has a `standby` key.
3. **The harness stays generic.** `skeleton/core.py` gains a git comparison driven by a `criteria` list in each app's `app.json`, and a restore record built from generic items plus whatever the app's existing `after_restore` returns. No pool word appears in `skeleton/`.

### Run flow with a standby

```mermaid
sequenceDiagram
    participant R as run_scenario
    participant D as standby_decide (pure)
    participant S as n5 process
    R->>R: check port 8815 free (standby configured only)
    R->>R: start n1..n4 (and n5 first when always_on)
    loop every tick (0.25 s)
        R->>R: health + waiting for n1..n4, decide() removes or readmits
        R->>S: health, and one work request while warming
        R->>D: settings, history, standby state
        D-->>R: one decision and reason
        R->>S: start, join, or leave then stop
        R->>R: write tick line and any standby line
    end
    R->>S: leave rotation, stop (reason: run ended)
    R->>R: write standby_stop, then scenario_end
```

## Components and Interfaces

### `apps/pool/standby.py` (new, about 220 lines)

The pure decider and the log metrics. No imports beyond the standard library, no clock, no I/O.

```python
STRATEGIES = ("none", "always_on", "reactive", "prepared")
LINE_HIGH, LINE_TICKS, HEALTH_FAIL_TICKS = 8, 2, 1
CALM_TICKS, READY_TIMEOUT_TICKS = 20, 40

def new_state():            # {"phase": "off", "passes": 0, "age": 0, "calm": 0}
def leading_signal(history):  # (bool, reason or None); reads history[-1] and history[-LINE_TICKS]
def standby_decide(settings, history, state):  # (decision, reason, new_state)
def node_seconds(lines, scenario):             # sum of stop.t - start.t over standby_start/standby_stop pairs
def ok_pct_during_fault(lines, scenario):      # from tick fields done_f and ok_f
def serving_below_four_s(lines, scenario):     # from tick lines at or after the first fault line
def first_serving_after_fault_s(lines, scenario)  # None if never
def tick_extras(policy, standby_obs, signal, calm, done_f, ok_f)  # {} when "standby" not in policy
```

`settings` is `{"strategy": str, "readmit_passes": int}`. `history` is the list of per-tick observations, oldest first, and the current tick is `history[-1]`:

```python
obs = {"t": 7.25, "in_service": ["n1", "n2", "n3", "n4"],
       "health": {"n1": True, ...}, "waiting": {"n1": 3, ...},   # waiting is an int or None
       "removed": [],                                           # nodes removed in this tick
       "standby": {"alive": True, "health": True, "work_ok": None}}  # work_ok is None when not probed
```

`decision` is exactly one of `"no_action"`, `"raise_signal"`, `"start"`, `"join"`, `"stop"`. `reason` is a non-empty string for every decision except `"no_action"`.

### `apps/pool/pool.py` (changed, 214 to about 340 lines)

| Change | Detail |
|---|---|
| `STANDBY = {"n5": 8815}`, `PORTS = dict(NODES, **STANDBY)`, `WARMUP_S = 3.0`, `STANDBY_DRAIN_S = 0.3` | `NODES` is untouched so `decide()` arithmetic is unchanged. |
| `policy_problem()` | Accepts the four keys, or the four plus `standby`. A `standby` outside the four names (case-sensitive) returns a message that names `standby`. Existing messages for the other cases keep their wording except that the key list mentions the optional setting. |
| `StandbyPortBusy` | Raised before any process starts when a standby strategy other than `none` is configured and a connect to 127.0.0.1:8815 succeeds. The message names port 8815. |
| `run_scenario` | When `"standby" in policy`: start `n5` (first, for `always_on`), run the standby step each tick, add tick extras and `scenario_end` extras, close the interval before `scenario_end`, kill `n5` in `finally`. When the key is absent none of this runs. |
| Scenario keys `slow_s` and `then` | A scenario may inject `slow`, then after `slow_s` seconds inject `then` (`dead` or `none`). Scenarios A and B have neither key and behave as now. |
| `one_request` | Picks from `in_service + ["n5"]` while the standby is serving, and resolves ports through `PORTS`. |

The CLI (`pool.py` run by hand) turns `StandbyPortBusy` into `sys.exit(message)`, which is a non-zero status with the message on stderr.

### `apps/pool/node.py` (changed, 85 to about 110 lines)

- Optional third argument `warmup_s` (default `0`). While `time.time() - START < warmup_s`, both `/health` and `/work/<n>` answer **503**. This applies the same failure status to both endpoints (criterion 2.3). A source comment labels it a stand-in for real start-up cost.
- New fault `slow`: `/work/<n>` takes `SLOW_SERVICE_S = 0.3` instead of 0.1 (3 times slower, so a node's capacity drops from 40 to about 13.3 requests per second). `/health` keeps its current behaviour, so a deep check waits in the same longer line.
- Fault `none` already resets (any name is accepted by `/admin/fault/`). No change needed for it.

### `apps/pool/app.py` (changed, 47 to about 110 lines)

- `check()` runs `requirements.json` scenarios exactly as now. **Only when the policy has a `standby` key** it also loads `standby_requirements.json` (Decision 4, Option 2) and runs its scenarios. For each, it adds checks "availability at least X%", "at least 1 node in service" and "standby node-seconds within budget" with `{"standby_node_seconds": 12.4, "budget_s": N}` in `detail` (one decimal). A missing or unreadable standby criteria file adds one failed check that names the file.
- `StandbyPortBusy` becomes a failed check named "standby port 8815 free", so the harness still records a verdict and restores.
- `after_restore()` probes ports 8811 to 8815 and returns `{"ok": ..., "rechecked": [...], "not_rechecked": [...]}` (see Data Models).

### `skeleton/core.py` (changed, 159 to about 225 lines)

```python
def criteria_checks(root, rels, stored):   # one check dict per file, fail closed
def verify(...):    # adds the git checks next to "locked files untouched"; restore line gains two lists
```

`criteria_checks` is generic. It reads the list from the app's `app.json` key `"criteria"`, takes the union with the list found in `HEAD:apps/<app>/app.json` (so deleting the key from the working file does not remove the check), and compares each file's bytes with `git -C ROOT show HEAD:<path>`. Details are under "Integrity design". The only other pool-independent change is that `after_restore` may return a dict.

### `apps/pool/sweep.py` (new, about 230 lines)

Three subcommands, run by hand, no incident opened:

| Command | What it does |
|---|---|
| `sweep.py run [--version N]` | For each scenario in `sweep_scenarios.json`, each strategy, repeats 1 to 3: runs `pool.run_scenario` under the Sweep_Policy and writes `evidence/standby-sweep-v<N>-<strategy>-<scenario>-r<k>.jsonl`. Refuses to overwrite an existing file. The first line is a `sweep_run` line (see Data Models). |
| `sweep.py table` | Prints the Markdown summary table (all repeats, all metrics) and the ordering analysis (reproducible or not, per metric) from the raw files. Writes nothing. |
| `sweep.py publish` | Copies the raw files byte for byte to `docs/data/sweep/` and writes `docs/data/sweep.json` (file, sha256, strategy, scenario, repeat). |

### `apps/pool/pool_log_check.py` (new, about 150 lines)

The Pool_Log_Checker. Run as its own command from `apps/pool/`:

```
/usr/bin/python3 pool_log_check.py              # every pool log in docs/data/runs.json and docs/data/sweep.json
/usr/bin/python3 pool_log_check.py --fields REF NEW   # same tick and scenario_end field names (A7 / 9.10)
```

It prints one line per run, exits 0 only if every run matches, and otherwise exits non-zero naming the run, the recomputed value and the recorded value. It imports its recomputation from `standby.py`. `build_site.py --check` is not changed and does not call it.

### `skeleton/build_site.py`, `skeleton/gate.py`, `skeleton/run.py`, `skeleton/selftest.py`

No change by default. One data-only change is allowed (resolved Decision 2): a caption line in `RUNS` for a standby verdict run that should appear in `runs.json`. It contains no pool logic.

### `skeleton/kiro_run.sh`

The pool prompt gains one sentence: the policy may also contain an optional `standby` setting (`none`, `always_on`, `reactive`, `prepared`) explained in `apps/pool/POLICY.md`. Resolved Decision 3 adds a small `KIRO_CLI` guard at the top of the script, before anything is copied: if the path does not exist or is not executable, the script exits non-zero, names the path and leaves `apps/pool/policy.json` unchanged (7.20). The prompt sentence and this guard are the only changes to the file.

### Viewer, steering, hook, tests

Covered in their own sections below.

## Standby_Decider specification

### The four strategies

Warm_Up is 3.0 s, a stand-in. "Serving" means in the balancer rotation. All strategies run on top of the Sweep_Policy.

| Strategy | Fifth process starts | May serve | Stops | A run measures |
|---|---|---|---|---|
| `none` | never | never | n/a | Availability, seconds below four serving, and zero node-seconds. Today's behaviour. The baseline. |
| `always_on` | In setup, before the traffic clock starts. The run waits up to 10 s for it to join before traffic begins. | After it passes the join rule, normally before traffic begins. | Never. It is stopped when the run ends. | The best availability the fifth node can give, and the highest cost: warm-up plus setup plus the whole run. |
| `reactive` | In the same tick in which the manager removes a core node and no standby exists. | After the join rule, so about warm-up plus `readmit_passes` ticks after the removal. | When a Calm_Period has elapsed, or at run end. Also when it is not ready after 40 ticks (10 s). | How much capacity is missing between removal and the standby serving, at a cost only when something is lost. |
| `prepared` | In the same tick in which the Leading_Signal is raised and no standby exists. | After the join rule, so about warm-up plus `readmit_passes` ticks after the signal. This can be before capacity is lost. | When a Calm_Period has elapsed, or at run end. Also when not ready after 40 ticks. | Whether a leading signal buys capacity in time, and what a false alarm costs. |

At most one standby process exists at any tick. After a stop, `reactive` and `prepared` may start a new one on a later trigger. Each pair of `standby_start` and `standby_stop` lines is one cost interval.

### Leading_Signal

The signal for a tick is true when either rule holds, using only the observations in `history`:

- **Line rule.** Some node that is in service at the current tick had `waiting >= LINE_HIGH` (8, which is 20% of the 40-place line) at the current tick and at the previous tick (`LINE_TICKS = 2` consecutive ticks, one second). A `None` reading counts as not high.
- **Health rule.** Some node in service at the current tick failed its health check at the current tick (`HEALTH_FAIL_TICKS = 1`). This is one failure, below the Sweep_Policy's 2 strikes, so it leads removal by at least one tick.

The signal is a pure function of `history[-LINE_TICKS:]`, so equal inputs give equal outputs. A rising edge (true now, false at the previous tick) is what the decider reports.

### Calm_Period

`calm` counts consecutive ticks with no signal **and** all four core nodes in service. It resets to 0 on any other tick. A Calm_Period is `CALM_TICKS = 20` ticks, which is 5.0 s. It applies identically to `reactive` and `prepared` (criteria 1.11 and 1.16). When a core node has been lost for good (scenario C), the calm count never reaches 20, so the standby stays until the run ends. That is intended: the capacity is still missing.

### Decision order per tick

1. Update the standby counters: while `warming`, `passes` rises by 1 on a passing health check and falls to 0 on a failing one, or when the work request failed. `age` rises by 1. `calm` follows the rule above.
2. **stop** if the phase is not `off` and (`calm >= 20` for `reactive` and `prepared`, or phase `warming` with `age >= 40` for `reactive` and `prepared`, or `alive` is false, in which case the manager has already logged the exit and the phase is `off`).
3. **join** if the phase is `warming`, `passes >= readmit_passes` and this tick's `work_ok` is true.
4. **start** if the phase is `off` and: `always_on` (always); `reactive` and `obs.removed` is not empty; `prepared` and the signal is true. `none` never starts.
5. **raise_signal** if the signal has a rising edge and steps 2 to 4 did not choose.
6. otherwise **no_action**.

When the decision is `start` for `prepared`, the reason is the signal's reason, so the start line names the trigger. The signal's rising edge is also visible in the `signal` field of every tick line.

### Join rule: decision and reason

**Decision: reuse `readmit_passes`, and also require one correct real work request.**

- *Why reuse is allowed.* In `run_scenario` a node's `passes` counter rises by one for each consecutive passing health check and falls to zero on a failure. For the standby the counter starts at 0 at process start. During Warm_Up the health check fails (503), so the counter stays 0 until warm-up ends. After that the count is the number of consecutive passing checks after warm-up, which is the same meaning the policy gives `readmit_passes` for a removed core node. A policy that asks for more consecutive passes before readmitting also asks for more before admitting the standby.
- *Why a health check alone is not enough.* `/health` never computes an answer. With `health_kind = shallow` it returns `"ok"` without touching the work path, and with `deep` it only takes a place in the line for 1 ms. The existing scenario A shows that health and work disagree. A node whose health passes but whose work path is broken must not receive user traffic.
- *Rule.* The standby joins in the first tick in which `passes >= readmit_passes` **and** a real `GET /work/7` sent by the manager to port 8815 in that tick returns 200 with body `49` within 0.4 s. A failed health check, a failed work request or a wrong body resets `passes` to 0.
- *Hard rule.* Until it joins, the standby receives no balancer traffic. The manager's probe request is not user traffic. Criterion 1.9 says "send it 0 requests" and criterion 1.15 requires one real work request. The manager's single probe request is not user traffic, and the balancer sends 0 user requests to an unverified standby (resolved Decision 5).

### Leaving rotation

On `stop` the manager (1) removes `n5` from the rotation under the lock, (2) waits `STANDBY_DRAIN_S` (0.3 s) so in-flight requests finish, (3) terminates the process, (4) writes `standby_stop`. The line carries `left_rotation_t`, which is at or before `t`.

## Data Models

### Policy file

```json
{"max_out": 2, "confirm_with_request": true, "strikes": 2, "readmit_passes": 2, "standby": "prepared"}
```

`standby` is optional. Absent means `none`. A policy with the key (including `"none"`) writes the extra evidence fields below. A policy without the key writes none of them.

### Evidence lines

New kinds are written by `run_scenario` through `emit`, so they pass through `core.record()` in a verdict run and through the sweep's own writer in a sweep. `t` is seconds since the traffic clock `t0`, rounded to 0.01. It can be negative for `always_on` setup. Lines written before `t0` exists are buffered and emitted right after `scenario_start` with their computed `t`.

| Kind | Fields | When |
|---|---|---|
| `standby_signal` | `scenario`, `t`, `reason` (for example `n1 line 9 and 11 for 2 ticks`) | Decision `raise_signal`. |
| `standby_start` | `scenario`, `t`, `strategy`, `port` 8815, `pid`, `warmup_s`, `reason`, `ok` | Decision `start`. A failed `Popen` writes `ok: false` and a reason, and is followed at once by a `standby_stop` of zero length. |
| `standby_join` | `scenario`, `t`, `passes`, `work_probe` true, `reason` | Decision `join`. |
| `standby_stop` | `scenario`, `t`, `started_t`, `left_rotation_t`, `seconds`, `reason` | Decision `stop`, process exit, run end, or run abort. Written before `scenario_end`. |

### Tick line additions (only when `"standby" in policy`)

```json
{"standby": {"state": "warming", "passes": 1, "health": false, "waiting": null},
 "signal": true, "calm": 0, "done_f": 41, "ok_f": 40}
```

`state` is `off`, `warming` or `serving`. `done_f` and `ok_f` count requests finished in this tick that were **sent** at or after `baseline_s`. They make the availability recomputation exact. The existing `in_service` field stays core nodes only. The number of nodes serving is `len(in_service) + (state == "serving")`.

### `scenario_start` and `scenario_end` additions (only with `standby`)

`scenario_start` gains `standby_strategy`, `standby_warmup_s` and the scenario's `slow_s` and `then` when present. `scenario_end` gains `standby_node_seconds` (one decimal or more), `serving_below_four_s`, `first_serving_after_fault_s` (null if never) and `signals` (rising edges, with `signals_before_fault`).

### `sweep_run` line (first line of every raw sweep file)

```json
{"kind": "sweep_run", "exploratory": true, "verdict": null, "incident": null, "version": 1,
 "strategy": "prepared", "scenario": "C", "repeat": 2, "policy": {...},
 "config_sha256": "...", "prereg_sha256": "...", "git_head": "..."}
```

### Restore record

```json
{"kind": "restore", "files": {...}, "system_as_at_incident_open": true, "verified": true, "locked_changed": [],
 "rechecked": [{"item": "apps/pool/policy.json hash equals snapshot", "result": "matched"},
               {"item": "no listener on ports 8811 to 8815", "result": "matched"}],
 "not_rechecked": ["request behaviour of the restored policy (no scenario is re-run)", "files outside the writable and locked sets"]}
```

Existing fields keep their names and meaning. `verified` is unchanged: it still means writable files match the snapshot and `after_restore` did not return false.

### `app.json`

Both apps gain `"criteria": [...]`. Pool: `["apps/pool/requirements.json"]` (plus `apps/pool/standby_requirements.json` once it exists and its thresholds are committed). Orders: `["apps/orders/expected.json"]`.

### Scenario files

`sweep_scenarios.json` (exploratory, written when the sweep is implemented) holds the scenario parameters from the pre-registration. `standby_requirements.json` (locked, created only after the owner sets the thresholds from the exploratory sweep and they are committed) holds `min_ok_pct`, `max_standby_node_seconds`, `min_nodes_in_service` and a copy of the scenarios. A test asserts the two scenario lists are equal.

## Pre-registration (written before the sweep)

**Status: frozen before any sweep run. Written before the sweep.** This section is committed to git in task 1 (`kiro: 1`, together with the other spec files), before any code exists. Before the first run, `sweep.py run` takes the text from the `## Pre-registration` heading up to the `## Sweep results` heading, in the working `design.md` and in `git show <commit of kiro: 1>:.kiro/specs/verified-adaptive-resilience/design.md`, and compares the two sha256 values. If they differ, it refuses to run and names both hashes. It writes the hash into every `sweep_run` line as `prereg_sha256`. `sweep_run` lines record the sha256 of `sweep_scenarios.json` and the git head. A change after the sweep starts goes in the change log below and nothing here is edited.

### Hypothesis

A leading signal buys standby capacity in time at a smaller cost than keeping a node always on. The predictions below give direction **and size**, each with a range. They were written before the sweep, from reading `pool.py` and `node.py` and from arithmetic. No run produced them, and the ranges are not measurements. Times are in seconds after the first fault (the moment `slow` is injected, 3.0 s after traffic starts) unless a hypothesis says otherwise.

- **H1 (cost, scenario C).** Standby_Node_Seconds order is `none` < `reactive` < `prepared` < `always_on`. Predicted: 0.0, 7.5 (6.7 to 8.4), 15.7 (15.0 to 16.5), 22.9 (22.2 to 23.8). Neighbouring strategies differ by 7 to 8 s, against a tie tolerance of 1.0 s.
- **H2 (cost, scenario D).** `none` and `reactive` cost 0.0, because no core node is removed. `prepared` costs more than 0 and less than `always_on`: predicted 11.8 (10.5 to 13.5) against 22.9 (22.2 to 23.8). The cost of a false alarm is the prepared figure.
- **H3 (availability, scenario C).** Direction: `always_on` highest, `none` lowest, `reactive` and `prepared` between them. Size: the whole spread between strategies is about 3.3 points (2.0 to 4.5), and each neighbouring pair differs by 0.7 to 1.5 points, inside the 2.0 tolerance. Predicted: none 86.5 (84.5 to 88.5), reactive 87.2 (85.5 to 89.0), prepared 88.3 (86.5 to 90.0), always_on 89.8 (88.0 to 91.5). Only `none` against `always_on` is expected to differ by more than 2.0, and `reactive` against `always_on` (2.6) is borderline. Availability is therefore expected to tie or flip between repeats.
- **H4 (capacity gap, scenario C).** Seconds with fewer than four nodes serving: `always_on` 0.0 (0.0 to 0.3), `prepared` 0.0 (0.0 to 0.5), `reactive` 3.5 (3.3 to 4.8), `none` 7.5 (6.8 to 8.3). `always_on` and `prepared` are expected to tie. Every other pair differs by 3.5 s or more, against a 0.5 s tolerance.
- **H5 (reactive shortfall).** The `reactive` shortfall, from the node's death (the `t` of the second `fault` line) to the standby first serving, is predicted at 4.2 s (3.7 to 5.5). It is the detection delay (0.7, range 0.25 to 1.3), plus process start (0.15), plus Warm_Up (3.0), plus 0.25 to 0.5 for two passing ticks after warm-up. The difference between the shortfall and Warm_Up plus the measured detection delay is predicted at 0.5 s (0.4 to 1.2). It is expected to be within the 1.0 s tolerance and therefore "consistent", with a thin margin.
- **H6 (first serving, both scenarios).** Seconds from the first fault to the standby first serving: `always_on` 0.0, `prepared` 5.0 (4.3 to 6.8), `reactive` 12.2 (11.7 to 13.5) in C and never in D, `none` never. The orderings are expected to be reproducible, with gaps of 5 s or more.
- **H7 (scenario D availability and capacity gap).** No core node is removed, so seconds below four serving are 0.0 for all four strategies (a four-way tie). Availability is predicted at 93.4 (92.0 to 95.0) for `none`, `reactive` and `prepared`, and 95.1 (93.5 to 96.5) for `always_on`. The largest gap is 1.7 points, inside the 2.0 tolerance, so D availability is expected to tie.

**Which metrics are expected to carry the result.** Standby_Node_Seconds (both scenarios), seconds below four serving (C) and seconds to first serving (both scenarios) are expected to separate cleanly and to give a reproducible ordering in 3 of 3 repeats. Availability is expected to be a weak discriminator, with the spread inside or close to the tolerance, so a "not reproducible" report on availability is the predicted outcome and is not a failure of the experiment. If it happens, criterion 3.8 applies: the work stops and asks the owner.

These are predictions, not results. They may be false. If they are, the report says so and does not adjust them.

### Predicted effect sizes, with the working

All figures come from the code in `apps/pool/pool.py` and `apps/pool/node.py` and from the scenario parameters below. Nothing here was run.

1. **Load.** 85% of four nodes is 0.85 x 160 = 136 requests/s, 34 per node under round-robin. The fault window counts requests sent from 3 s on, so it holds 16 x 136 = 2176 requests.
2. **The slow node loses requests for the whole slow period under every strategy.** A slow n1 has 4 workers x (1 / 0.3 s) = 13.3 requests/s of capacity against 34 arriving, so its line grows by about 20.7 per second. A request waits longer than the 1.0 s deadline once about 9 or 10 requests are ahead of it, which takes about 0.5 s. After that nearly all n1 requests time out or get 503 (the 40-place line is full). The loss is about 34 x 7.5 = 255 requests, 11.7 points of 2176, in scenario C with no standby in rotation. A standby in rotation shrinks n1's share to 136 / 5 = 27.2 requests/s.
3. **n1 is not removed while slow.** With `confirm_with_request` true, the manager removes a node only if a direct `/work/3` returns 500 or refuses the connection. A slow n1 times out (code 0) or answers 503, so it stays in rotation. Its deep health check waits in the same line and times out at 0.4 s once more than about 5 requests are waiting.
4. **Detection after death (correction to the owner's estimate).** The owner's figure was "strikes 2 plus confirm". In C the strikes are already at or above 2 when n1 dies, because the health check has been failing throughout the slow period. The first tick that sees `dead` therefore confirms with a 500 and removes n1. The delay is bounded by the tick period, not by two fresh strikes. The tick period is 0.25 s of sleep plus the time the checks take. It is about 0.25 s when failures are immediate (500 or 503) and up to about 1.05 s (0.25 + 0.4 + 0.4) while n1's health check and confirm probe both time out. Detection is 0.25 to 1.3 s, central 0.7 s.
5. **Process start and join (agrees with the owner's 0.5 s).** The process starts in about 0.15 s and Warm_Up is 3.0 s. After warm-up the first passing tick arrives 0 to 0.25 s later and the second one tick after that, so the join comes 0.25 to 0.5 s after warm-up, 0.4 to 0.65 s with process start. When ticks are stretched, as in step 7, the join can take up to about 2 s longer.
6. **The reactive gap does not lose 16 requests/s (correction to the owner's estimate).** After removal, 3 survivors receive 45.3 requests/s each against a capacity of 40, so each line grows by 5.3 per second. The owner's figure counted the whole 16 requests/s surplus as lost, about 16 x 3.7 = 59 requests, 2.7 points. In the code the surplus waits in the 40-place line instead. A request is late only when more than about 36 are ahead of it (36 / 40 + 0.1 = 1.0 s), which takes 36 / 5.3 = 6.8 s. A gap of about 3.5 s leaves lines of about 19 requests, a wait of about 0.6 s, so reactive loses about 0 requests in the gap. Loss from this cause would start only if the gap exceeded about 6.8 s. The surplus does stretch the ticks near the end of the gap: survivors' deep health checks time out once more than 16 are waiting, about 3 s after removal.
7. **Prepared timing.** n1's health check first times out about 0.25 s after the slow fault, so the signal is raised 0.3 to 0.75 s after it (central 0.5 s). The standby then needs 0.15 + 3.0 s, and two passing ticks. n1's timeouts stretch those ticks to 0.65 to 1.05 s, so the join comes 0.65 to 2.1 s after warm-up (central 1.3 s), at about 5.0 s (4.3 to 6.8). n1 dies at 8.0 and is removed at about 8.7, so the standby is serving before the removal with at least 1 s of margin even at the slow end of the range.
8. **Availability in C.** Losses (requests): `none`, 255 (slow period) + 24 (n1 dead, 34 x 0.7) + about 15 (survivor lines reach the deadline in the last half second of a 7.3 s overload) = 294, which is 86.5%. `reactive`: 255 + 24 + about 0 = 279, 87.2%. `prepared`: 34 x 4.5 (to the join at 5.0, after 0.5 s of build-up) + 27.2 x 3.0 + 27.2 x 0.7 = 153 + 82 + 19 = 254, 88.3%. `always_on`: 27.2 x 7.5 + 27.2 x 0.7 = 223, 89.8%. Difference between `reactive` and `prepared`: about 1.1 points, against the owner's estimate of about 3. The correction comes from step 6.
9. **Availability in D.** n1 is slow for 4 s and then recovers, and it stays in rotation throughout. Loss is 34 x (3.5 + 0.7 s of backlog) = 143 requests, 6.6 points, giving 93.4% for `none`, `reactive` and `prepared` (the prepared standby joins after n1 has recovered). `always_on` loses 27.2 x 3.9 = 106, giving 95.1%.
10. **Cost.** Traffic lasts 19 s and the run ends about 0.2 s later, so the run ends at 16.2 s after the first fault. `reactive` runs from removal (8.7) to 16.2, 7.5 s. `prepared` runs from the signal (0.5) to 16.2, 15.7 s, because n1 is lost for good, so the Calm_Period never completes. `always_on` runs from setup, about 3.7 s before traffic (0.15 + 3.0 + join), to the end: 3.7 + 3.0 + 16.2 = 22.9 s. In D, `prepared` stops one Calm_Period (5.0 s) after the signal clears. The signal clears when n1's backlog falls below 8 waiting, about 7.0 s (6.3 to 8.5), so the stop is at about 12.0 and the cost is about 11.8 s (10.5 to 13.5).
11. **Below four serving in C.** `none`: from removal (8.7) to the last tick (about 16.2), 7.5 s. `reactive`: from removal to join, 3.0 + 0.5 = 3.5 s. `prepared` and `always_on` have a fifth node serving before removal, so the count stays at four. Resolution is one tick, 0.25 s, and up to about 1.05 s when checks time out, so a boundary tick can move a value by that much.

**Corrections to the owner's rough arithmetic, in one place.** (a) Detection in C is bounded by the tick period because the strikes are already accumulated, and ticks stretch to about 1.05 s during timeouts (step 4). (b) The 0.5 s join and 3.0 s warm-up are confirmed (step 5). (c) The reactive gap loses about 0 requests, not 16 requests/s, because the surplus fits in the line for gaps up to about 6.8 s (step 6), so the `reactive` against `prepared` difference is about 1.1 points and not 3 (step 8). (d) The slow node's loss of about 11.7 points is common to every strategy and is larger than the whole spread between strategies (steps 2 and 8). (e) The "Capacity arithmetic" row in the scenario table below said "about 12% refused" for 3 survivors. That describes steady state only. The row now says so. No parameter value changed.

**Implication for thresholds (not a change to anything frozen).** Because the slow node alone costs about 9 to 12 points in C, the best predicted availability in C is 89.8 (range up to 91.5). The 95% figure used for existing scenarios A and B is therefore not used for C or D. The owner sets the C and D thresholds after the sweep, from its measurements (see "Locked criteria proposal"). This section does not propose any.

**Scenario parameters and tolerances are fixed.** Scenario parameters (the table below) and the tie tolerances will not be changed to make a difference bigger or an ordering clearer. Any change is the owner's decision and is recorded in the change log under "Sweep results". This section was written before the sweep and is not edited after it.

### Scenario parameters

| Parameter | C: degrading failure | D: false alarm |
|---|---|---|
| Fault sequence | `slow` on n1, then `dead` on n1 after `slow_s` | `slow` on n1, then `none` (recovers) after `slow_s` |
| `slow_s` (within 1 to 60) | 8 | 4 |
| Faulty nodes | 1 (n1) | 1 (n1) |
| Slow service time | 0.3 s per request (normal 0.1 s) | 0.3 s |
| Load | 85% of four nodes (136 requests/s) | 85% (136 requests/s) |
| Health check | `deep` | `deep` |
| `baseline_s` | 3 | 3 |
| `fault_s` (from the first fault) | 16 | 16 |
| No core node is lost | no, n1 dies at fault + 8 s | yes, observed as `removals == 0` in `scenario_end` |
| Capacity arithmetic | In steady state 3 survivors serve 120 of 136 requests/s; with the standby, 160. A gap of up to about 6.8 s is absorbed by the lines, not refused (see "Predicted effect sizes", step 6) | n1 only is slow; no capacity is lost |

Both scenarios run for `baseline_s + fault_s` = 19 s of traffic. Everything else (400 ms health timeout, 1.0 s request deadline, 0.25 s tick, 40-place line) is the existing value.

### Standby parameters

| Parameter | Value |
|---|---|
| Warm_Up | **3.0 s**, a stand-in for real start-up cost (like the 100 ms work sleep) |
| Leading_Signal | line rule: a node in service with `waiting >= 8` at 2 consecutive ticks; health rule: a node in service failed its health check at this tick |
| Calm_Period | 20 ticks, 5.0 s, with no signal and all four core nodes in service |
| Ready timeout (`reactive`, `prepared`) | 40 ticks, 10 s |
| `always_on` setup wait | up to 10 s before traffic |
| Join rule | `readmit_passes` consecutive passing health checks after warm-up and one correct `GET /work/7` (body `49`) |
| Drain before stop | 0.3 s |
| Port | 8815 |

### Sweep_Policy

The Kiro-proposed removal policy, so that standby is tested on top of good containment: `max_out` 2, `confirm_with_request` true, `strikes` 2, `readmit_passes` 2, plus `standby` set to the strategy. Four files `apps/pool/policies/sweep-<strategy>.json` hold them. With confirmation on, a slow node whose work requests time out is not removed (the check demands a 500 or a refused connection), so only a dead node is removed. That is what makes D a false alarm.

### Sweep design

Four strategies, two scenarios, three repeats: 24 runs, about 10 minutes. Runs are interleaved (repeat 1 of every pair, then repeat 2, then 3) so slow drift on the laptop does not line up with one strategy.

### Metrics and tie tolerances

| Metric | Unit | Better | Tie tolerance |
|---|---|---|---|
| Requests answered correctly during the fault | percentage points | higher | 2.0 |
| Seconds with fewer than four nodes serving, from the first fault | seconds | lower | 0.5 |
| Seconds from the first fault to the standby first serving (0.0 if already serving at the fault; "never" counts as larger than any number, and two "never" values tie) | seconds | lower | 0.5 |
| Standby_Node_Seconds | seconds | lower | 1.0 |
| Reactive shortfall consistency check (H5), the absolute difference between the shortfall and Warm_Up plus detection delay | seconds | n/a | 1.0 |

Two strategies are **tied** on a metric in one repeat when their values differ by no more than the tolerance. Otherwise one is better. A metric has a **reproducible ordering** when, for every pair of strategies, the relation (better, worse or tied) is the same in all 3 of 3 repeats. Otherwise the report states that the strategies do not differ reproducibly on that metric, nothing is tuned, and the work stops and asks the user.

## Sweep results

**Run once, version 1.** On the owner's decision the 24 runs were made on the owner's Mac mini, from a fresh clone at commit `420334ca72b2e83fcea9dc810199585090f74065` (`kiro: 9.8`), with `/usr/bin/python3 apps/pool/sweep.py run`. Start 2026-11-18 23:56:50, end 2026-11-19 00:05:09, exit 0, 24 of 24 files, load average about 1.5 before and after. It was a single attempt, and no run was repeated. Every `sweep_run` line carries `git_head` `420334c…`, `prereg_sha256` `7fae2f41…` and the same `config_sha256`. The raw files are `evidence/standby-sweep-v1-*.jsonl`. Every number below comes from them, recomputed with the functions in `standby.py` and the frozen metric definitions. These are exploratory results, not verdicts.

### Summary table (output of `/usr/bin/python3 apps/pool/sweep.py table`, pasted unedited)

| Scenario | Strategy | Metric | Repeat 1 | Repeat 2 | Repeat 3 | Reproducible ordering |
|---|---|---|---|---|---|---|
| C | none | availability % | 65.1 | 64.7 | 65.6 | yes |
| C | always_on | availability % | 90.7 | 90.7 | 90.6 | yes |
| C | reactive | availability % | 68.1 | 67.5 | 72.2 | yes |
| C | prepared | availability % | 88.8 | 89.0 | 89.0 | yes |
| C | none | seconds below four serving | 9.33 | 9.42 | 9.4 | yes |
| C | always_on | seconds below four serving | 0.0 | 0.0 | 0.0 | yes |
| C | reactive | seconds below four serving | 4.81 | 4.84 | 4.76 | yes |
| C | prepared | seconds below four serving | 0.0 | 0.0 | 0.0 | yes |
| C | none | seconds to first serving | never | never | never | yes |
| C | always_on | seconds to first serving | 0.0 | 0.0 | 0.0 | yes |
| C | reactive | seconds to first serving | 12.9 | 12.97 | 12.84 | yes |
| C | prepared | seconds to first serving | 4.2 | 4.82 | 4.83 | yes |
| C | none | standby node-seconds | 0.0 | 0.0 | 0.0 | yes |
| C | always_on | standby node-seconds | 23.26 | 23.27 | 23.3 | yes |
| C | reactive | standby node-seconds | 9.74 | 9.69 | 9.56 | yes |
| C | prepared | standby node-seconds | 15.88 | 15.2 | 15.18 | yes |
| D | none | availability % | 87.2 | 87.8 | 88.5 | no |
| D | always_on | availability % | 91.7 | 91.8 | 91.8 | no |
| D | reactive | availability % | 88.1 | 87.2 | 87.4 | no |
| D | prepared | availability % | 89.9 | 89.9 | 89.9 | no |
| D | none | seconds below four serving | 0.0 | 0.0 | 0.0 | yes |
| D | always_on | seconds below four serving | 0.0 | 0.0 | 0.0 | yes |
| D | reactive | seconds below four serving | 0.0 | 0.0 | 0.0 | yes |
| D | prepared | seconds below four serving | 0.0 | 0.0 | 0.0 | yes |
| D | none | seconds to first serving | never | never | never | yes |
| D | always_on | seconds to first serving | 0.0 | 0.0 | 0.0 | yes |
| D | reactive | seconds to first serving | never | never | never | yes |
| D | prepared | seconds to first serving | 5.15 | 4.8 | 4.84 | yes |
| D | none | standby node-seconds | 0.0 | 0.0 | 0.0 | yes |
| D | always_on | standby node-seconds | 23.15 | 23.35 | 23.21 | yes |
| D | reactive | standby node-seconds | 0.0 | 0.0 | 0.0 | yes |
| D | prepared | standby node-seconds | 14.31 | 14.55 | 14.24 | yes |

Relation per pair (first against second, repeats 1 to 3):
- C, availability % (tie tolerance 2.0): always_on vs none better/better/better; always_on vs prepared tied/tied/tied; always_on vs reactive better/better/better; none vs prepared worse/worse/worse; none vs reactive worse/worse/worse; prepared vs reactive better/better/better. Reproducible in 3 of 3 repeats.
- C, seconds below four serving (tie tolerance 0.5): always_on vs none better/better/better; always_on vs prepared tied/tied/tied; always_on vs reactive better/better/better; none vs prepared worse/worse/worse; none vs reactive worse/worse/worse; prepared vs reactive better/better/better. Reproducible in 3 of 3 repeats.
- C, seconds to first serving (tie tolerance 0.5): always_on vs none better/better/better; always_on vs prepared better/better/better; always_on vs reactive better/better/better; none vs prepared worse/worse/worse; none vs reactive worse/worse/worse; prepared vs reactive better/better/better. Reproducible in 3 of 3 repeats.
- C, standby node-seconds (tie tolerance 1.0): always_on vs none worse/worse/worse; always_on vs prepared worse/worse/worse; always_on vs reactive worse/worse/worse; none vs prepared better/better/better; none vs reactive better/better/better; prepared vs reactive worse/worse/worse. Reproducible in 3 of 3 repeats.
- D, availability % (tie tolerance 2.0): always_on vs none better/better/better; always_on vs prepared tied/tied/tied; always_on vs reactive better/better/better; none vs prepared worse/worse/tied; none vs reactive tied/tied/tied; prepared vs reactive tied/better/better. Not reproducible: the strategies do not differ reproducibly on this metric.
- D, seconds below four serving (tie tolerance 0.5): always_on vs none tied/tied/tied; always_on vs prepared tied/tied/tied; always_on vs reactive tied/tied/tied; none vs prepared tied/tied/tied; none vs reactive tied/tied/tied; prepared vs reactive tied/tied/tied. Reproducible in 3 of 3 repeats.
- D, seconds to first serving (tie tolerance 0.5): always_on vs none better/better/better; always_on vs prepared better/better/better; always_on vs reactive better/better/better; none vs prepared worse/worse/worse; none vs reactive tied/tied/tied; prepared vs reactive better/better/better. Reproducible in 3 of 3 repeats.
- D, standby node-seconds (tie tolerance 1.0): always_on vs none worse/worse/worse; always_on vs prepared worse/worse/worse; always_on vs reactive worse/worse/worse; none vs prepared better/better/better; none vs reactive tied/tied/tied; prepared vs reactive worse/worse/worse. Reproducible in 3 of 3 repeats.

H5, reactive shortfall versus Warm_Up plus detection delay (scenario C, tolerance 1.0 s):
- repeat 1: shortfall 4.90 s, Warm_Up 3.0 + detection 0.09 = 3.09 s, difference 1.81 s: inconsistent
- repeat 2: shortfall 4.97 s, Warm_Up 3.0 + detection 0.13 = 3.13 s, difference 1.84 s: inconsistent
- repeat 3: shortfall 4.84 s, Warm_Up 3.0 + detection 0.08 = 3.08 s, difference 1.76 s: inconsistent

Diagnostic (not pre-registered, not used for any ordering or check): seconds from the first fault to the standby_join line, beside the frozen metric (first tick with the standby serving).
- C always_on r1: first serving 0.0, join -3.00
- C always_on r2: first serving 0.0, join -2.99
- C always_on r3: first serving 0.0, join -3.00
- C none r1: first serving never, join never
- C none r2: first serving never, join never
- C none r3: first serving never, join never
- C prepared r1: first serving 4.2, join 4.33
- C prepared r2: first serving 4.82, join 4.95
- C prepared r3: first serving 4.83, join 4.96
- C reactive r1: first serving 12.9, join 14.22
- C reactive r2: first serving 12.97, join 14.30
- C reactive r3: first serving 12.84, join 13.76
- D always_on r1: first serving 0.0, join -3.00
- D always_on r2: first serving 0.0, join -3.00
- D always_on r3: first serving 0.0, join -3.00
- D none r1: first serving never, join never
- D none r2: first serving never, join never
- D none r3: first serving never, join never
- D prepared r1: first serving 5.15, join 5.28
- D prepared r2: first serving 4.8, join 4.93
- D prepared r3: first serving 4.84, join 4.97
- D reactive r1: first serving never, join never
- D reactive r2: first serving never, join never
- D reactive r3: first serving never, join never

### Mechanisms (one sentence per measured difference)

Times are seconds after the first fault (the `slow` fault, injected 3.0 s after traffic starts). In C, n1 dies at 8.0 s. "Failed after the death" counts fault-window requests that did not answer correctly in ticks from 8.0 s on (`done_f - ok_f`).

Scenario C, availability:
- `always_on` (90.6 to 90.7%) beats `none` (64.7 to 65.6%). Without a fifth node, n1's removal at 7.78 to 8.10 s left three survivors whose waiting lines were all at 36 or more by 12.76 to 12.77 s, so 494 to 532 requests failed after the death, against 8 to 9 with the always-on node serving.
- `always_on` beats `reactive` (67.5 to 72.2%). The reactive standby first served only at 12.84 to 12.97 s, when the survivors' lines had already reached 36 waiting (12.84 to 12.97 s), so 371 to 468 requests failed after the death, against 8 to 9.
- `prepared` (88.8 to 89.0%) beats `none`. The prepared standby was serving from 4.20 to 4.83 s, before n1 died, so only 16 to 19 requests failed after the death, against 494 to 532.
- `prepared` beats `reactive`. Its standby served about 8 s earlier (4.20 to 4.83 s against 12.84 to 12.97 s), so 16 to 19 requests failed after the death instead of 371 to 468.
- `reactive` beats `none`. Its standby took a share of the traffic for the last 3.5 s of the window, so 371 to 468 requests failed after the death instead of 494 to 532.

Scenario C, seconds below four serving:
- `none` (9.33 to 9.42 s) is worse than `always_on` and `prepared` (0.0 s). From n1's removal at 7.78 to 8.10 s to the last tick only three nodes served, while the other two already had a fifth node serving before the removal.
- `reactive` (4.76 to 4.84 s) is worse than `always_on` and `prepared` (0.0 s). It is the time from the removal (8.08 to 8.13 s) to the standby first serving (12.84 to 12.97 s).
- `reactive` is better than `none` by 4.5 to 4.6 s, because its standby served from 12.84 to 12.97 s until the end, while `none` never had a fourth node again.

Scenario C, seconds to first serving:
- `always_on` (0.0 s) is better than all others: its standby joined 2.99 to 3.00 s before the fault (diagnostic join time), so it was already serving.
- `prepared` (4.20 to 4.83 s) is better than `reactive` and `none`. The leading signal started its standby 0.71 to 1.35 s after the fault, and it served after the 3.0 s Warm_Up and the join.
- `reactive` (12.84 to 12.97 s) is better than `none` (never) and worse than `prepared`. Its standby started only at the removal, 8.10 to 8.15 s, and ticks between 8 and 13.5 s took 0.74 to 0.82 s on average (longest 1.98 s), against the nominal 0.25 s, while it warmed up and joined.

Scenario C, standby node-seconds:
- `always_on` (23.26 to 23.30) costs the most. Its standby ran from setup, 6.67 to 6.70 s before the fault, to the run end at 16.56 to 16.63 s.
- `prepared` (15.18 to 15.88) costs less than `always_on` and more than `reactive`. It ran from the signal start (0.71 to 1.35 s) to the run end (16.53 to 16.59 s), because n1 was lost for good and the Calm_Period never completed.
- `reactive` (9.56 to 9.74) costs less than `prepared` and more than `none`. It ran from the removal (8.10 to 8.15 s) to the run end (17.66 to 17.86 s).
- `none` (0.0) costs nothing, because it starts no standby.

Scenario D, availability (not reproducible; only the differences that held in all three repeats get a sentence):
- `always_on` (91.7 to 91.8%) beats `none` (87.2 to 88.5%) and `reactive` (87.2 to 88.1%). With a fifth node in rotation from the start, 171 to 179 requests failed in the first 8 s, against 222 to 246, and in repeat 1 n1's line was empty by 11.1 s while under `none` it still held 29 at 10.3 s.
- The other pairs did not hold. `none` against `prepared` (89.9%) was worse, worse, then tied (gaps 2.7, 2.1, 1.4 points), and `prepared` against `reactive` was tied, better, better (gaps 1.8, 2.7, 2.5 points), against the 2.0-point tolerance.

Scenario D, seconds below four serving: no difference. No core node was removed in any run (`min_nodes_in_service` 4), so all four strategies measured 0.0 s.

Scenario D, seconds to first serving:
- `always_on` (0.0 s) is better than all others, for the same reason as in C (join 3.00 s before the fault).
- `prepared` (4.80 to 5.15 s) is better than `reactive` and `none` (never). The leading signal started its standby 1.32 to 1.38 s after the fault. `reactive` never started one, because no core node was removed.

Scenario D, standby node-seconds:
- `always_on` (23.15 to 23.35) costs the most. Its standby ran from setup, 6.68 s before the fault, to the run end at 16.47 to 16.67 s.
- `prepared` (14.24 to 14.55) costs less than `always_on` and more than `none` and `reactive` (0.0). It ran from the signal start (1.32 to 1.38 s) to the calm stop (15.61 to 15.87 s). That stop came 20 ticks after the last signal tick (8.70 to 9.72 s), which took 6.15 to 6.91 s rather than 5.0 s. This is the cost of the false alarm.

### Predictions as they fell

| Hypothesis | Predicted (range) | Measured, repeats 1 to 3 | Held? |
|---|---|---|---|
| H1 cost C, order `none` < `reactive` < `prepared` < `always_on` | 0.0; 7.5 (6.7 to 8.4); 15.7 (15.0 to 16.5); 22.9 (22.2 to 23.8) | 0.0; 9.74, 9.69, 9.56; 15.88, 15.2, 15.18; 23.26, 23.27, 23.3 | Order held. `reactive` is outside its range in all three repeats. The other values are inside. |
| H2 cost D: `none`, `reactive` 0.0; `prepared` between 0 and `always_on` | `prepared` 11.8 (10.5 to 13.5); `always_on` 22.9 (22.2 to 23.8) | `none`, `reactive` 0.0; `prepared` 14.31, 14.55, 14.24; `always_on` 23.15, 23.35, 23.21 | Order held. `prepared` is outside its range in all three repeats. `always_on` is inside. |
| H3 availability C: direction `always_on` highest, `none` lowest | none 86.5 (84.5 to 88.5); reactive 87.2 (85.5 to 89.0); prepared 88.3 (86.5 to 90.0); always_on 89.8 (88.0 to 91.5); spread about 3.3 (2.0 to 4.5) points, expected to tie or flip | none 65.1, 64.7, 65.6; reactive 68.1, 67.5, 72.2; prepared 88.8, 89.0, 89.0; always_on 90.7, 90.7, 90.6; spread 25.0 to 26.0 points, reproducible | Direction held. Size did not: `none` and `reactive` are about 20 points below their ranges, the spread is about eight times the prediction, and the ordering is reproducible rather than tied or flipping. |
| H4 seconds below four serving C | always_on 0.0 (0.0 to 0.3); prepared 0.0 (0.0 to 0.5); reactive 3.5 (3.3 to 4.8); none 7.5 (6.8 to 8.3) | always_on 0.0 ×3; prepared 0.0 ×3; reactive 4.81, 4.84, 4.76; none 9.33, 9.42, 9.4 | Partly. `always_on` and `prepared` held and tied as predicted. `reactive` is above its range in repeats 1 and 2. `none` is above its range in all three repeats. |
| H5 reactive shortfall versus Warm_Up plus detection | shortfall 4.2 (3.7 to 5.5); detection 0.7 (0.25 to 1.3); difference 0.5 (0.4 to 1.2), "consistent" | shortfall 4.90, 4.97, 4.84; detection 0.09, 0.13, 0.08; difference 1.81, 1.84, 1.76 | Did not hold. The shortfall is inside its range, but detection is below its range and the difference is above 1.0 s in all three repeats: **inconsistent**. |
| H6 seconds to first serving | always_on 0.0; prepared 5.0 (4.3 to 6.8); reactive C 12.2 (11.7 to 13.5), never in D; none never; orderings reproducible | always_on 0.0 ×6; prepared C 4.2, 4.82, 4.83 and D 5.15, 4.8, 4.84; reactive C 12.9, 12.97, 12.84, D never; none never; reproducible | Held, except `prepared` in C repeat 1 (4.2 s, 0.1 s below its range). |
| H7 scenario D | below four serving 0.0 for all (four-way tie); availability none, reactive, prepared 93.4 (92.0 to 95.0), always_on 95.1 (93.5 to 96.5), largest gap 1.7, expected to tie | below four 0.0 for all; availability none 87.2, 87.8, 88.5; reactive 88.1, 87.2, 87.4; prepared 89.9 ×3; always_on 91.7, 91.8, 91.8; largest gap 4.6; not reproducible | Partly. The four-way tie on seconds below four serving held. Availability did not: every value is below its range, and the gaps exceed the tolerance in some repeats. |

The prediction of which metrics would carry the result held for standby node-seconds, seconds below four serving in C and seconds to first serving, all reproducible in 3 of 3 repeats. It did not hold for availability. In C, availability separated strongly and reproducibly. In D it was not reproducible.

### Reproducibility per metric (criterion 3.8)

| Scenario | Metric | Same ordering in 3 of 3 repeats |
|---|---|---|
| C | availability % | yes |
| C | seconds below four serving | yes |
| C | seconds to first serving | yes |
| C | standby node-seconds | yes |
| D | availability % | **no**: the strategies do not differ reproducibly on this metric |
| D | seconds below four serving | yes (all tied) |
| D | seconds to first serving | yes |
| D | standby node-seconds | yes |

D availability is not reproducible. Nothing was tuned or changed. Criterion 3.8 applies, and the owner decides at task 10.

### Reactive shortfall versus Warm_Up

The shortfall runs from n1's death (the second `fault` line) to the reactive standby first serving (the frozen metric). Detection runs from the death to the first `remove` line after it.

| Repeat | Measured shortfall | Warm_Up + measured detection | Absolute difference | Result at 1.0 s |
|---|---|---|---|---|
| 1 | 4.90 s | 3.0 + 0.09 = 3.09 s | 1.81 s | inconsistent |
| 2 | 4.97 s | 3.0 + 0.13 = 3.13 s | 1.84 s | inconsistent |
| 3 | 4.84 s | 3.0 + 0.08 = 3.08 s | 1.76 s | inconsistent |

The measured reactive shortfall is **inconsistent** with Warm_Up plus detection delay in all three repeats. H5 predicted a difference of 0.5 s (0.4 to 1.2) and "consistent".

### Change log for parameters changed after seeing results
| Date | Parameter | Old value | New value | Reason |
|---|---|---|---|---|
| none yet | | | | |
Raw files written before a change stay on disk. Reruns use `--version N` and new file names.

## Locked criteria for the standby scenarios (decided: Option 2)

Decision 4 is resolved: scenarios C and D and their thresholds go in a new locked file, `apps/pool/standby_requirements.json`. `check()` loads it only for a policy that has a `standby` key. `apps/pool/requirements.json` is not edited. No locked file is created or edited by this design. Kiro may propose policy settings. Kiro never proposes thresholds and never edits a locked criteria file (the gate allows only `policy.json`).

| | Behaviour under Option 2 |
|---|---|
| Edits an existing locked file | no, new file |
| Extra time per verdict | about 40 s, only for policies with `standby` |
| naive (`max_out` 4, no `standby`) | unchanged FAIL, same check lines |
| cap | unchanged FAIL |
| never-remove | unchanged FAIL |
| Kiro-proposed policy (no `standby`) | unchanged PASS |
| `demo.sh` and A3, A4, A7 | no change at all |

### Threshold rules

1. **Set by the owner, from measurements.** `min_ok_pct` (0.00 to 100.00), `max_standby_node_seconds` (integer) and `min_nodes_in_service` are chosen by the owner after the exploratory sweep, from its measured values. There is no default and no 95% availability floor for C or D (the 95% for scenarios A and B stays as it is).
2. **Frozen before any standby verdict run.** The file is committed with its thresholds before the first standby verdict run. The git comparison in "Integrity design" then locks it.
3. **Changes after freezing.** A threshold changes only through an entry in the change log (see "Sweep results") that the owner approves, followed by a commit before the next verdict.
4. **No reproducible ordering.** If the sweep shows no reproducible ordering, the file is not created (4.11).

## Integrity design

### Git comparison of locked criteria files

`core.criteria_checks(root, rels, stored)` returns one check per criteria file, appended to the checks in `verify()` beside "locked files untouched". The app's `mod.check()` runs only if all of them pass, as today.

1. **List.** `criteria` from the working `app.json`, united with the list in `HEAD:apps/<app>/app.json`. Deleting the key from the working file does not drop a file.
2. **Compare.** `git -C ROOT show HEAD:<rel>` bytes against the working file bytes. Check name: `criteria file matches last commit: <rel>`. Only these files are compared, so uncommitted edits elsewhere never fail a verdict.
3. **Stored hash.** If `incident["locked"]` has no hash for the file, the check fails.
4. **Fail closed.** Each of these returns `ok: false` with the reason in `detail`: git not installed (`FileNotFoundError`), not a git repository, no commits, file not in `HEAD`, working file missing, `git` timeout (10 s), stored hash missing, `criteria` missing from both lists.
5. **Result.** Any failed check gives verdict FAIL, restores writable files, and records the failure. The check that differs names the file and does not depend on the stored hash.

The pure core is `compare(working_bytes, head_bytes_or_error)`, so it is tested as a property. The git call is tested against a temporary repository. This stops an actor who edits `requirements.json` and rewrites `state/`. It does not stop one who can also commit the change or rewrite history (README limit).

### Forgery test (`tests/test_integrity.py`)

The test never edits the real `apps/pool/requirements.json` or any real file in `state/` or `evidence/`. It works on a copy inside a temporary directory.

1. **Temporary repository.** `setUp` creates a directory with `tempfile.mkdtemp()` and runs `git init` in it, with `-c user.name=t -c user.email=t@t` on each command (no git config is changed). It copies in the real `apps/pool/app.json` (so the `criteria` list is the real one) and the real `apps/pool/requirements.json`, and writes a minimal stub `apps/pool/app.py` with `inject`, `check` and `after_restore` that start no process and return fixed values. It also creates every other file that `app.json` lists as writable (for example `apps/pool/policy.json`). It then commits all of these. The stub is why no scenario can run.
2. **Pointing `core` at it.** `core.py` derives its paths once, at import: `ROOT` from the file location, then `STATE`, `EVIDENCE`, `INCIDENT`, `SNAPSHOT` (all under `ROOT/state`) and `ARCHIVE` (`ROOT/evidence`) from `ROOT`. Patching `ROOT` alone would leave the other five on the real directories. `setUp` therefore saves the six module attributes, sets all six on the `core` module (`ROOT` to the temporary directory, the others to the same relative paths under it), and registers `self.addCleanup` to put each saved value back. Every function in `core` reads these as module globals at call time, so the patch takes effect. The cleanup also removes the temporary directory (`shutil.rmtree`), and runs on pass, failure and error.
3. **Forgery.** `core.open_incident("pool", None, "test-forgery")`, then edit the copy's `apps/pool/requirements.json` (uncommitted), rewrite that file's hash in the copy's `incident.json`, and call `core.verify()`.
4. **Assert.** Verdict FAIL, a failed check naming `apps/pool/requirements.json`, and that no scenario ran (the stub's `check` was not called; the test takes about a second).
5. **Real file untouched.** `setUp` reads the bytes of the real `apps/pool/requirements.json` (and its sha256) before anything else. A final assertion, and a separate `addCleanup` check, compare the bytes again and fail if they differ. Nothing in the test writes to that path, so the check only confirms it.
6. **Other cases** use the same temporary repository: file untracked, no commit, edited file, git missing (patched `PATH`).
7. **Open real incident.** Because all six paths are patched, the real `state/` is not read or written, so the test needs no skip when a real incident is OPEN.

Item 5.5 (restoring edited files) is met by never touching the real files: the only files the test edits are copies inside the temporary directory, which is deleted afterwards.

### Approved criteria change

When the owner approves a change to a locked criteria file (including the first commit of `standby_requirements.json` with its thresholds), that change is committed (`kiro: <task id>`) before any verdict command. `tasks.md` will put the commit as its own step before the verdict task. The git check then sees equal bytes.

### Restore record

`core.verify()` builds `rechecked` from generic items: each writable file against its snapshot hash and the locked fingerprints (informational). The app adds its items by returning a dict from `after_restore` (orders still returns a bool). `core` accepts both. Generic `not_rechecked`: files outside the writable and locked sets. Pool adds `rechecked`: no listener on ports 8811 to 8815; and `not_rechecked`: request behaviour of the restored policy, since no scenario is re-run after restore.

## Pool-side check and publishing

`pool_log_check.py` recomputes, for each published pool log (the runs in `docs/data/runs.json` that contain `scenario_start`, and `docs/data/sweep.json`):

- Standby_Node_Seconds from `standby_start` and `standby_stop` lines against `scenario_end.standby_node_seconds`, tolerance 0.1 s (6.8).
- Availability from `done_f` and `ok_f` against `ok_pct_during_fault`, tolerance 0.1 points (6.9).
- Missing structure (6.12): a standby run with no `standby_start`, a start without a stop, or no tick lines at or after the fault. The line names the run and the missing type.

**Legacy logs.** The three published pool logs from before this feature (and the Kiro proposal) have no `done_f` and `ok_f`. Counting by completion tick differs from the recorded value by up to 1.9 points (table in Overview), so a 0.1 point check cannot hold. The checker prints `legacy: tick lines count by completion, not send time; not rechecked (gap 1.9 points)` for them and does not fail. Requirement 6.9 now says this (resolved Decision 1): logs with `done_f` and `ok_f` get the 0.1 point check, and old logs are reported "legacy, not rechecked" and are not re-recorded.

**Publishing.** Sweep logs go to `docs/data/sweep/` through `sweep.py publish`, byte for byte, with `sweep.json` (resolved Decision 2). `pool_log_check.py` also checks that each published copy matches its `evidence/` file. Costs appear only as node-seconds. A test scans README, docs, evidence and the design for currency signs and the words price, rate and saving.

## Viewer design

Plain HTML, CSS and JavaScript. No library. Requests only to files under `docs/data/`.

| Item | Design |
|---|---|
| Fifth node | When `scenario_start.policy.standby` exists, the map's `viewBox` widens from 640 to 800 and a fifth box `n5` is drawn at x 640. The SVG already scales with `width: 100%`. |
| Warm-up state | One label from `not started`, `warming`, `serving`, `stopped`. Taken from the `standby` field of the current tick and the latest standby line at or before it. `stopped` once a `standby_stop` has passed. |
| Counter | "standby node-seconds so far: 12.4 s". Sum of closed intervals from `standby_start` and `standby_stop` lines up to the current tick `t`, plus the open interval. Cannot decrease. |
| Stand-in label | The box carries "warm-up 3.0 s is a stand-in for real start-up cost" on the same screen. |
| Strategy comparison | A card "Standby strategies compared (exploratory sweep, no verdict)" reads `data/sweep.json`. For the chosen scenario it shows four rows by the four metrics, with all three repeats per cell, computed in the page from the log lines with the same formulas as `standby.py`. Hidden with the text "Not run yet" if `sweep.json` is absent. |
| Timeline | New cases in `describe()` for `standby_signal`, `standby_start`, `standby_join`, `standby_stop`. Unknown kinds already fall through to a default. |
| Label | The existing header text "Replay of real recorded runs" stays. |
| 375 px | Tables get `overflow-wrap: anywhere`, the comparison table collapses to one metric per block under 600 px. The user's reviewer checks `document.documentElement.scrollWidth <= 375` in a browser and reports it. No browser automation is added. |
| Server | The user runs `/usr/bin/python3 -m http.server 8790 --directory docs`. This design does not start a server. |

`viewer.js` grows from 220 to about 360 lines.

## Kiro development evidence design

| Item | Design |
|---|---|
| Steering | `.kiro/steering/product.md`, `tech.md`, `structure.md`. Front matter `inclusion: manual`, so the incident agent does not load development instructions (resolved Decision 6). Each opens with: "applies to developing this product; `rules-of-engagement.md` applies only while an incident is OPEN and wins there". |
| Hook | Created through Kiro's own hook feature, in the format the IDE uses, not written by hand from an assumed file name or trigger name. The steering files and the hook are created in the task right after the A7 baseline is recorded and before any code change, so the hook runs while the code is written. The task creates the hook with the `createHook` tool or the IDE Hook UI and records the resulting file name and trigger in the task log. Matcher: Python files (`*.py`). Command: `/usr/bin/python3 -m unittest discover tests` from the repository root. The task evidence must show the hook fired once, for example the unit-test output it produced. The suite starts no pool process and opens no real incident (the forgery test runs entirely in a temporary repository, see "Forgery test"). `proving-ground.json` is not touched (`git diff` empty). |
| Task log | After each task, one entry appended to `KIRO.md`: date `YYYY-MM-DD`, task id, what was done, unittest output, problems or "none". The "Kiro in development" section is rewritten to say the first version came from a different assistant (Claude Code) and this feature was built through Kiro, and claims only work that has a commit, a spec task or an evidence file. |
| Commits | One local commit per task, message `kiro: <task id>`, no push. If the commit fails the task stays unmarked and the changes stay in the tree. |
| Spec files | `.config.kiro`, `requirements.md`, `design.md`, `tasks.md` are committed first, in task 1, as `kiro: 1`, before any code exists. The Pre-registration section is therefore frozen in git by that commit. |
| B9 flow | The user runs `KIRO_CLI=/Users/christopher/dev/labs/hackathon-spikes/proving-ground-spike/tools/kiro-cli-3.2.1/kiro-cli skeleton/kiro_run.sh pool` and signs in when asked. Kiro writes a policy with a `standby` setting to `apps/pool/policy.json`. Exactly one verdict is recorded. The prompt gains the one `standby` sentence. |

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

Redundancy was removed as follows. Criteria 1.6, 7.16 and 7.17 fold into the per-strategy start tests. Criteria 1.9, 1.10, 1.15 and 7.15 fold into one join test. Criteria 1.11 and 1.16 fold into one calm test. Criteria 1.12, 2.15 and 2.16 fold into one event-order test. Criteria 2.12, 2.14 and 6.8 fold into one cost test. Criteria 2.9 and 6.9 fold into one availability test. The first ten tests run the decider inside a small model manager defined in the test file (it applies decisions to a model of the process and rotation, with no real process).

### Property 1: Leading signal is a deterministic function of recent history

*For any* observation history, `leading_signal(history)` returns the same value on repeated calls, and prepending any older observations does not change the value as long as the last `LINE_TICKS` observations are unchanged.

**Validates: Requirements 1.1**

### Property 2: The decider returns exactly one decision and is pure

*For any* settings, history and state, `standby_decide` returns one decision from `{no_action, raise_signal, start, join, stop}`, a non-empty reason for every decision except `no_action`, an equal result on a repeated call, and leaves its inputs unmodified.

**Validates: Requirements 1.2, 1.13**

### Property 3: `none` never starts a standby

*For any* observation stream of any length, the `none` strategy returns no `start` decision.

**Validates: Requirements 1.7, 7.16**

### Property 4: `always_on` starts first and never stops

*For any* observation stream, the `always_on` strategy returns `start` at the first tick, and never returns `stop`.

**Validates: Requirements 1.6**

### Property 5: `reactive` starts only in a tick with a removal

*For any* observation stream, every `start` from the `reactive` strategy happens in a tick whose `removed` list is non-empty with no standby existing, and a stream with no removal produces no `start`.

**Validates: Requirements 1.5**

### Property 6: `prepared` starts only on a raised signal

*For any* observation stream, the first `start` from `prepared` is in the first tick where the signal is true, no `start` precedes it, and every later `start` is in a tick where the signal is true.

**Validates: Requirements 1.4, 7.17**

### Property 7: At most one standby process

*For any* strategy and observation stream (including process exits and failed starts), the model manager never holds more than one standby process at any tick.

**Validates: Requirements 1.8, 7.14**

### Property 8: A standby joins only when it is ready, and receives no traffic before

*For any* strategy and stream, a `join` decision occurs only at a tick where the standby's consecutive passing health checks since the last failure are at least `readmit_passes` and that tick's work request succeeded. A failed health check or work request resets the count. The standby is in the model rotation only between a `join` and the following stop.

**Validates: Requirements 1.9, 1.10, 1.15, 7.15**

### Property 9: Calm stop is the same for `reactive` and `prepared`

*For any* stream, when the `reactive` and `prepared` deciders are in the same phase and have the same `calm` count, they produce the same stop decision. A `stop` for calm occurs exactly when `calm` reaches 20 while a standby exists, and never before.

**Validates: Requirements 1.11, 1.16**

### Property 10: Rotation leaves before the process stops, and every start is closed

*For any* strategy and stream with injected process exits and failed starts, `left_rotation_t <= t` on every stop, the standby gets no traffic after leaving rotation, every start has exactly one later stop, and the last stop precedes `scenario_end`.

**Validates: Requirements 1.12, 2.15, 2.16**

### Property 11: Cost is recomputable from the start and stop lines

*For any* generated list of cost intervals written as `standby_start` and `standby_stop` lines with times rounded to 0.01 s, `node_seconds(lines)` equals the sum of the interval lengths within 0.1 s, equals 0.0 for a list with no start, and a recorded total off by more than 0.1 s is reported as a mismatch.

**Validates: Requirements 2.12, 2.14, 6.8**

### Property 12: Availability is recomputable from tick fields

*For any* generated sequence of request outcomes bucketed into ticks, the percentage computed from `done_f` and `ok_f` lies in 0.0 to 100.0 and equals the percentage computed directly from the outcomes sent at or after `baseline_s`, and a recorded value off by more than 0.1 points is reported.

**Validates: Requirements 2.9, 6.9**

### Property 13: Capacity-gap and first-serving metrics follow the tick lines

*For any* generated tick sequence, `serving_below_four_s` is at least 0.0 and equals the sum of tick gaps for ticks at or after the fault with fewer than four serving, and `first_serving_after_fault_s` is `None` exactly when no tick at or after the fault has the standby serving, and 0.0 when it already served at the fault.

**Validates: Requirements 2.10, 2.11**

### Property 14: Policy validation accepts the four names and only those

*For any* valid four-setting policy, adding `standby` set to one of the four exact names returns no problem, any other string (including case variants and the empty string) or non-string returns a problem that names `standby`, and omitting the key returns the same result as before this feature.

**Validates: Requirements 4.8, 4.10**

### Property 15: Without `standby` nothing new is written

*For any* policy without a `standby` key and any tick data, `tick_extras` returns `{}`, so the tick and `scenario_end` field sets equal today's, and `decide()` returns the same result as for the same policy with `standby` added.

**Validates: Requirements 4.8, 9.10**

### Property 16: Criteria comparison is exact and fails closed

*For any* pair of working bytes and committed bytes, `compare` is ok exactly when they are equal, whatever the stored hash is, and for any error value (git missing, no commit, untracked, unreadable) it returns not ok with a reason.

**Validates: Requirements 5.1, 5.2, 5.3**

### Property 17: The budget check is a strict comparison

*For any* measured Standby_Node_Seconds and integer budget, the check is ok exactly when measured is at most the budget, and its detail shows both values in seconds.

**Validates: Requirements 5.8, 5.9**

### Property 18: Ordering is reproducible only when every pair agrees in every repeat

*For any* table of metric values (4 strategies, 3 repeats) and tolerance, the relation per pair is better, worse or tied, the result does not depend on the order in which strategies are listed, and the metric is reproducible exactly when every pair has the same relation in all 3 repeats.

**Validates: Requirements 3.8**

### Property 19: The reactive consistency check is symmetric and tolerance-bound

*For any* shortfall, Warm_Up and detection delay, the check reports consistent exactly when the absolute difference between the shortfall and their sum is at most 1.0 s.

**Validates: Requirements 3.11**

### Property 20: Raw sweep file names are unique and unignored

*For any* two different (version, strategy, scenario, repeat) tuples, the file names differ, and no name starts with `selftest-` or `demo-`.

**Validates: Requirements 3.4**

### Property 21: The checker names what is missing

*For any* generated standby log with one `standby_start`, `standby_stop` or tick line removed, `pool_log_check` fails and names the run and the missing line type, and it passes the unmodified log.

**Validates: Requirements 6.12**

## Error Handling

| Situation | Behaviour |
|---|---|
| Port 8815 busy (standby strategy other than `none`) | `StandbyPortBusy` before any process starts. CLI: non-zero exit, message names 8815. Harness: one failed check "standby port 8815 free", then restore. Sweep: stops and writes no file for that run. |
| `Popen` of `n5` fails | `standby_start` with `ok: false` and the reason, then a zero-length `standby_stop`. Core nodes stay as they are. The run continues. |
| `n5` exits during the run | The manager sees `poll()` not `None`, writes `standby_stop` (reason: exited with code), takes it out of rotation, phase `off`. |
| `n5` never becomes ready | `reactive` and `prepared`: stop after 40 ticks (reason: not ready). `always_on`: setup waits 10 s, writes a `standby_signal`-style note in the start line reason, continues with the standby out of rotation. |
| Run ends or raises | `finally` kills all five possible processes. If a standby interval is open, `standby_stop` (reason: run ended or run aborted) is written, evidence so far is kept. The after-restore check confirms no listener on 8811 to 8815. |
| A serving standby fails its health check | Not managed: `decide()` covers the four core nodes only. Process exit is handled. Listed as a limit. |
| Criteria file differs from `HEAD`, git missing, no commit, untracked file, stored hash missing | Failed check with the reason, verdict FAIL, writable files restored. |
| `standby_requirements.json` missing for a policy with `standby` | One failed check naming the file. No scenario runs. |
| Policy with an invalid `standby` | `policy_problem()` message names `standby`, as today's malformed-policy path. |
| `KIRO_CLI` invalid | The guard at the top of `kiro_run.sh` (resolved Decision 3) exits non-zero before anything is copied, names the path, and leaves `policy.json` unchanged. |
| Sweep target file exists | Refuse to overwrite, name the file, exit non-zero. |
| Any integrity step cannot run | Fail closed. Never treated as a pass. |

## Testing Strategy

Property-based testing applies to the decider, the log metrics, the policy validator and the comparers, which are pure functions of generated inputs. It does not apply to real processes, the viewer, git calls, the Kiro run or document text. Those use example tests, integration runs and smoke checks.

### Property tests (`tests/test_standby.py`, `tests/test_integrity.py`)

- Standard library only. Generators use `random.Random(20261116)`, a fixed integer. No property library is installed or imported (R8.2).
- Properties 1 to 21 each get a single test method that runs at least 1,000 generated cases and asserts the case count.
- Each test carries the comment `# Feature: verified-adaptive-resilience, Property N: <text>`.
- Generators cover: random settings and `readmit_passes` 1 to 10, histories of 0 to 120 ticks with random waiting values (including `None` and 0 to 40), random health, removals, process exits and failed starts, random interval lists, random bytes for the comparer, random strings for `standby` values.

### Example and integration tests

| Test | What it checks |
|---|---|
| Policy files | Every file in `policies/` and `examples/` passes `policy_problem` (A5). The four `sweep-*.json` are included. |
| Forgery and git failure modes | `tests/test_integrity.py` as above. |
| Port busy | A test listener on 8815, `run_scenario` raises `StandbyPortBusy`, zero node processes. |
| Node warm-up | Start `node.py` with warm-up 1.0 s, both endpoints answer 503, then 200. Takes about 2 s, uses a port outside 8811 to 8815. |
| Fake `Popen` failure | `standby_start ok:false` then a zero-length `standby_stop`. |
| Hygiene | Every `.py`, `.js`, `.sh`, `.css`, `.html` file is at most 649 lines and has a comment in its first 5 lines. JSON policy files are exempt because their keys are fixed (resolved Decision 7). |
| Sweep | Refuses to overwrite, first line is exploratory with null verdict and null incident. |
| Money scan | No currency sign, and no price, rate or saving wording, in README, docs, design and evidence. |

### Verification commands

| Check | Command | Passes when |
|---|---|---|
| A1 | `/usr/bin/python3 -m unittest discover tests` | exit 0, `OK`, at least 11 tests |
| A2 | `/usr/bin/python3 skeleton/selftest.py` | exit 0, every line PASS |
| A3 | `/usr/bin/python3 skeleton/run.py pool propose apps/pool/policies/naive.json --label check-naive` | Verdict FAIL with scenario A below 95% and scenario B passing; `git diff --exit-code apps/pool/policy.json` is clean. The measured A percentage is printed for information. Optional sanity band, observed range plus margin: A between 20 and 28 (recorded naive A results so far: 24.1, 23.3, 23.6, 23.6). A value outside the band does not change the verdict. |
| A4 | `/usr/bin/python3 skeleton/run.py pool propose apps/pool/policies/cap.json --label check-cap` | Verdict FAIL with scenario A passing and scenario B below 95%; policy restored (`git diff --exit-code apps/pool/policy.json` is clean). The measured B percentage is printed for information. Optional sanity band, the recorded cap B result of 65.8 plus margin: B between 62 and 70. A value outside the band does not change the verdict. |
| A5 | `/usr/bin/python3 -m unittest tests.test_standby.PolicyFiles` | OK |
| A6 | `/usr/bin/python3 skeleton/build_site.py --check` | exit 0, prints `viewer data matches evidence` |
| A7 | Before any code change: `./demo.sh > state/baseline-demo.txt`. After each task: `./demo.sh > state/after-demo.txt`, then `diff <(grep VERDICT state/baseline-demo.txt) <(grep VERDICT state/after-demo.txt)`, then `/usr/bin/python3 apps/pool/pool_log_check.py --fields evidence/pool-naive.jsonl evidence/demo-naive.jsonl` (also cap, never-remove) | no diff, field sets equal. `state/` is git-ignored. |
| A8 | `cd apps/pool && /usr/bin/python3 pool_log_check.py` | exit 0, one line per run; also listed in `demo.sh` as step 5 |
| B1 | `/usr/bin/python3 apps/pool/sweep.py run` (first checks that the Pre-registration hash equals the one in the `kiro: 1` commit), then `ls evidence/standby-sweep-v1-*.jsonl | wc -l` | 24 files, every `sweep_run` line has the same `prereg_sha256`; `sweep.py table` fills the summary |
| B2 | `/usr/bin/python3 apps/pool/sweep.py table` | each metric prints reproducible or not; if not, stop and ask the user |
| B3 | `pool_log_check.py`, and `grep -rniE '[$£€]|\bprice\b|\bsaving' docs README.md .kiro/specs evidence/standby-sweep-*` | checker exit 0, grep finds nothing |
| B4 | `sweep.py table` prints the H5 line; mechanism sentences reviewed in `design.md` | difference at most 1.0 s reported consistent, otherwise inconsistent |
| B5 | After the owner-set thresholds are committed: `/usr/bin/python3 skeleton/run.py pool propose apps/pool/examples/standby-prepared.json --label check-standby` | one verdict, restore line on FAIL, node-seconds in the check detail |
| B6 | `/usr/bin/python3 -m unittest tests.test_integrity -v`, then `git status --short apps/pool/requirements.json` | OK, file unchanged |
| B7 | `/usr/bin/python3 -m unittest tests.test_standby -v` | Properties 1 to 10 pass with at least 1,000 cases each |
| B8 | User runs `/usr/bin/python3 -m http.server 8790 --directory docs`, opens a standby run, then the 375 px check | fifth node, counter, four-strategy card; reviewer reports scrollWidth at most 375 |
| B9 | `KIRO_CLI=<vetted path> skeleton/kiro_run.sh pool` (user signs in); bad path: `KIRO_CLI=/nope skeleton/kiro_run.sh pool` | one verdict; bad path exits non-zero naming the path and `git diff apps/pool/policy.json` is empty |
| B10 | `git log --oneline \| grep '^[0-9a-f]* kiro: '`, `ls .kiro/steering .kiro/hooks`, `git diff --exit-code .kiro/hooks/proving-ground.json`, `git status --short .kiro/specs KIRO.md` | commits, files present, clean |

## Honest limits (to add to README)

- The warm-up is a stand-in: `node.py` refuses requests for 3.0 s. It is not real start-up cost.
- Four or five local processes on one laptop are not a fleet.
- The git comparison does not stop an actor who can also rewrite git history or commit a changed criteria file.
- Cost is measured process time on this machine in node-seconds, nothing else.
- A serving standby is not health-managed.
- The sweep has one load level per scenario and three repeats. It shows an ordering under these conditions only.

## Files created or changed

| File | Change | Rough size (lines) | Near 650? |
|---|---|---|---|
| `apps/pool/standby.py` | new | 220 | no |
| `apps/pool/pool.py` | changed | 214 to 340 | no |
| `apps/pool/node.py` | changed | 85 to 110 | no |
| `apps/pool/app.py` | changed | 47 to 110 | no |
| `apps/pool/sweep.py`, `pool_log_check.py` | new | 230, 150 | no |
| `apps/pool/sweep_scenarios.json`, `policies/sweep-*.json` (4), `examples/standby-prepared.json` | new | 20, 4 x 1, 1 | no |
| `apps/pool/standby_requirements.json` | new, created after the sweep with owner-set thresholds, committed before any standby verdict run | 15 | no |
| `apps/pool/POLICY.md`, `app.json`, `apps/orders/app.json` | changed | +8, +1, +1 | no |
| `skeleton/core.py` | changed | 159 to 225 | no |
| `skeleton/kiro_run.sh` | prompt sentence, plus the `KIRO_CLI` guard (resolved Decision 3) | 31 to 36 | no |
| `tests/test_standby.py`, `tests/test_integrity.py`, `tests/test_hygiene.py` | new | 300, 120, 40 | no |
| `docs/viewer.js`, `viewer.css`, `index.html` | changed | 220 to 360, +30, +5 | no |
| `demo.sh`, `README.md`, `KIRO.md` | changed | +3, +20, +30 | no |
| `.kiro/steering/{product,tech,structure}.md`, one hook file in `.kiro/hooks/` (file name set by Kiro when it creates the hook) | new | 15 each, about 12 | no |
| `evidence/standby-sweep-*.jsonl`, `docs/data/sweep/*`, `docs/data/sweep.json` | generated by commands only | n/a | no |

No existing file is near 650 lines. The largest after the change are `viewer.js` (about 360) and `pool.py` (about 340). `design.md` is a spec document, not code.

## Decisions

### Resolved

1. **Legacy logs (resolved).** Logs with `done_f` and `ok_f` get the 0.1 point availability check. Old logs (the published pool logs from before this feature) are reported "legacy, not rechecked", do not fail the checker, and are not re-recorded. See requirements 6.9 and 9.11.
2. **Publishing (resolved).** Sweep logs are published with `sweep.py publish` in `apps/pool/`. One data-only caption line in `skeleton/build_site.py` is allowed for a standby verdict run. See requirements 6.10 and 8.10.
3. **`KIRO_CLI` guard (resolved).** A small guard at the top of `skeleton/kiro_run.sh`, before anything is copied, fails closed: non-zero exit, a message naming the invalid path, `apps/pool/policy.json` unchanged. See requirements 7.18, 7.20 and 8.10.
5. **Probe request (resolved).** The manager's single probe request is not user traffic. The balancer sends 0 user requests to an unverified standby. See requirements 1.9 and 1.15.
6. **Steering inclusion (resolved).** Development steering uses inclusion mode manual. See requirement 7.22.
7. **JSON files and the header comment (resolved).** JSON policy files are exempt from the first-5-lines comment rule. See requirement 8.13.
9. **Metric 2.10 (resolved, confirmed as in this design).** With two nodes dead four serving is impossible, so C loses one node.
4. **Where scenarios C and D live (resolved: Option 2).** New locked file `apps/pool/standby_requirements.json`, used only by policies that have a `standby` setting. Existing verdict behaviour stays exactly as it is (naive, cap, never-remove and Kiro-proposed verdicts unchanged). Thresholds are set by the owner after the exploratory sweep, from its measurements, and are committed and frozen before any standby verdict run. No 95% floor is used for C or D. A threshold changes only through a logged change the owner approves.
8. **Scenario load (resolved: 85%).** C and D keep the frozen 85% load. Any later change is the owner's decision, recorded in the change log.

### Implementation mode

Implementation runs in Supervised mode.
