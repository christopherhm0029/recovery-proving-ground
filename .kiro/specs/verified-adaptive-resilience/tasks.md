# Implementation Plan: Verified Adaptive Resilience

## Overview

This plan implements the approved design in Python 3.9 (standard library only, run with `/usr/bin/python3`). The design is written in Python, so no language question applies. Implementation runs in **Supervised mode**: the user reviews and approves each task before the next one starts.

The order is fixed by the owner: baseline (which also commits the spec files, freezing the pre-registration and this plan in git), development steering and hook, pure decider with seeded property tests, node changes, pool integration (opt-in), the pool log checker, integrity hardening, pre-registration hash check, the exploratory sweep, two owner checkpoints, verdict runs, viewer, the `kiro_run.sh` guard, the Kiro CLI checkpoint, and the final README and `KIRO.md`.

Nothing in this plan edits `apps/pool/requirements.json` or `apps/orders/expected.json`. Nothing hand-edits `evidence/` or `docs/data/`. No task changes a scenario parameter or a tie tolerance. No task pushes to a remote.

## Conventions (apply to every task)

- **C1 Close-out.** Every task ends with two sub-steps, in this order: (a) append one dated entry to `KIRO.md` (date `YYYY-MM-DD`, task id, what was done, unittest output, problems or "none"); (b) one local commit whose message starts `kiro: <task id>`. No push, no remote. If the commit fails, the task stays unmarked and the changes stay in the tree (7.10).
- **C2 Report.** After the commit, report with exactly these headings, in order: `Task`, `Result`, `Evidence`, `Changed`, `Not done` (9.9).
- **C3 Three passes.** If a check fails, report the command and its full output, make at most 3 fix attempts (re-running the failing check after each), then stop and report anything still failing (9.8).
- **C4 Regression.** Each task states which of A1 to A8 it must keep green. The commands are in the acceptance-check table below. A3 and A4 are verdict-based: they pass on the verdict and on the restored `apps/pool/policy.json`; the printed percentage is information only and the sanity bands are optional.
- **C5 Safety.** Never leave an incident OPEN (`/usr/bin/python3 skeleton/run.py status` shows none OPEN after every task). Use only `assess` or `propose` of `skeleton/run.py`; `break` only from inside `skeleton/kiro_run.sh`. If the Gate refuses an edit, run `skeleton/run.py status`, report its output and do not retry by another route (8.8).
- **C6 Scope.** No new dependency. No unrelated refactoring. Two apps only. No pool logic in `skeleton/`. Each code file at most 649 lines. A purpose comment in the first 5 lines of every created or changed file (JSON policy files exempt). A one-line comment above every created or changed function longer than 3 lines. Never hand-edit `evidence/` or `docs/data/`.
- **C7 Staging.** Commit by naming files explicitly, never `git add -A`. Files produced by project commands (for example `evidence/check-*.jsonl`) are staged only when the task says so.
- **C8 Tests stay fast.** The Development_Hook (created in task 2) runs the whole suite on each `.py` save, so tests start no long-running scenario and open no real incident.
- **C9 Spec files after `kiro: 1`.** Task 1 commits the four spec files as `kiro: 1`. After that commit, tick changes to `tasks.md` are expected and are staged by name in the commit of the task that made them. `design.md` is edited only in its "Sweep results" section (task 9.11). `requirements.md` and `.config.kiro` are not edited.

## Tasks

- [x] 1. Baseline evidence and spec freeze (no code changes)
  - [x] 1.1 Confirm a clean starting state
    - `git status --short` (only the untracked spec files under `.kiro/specs/verified-adaptive-resilience/` may appear), `/usr/bin/python3 skeleton/run.py status` (no incident OPEN), `lsof -nP -iTCP:8811-8815 -sTCP:LISTEN` (no listener)
    - Record the current `git rev-parse HEAD` as the baseline commit
    - _Requirements: 8.7, 9.1_
  - [x] 1.2 Run A1, A2, A5 and A6 as they stand
    - `/usr/bin/python3 -m unittest discover tests`, `/usr/bin/python3 skeleton/selftest.py`, `/usr/bin/python3 -m unittest tests.test_standby.PolicyFiles` (this class does not exist yet; use the one-line stand-in in the A5 row of the table and say so), `/usr/bin/python3 skeleton/build_site.py --check`
    - _Requirements: 9.1, 9.2, 9.5, 9.6_
  - [x] 1.3 Run A3 and A4 (verdict-based)
    - `/usr/bin/python3 skeleton/run.py pool propose apps/pool/policies/naive.json --label check-naive` then `git diff --exit-code apps/pool/policy.json`
    - `/usr/bin/python3 skeleton/run.py pool propose apps/pool/policies/cap.json --label check-cap` then `git diff --exit-code apps/pool/policy.json`
    - Record verdicts and the printed percentages (information only). List any new untracked evidence files; do not stage them
    - _Requirements: 9.3, 9.4_
  - [x] 1.4 Capture the A7 baseline
    - `./demo.sh > state/baseline-demo.txt` (use a timeout of 1800000 ms) and keep the `VERDICT` lines
    - Record the sorted field-name sets of the `tick` and `scenario_end` lines of `evidence/pool-naive.jsonl`, `evidence/pool-cap.jsonl`, `evidence/pool-never-remove.jsonl` in the `KIRO.md` entry
    - _Requirements: 9.7, 9.10_
  - [x] 1.5 Record the pre-registration hash and append the dated `KIRO.md` entry (task 1, baseline results, problems)
    - Run `awk '/^## Pre-registration/{f=1;next} /^## Sweep results/{f=0} f' .kiro/specs/verified-adaptive-resilience/design.md | shasum -a 256` and write the hash in the entry; confirm the section lists the Warm_Up (3.0 s), Leading_Signal, Calm_Period, scenario parameters, hypotheses H1 to H7 and tie tolerances, and that "Sweep results" still reads "Not run yet"
    - Tick the sub-tasks of task 1 in `tasks.md` before the commit
    - _Requirements: 3.1, 3.2, 3.12, 3.13, 7.8_
  - [x] 1.6 Commit locally as `kiro: 1`, freezing the spec before any code exists
    - `git add KIRO.md .kiro/specs/verified-adaptive-resilience/.config.kiro .kiro/specs/verified-adaptive-resilience/requirements.md .kiro/specs/verified-adaptive-resilience/design.md .kiro/specs/verified-adaptive-resilience/tasks.md` then `git commit -m "kiro: 1"`; afterwards `git status --short .kiro/specs` is empty
    - _Requirements: 7.7, 7.9, 7.10_

- [x] 2. Development steering and Development_Hook (no pool processes, no incidents)
  - Keeps green: A1, A2, A5, A6. This task adds only files under `.kiro/steering/` and `.kiro/hooks/` and changes no code, so A3, A4 and A7 are not re-run here (owner decision); A8 does not exist yet. Its own steps start no pool process and open no incident.
  - [x] 2.1 Create `.kiro/steering/product.md`, `tech.md`, `structure.md`
    - Front matter `inclusion: manual`; each opens by saying it applies to developing this product and that `rules-of-engagement.md` applies only while an incident is OPEN and wins there; no conflicting instruction; each non-empty
    - _Requirements: 7.1, 7.2, 7.22_
  - [x] 2.2 Create the Development_Hook with the `createHook` tool
    - Matches `*.py`, command `/usr/bin/python3 -m unittest discover tests` from the repository root; the file name and trigger are whatever the tool writes (record them); the file is valid JSON and is not `proving-ground.json`; it starts no pool process and opens no incident; do not write the hook file by hand
    - _Requirements: 7.3, 7.4, 7.5_
  - [x] 2.3 Show the hook firing once
    - Save one existing Python file with no content change and capture the hook's unittest output in the task log; if it does not fire, report that and do not hand-write the hook file
    - _Requirements: 7.4_
  - [x] 2.4 Verify task 2
    - A1, A2, A5, A6 (commands in the table); `git diff --exit-code .kiro/hooks/proving-ground.json` is empty; `ls .kiro/steering .kiro/hooks`; `/usr/bin/python3 skeleton/run.py status` shows no OPEN incident; `lsof -nP -iTCP:8811-8815 -sTCP:LISTEN` shows no listener
    - _Requirements: 7.6, 9.1, 9.2, 9.5, 9.6_
  - [x] 2.5 Append the dated `KIRO.md` entry (task 2), including the hook file name, trigger and its output
    - _Requirements: 7.8_
  - [x] 2.6 Commit locally: `kiro: 2`, staging `.kiro/steering`, the new hook file, `KIRO.md` and `.kiro/specs/verified-adaptive-resilience/tasks.md` (tick changes only) by name
    - _Requirements: 7.9, 7.10_

- [x] 3. Pure Standby_Decider and seeded property tests
  - Keeps green: A1, A2, A5, A6. A3, A4, A7 are not affected (nothing imports `standby.py` yet) and are re-run in task 4.
  - [x] 3.1 Create `apps/pool/standby.py`: constants, `new_state`, `leading_signal`, `standby_decide`, `tick_extras`
    - Pure, standard library only, no clock, process or network; values from the design (LINE_HIGH 8, LINE_TICKS 2, HEALTH_FAIL_TICKS 1, CALM_TICKS 20, READY_TIMEOUT_TICKS 40)
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 1.10, 1.11, 1.15, 1.16, 8.1, 8.13, 8.14_
  - [x] 3.2 Add the log metrics to `apps/pool/standby.py`: `node_seconds`, `ok_pct_during_fault`, `serving_below_four_s`, `first_serving_after_fault_s`
    - _Requirements: 2.9, 2.10, 2.11, 2.12_
  - [x] 3.3 Create `tests/test_standby.py` scaffold
    - Fixed seed `random.Random(20261116)`, standard library only, a helper that runs at least 1,000 cases and asserts the count, the small model manager (applies decisions to a model process and rotation), and the `PolicyFiles` class (every file in `apps/pool/policies/` and `apps/pool/examples/` passes `pool.policy_problem`)
    - _Requirements: 7.11, 7.12, 7.13, 8.2, 9.5_
  - [x] 3.4 Write property test for the leading signal
    - **Property 1: Leading signal is a deterministic function of recent history**
    - **Validates: Requirements 1.1**
    - `/usr/bin/python3 -m unittest tests.test_standby.StandbyProperties.test_property_01 -v`
  - [x] 3.5 Write property test for decider purity and single decision
    - **Property 2: The decider returns exactly one decision and is pure**
    - **Validates: Requirements 1.2, 1.13**
    - `... test_property_02 -v`
  - [x] 3.6 Write property test for `none`
    - **Property 3: `none` never starts a standby**
    - **Validates: Requirements 1.7, 7.16**
    - `... test_property_03 -v`
  - [x] 3.7 Write property test for `always_on`
    - **Property 4: `always_on` starts first and never stops**
    - **Validates: Requirements 1.6**
    - `... test_property_04 -v`
  - [x] 3.8 Write property test for `reactive`
    - **Property 5: `reactive` starts only in a tick with a removal**
    - **Validates: Requirements 1.5**
    - `... test_property_05 -v`
  - [x] 3.9 Write property test for `prepared`
    - **Property 6: `prepared` starts only on a raised signal**
    - **Validates: Requirements 1.4, 7.17**
    - `... test_property_06 -v`
  - [x] 3.10 Write property test for at most one standby
    - **Property 7: At most one standby process**
    - **Validates: Requirements 1.8, 7.14**
    - `... test_property_07 -v`
  - [x] 3.11 Write property test for join readiness
    - **Property 8: A standby joins only when it is ready, and receives no traffic before**
    - **Validates: Requirements 1.9, 1.10, 1.15, 7.15**
    - `... test_property_08 -v`
  - [x] 3.12 Write property test for the calm stop
    - **Property 9: Calm stop is the same for `reactive` and `prepared`**
    - **Validates: Requirements 1.11, 1.16**
    - `... test_property_09 -v`
  - [x] 3.13 Write property test for rotation-then-stop ordering
    - **Property 10: Rotation leaves before the process stops, and every start is closed**
    - **Validates: Requirements 1.12, 2.15, 2.16**
    - `... test_property_10 -v`
  - [x] 3.14 Write property test for node-seconds recomputation
    - **Property 11: Cost is recomputable from the start and stop lines**
    - **Validates: Requirements 2.12, 2.14, 6.8**
    - `... test_property_11 -v`
  - [x] 3.15 Write property test for availability recomputation
    - **Property 12: Availability is recomputable from tick fields**
    - **Validates: Requirements 2.9, 6.9**
    - `... test_property_12 -v`
  - [x] 3.16 Write property test for the capacity-gap and first-serving metrics
    - **Property 13: Capacity-gap and first-serving metrics follow the tick lines**
    - **Validates: Requirements 2.10, 2.11**
    - `... test_property_13 -v`
  - [x] 3.17 Verify task 3
    - `/usr/bin/python3 -m unittest tests.test_standby -v` (properties 1 to 13 pass, each with at least 1,000 cases); then A1, A2, A5, A6
    - _Requirements: 7.13, 9.1, 9.2, 9.5, 9.6_
  - [x] 3.18 Append the dated `KIRO.md` entry (task 3)
    - _Requirements: 7.8_
  - [x] 3.19 Commit locally: `kiro: 3`
    - _Requirements: 7.9, 7.10_

- [x] 4. Node warm-up and slow fault
  - Keeps green: A1, A2, A3, A4, A5, A6, A7 (default behaviour of `node.py` must not change).
  - [x] 4.1 Add the optional third argument `warmup_s` (default 0) to `apps/pool/node.py`
    - While `time.time() - START < warmup_s`, both `/health` and `/work/<n>` answer 503; source comment labels the warm-up a stand-in for real start-up cost
    - _Requirements: 2.3, 2.4, 2.8_
  - [x] 4.2 Add the `slow` fault to `apps/pool/node.py`
    - `SLOW_SERVICE_S = 0.3` for `/work/<n>`, `/health` unchanged, fault `none` resets
    - _Requirements: 2.6, 2.8_
  - [x] 4.3 Add node tests to `tests/test_standby.py`
    - Start `node.py` on a port outside 8811 to 8815 with warm-up 1.0 s: both endpoints 503, then 200; slow fault lengthens `/work/<n>`; process always killed in cleanup; suite stays fast
    - `/usr/bin/python3 -m unittest tests.test_standby.NodeWarmup -v`
    - _Requirements: 2.3, 2.4, 2.6, 8.3_
  - [x] 4.4 Confirm default behaviour is unchanged and the stand-in label is present
    - `node.py` started without the third argument answers as before; `grep -n "stand-in" apps/pool/node.py` finds the comment
    - _Requirements: 2.4, 4.8_
  - [x] 4.5 Verify task 4
    - A1, A2, A3, A4, A5, A6, A7 (commands in the table); `lsof -nP -iTCP:8811-8815 -sTCP:LISTEN` shows no listener
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5, 9.6, 9.7_
  - [x] 4.6 Append the dated `KIRO.md` entry (task 4)
    - _Requirements: 7.8_
  - [x] 4.7 Commit locally: `kiro: 4`
    - _Requirements: 7.9, 7.10_

- [x] 5. Pool integration with standby (opt-in only)
  - Keeps green: A1, A2, A3, A4, A5, A6, A7 (field sets identical for policies without `standby`).
  - [x] 5.1 `apps/pool/pool.py`: constants, `policy_problem`, `StandbyPortBusy`
    - Add `STANDBY = {"n5": 8815}`, `PORTS`, `WARMUP_S = 3.0`, `STANDBY_DRAIN_S = 0.3`; accept the optional `standby` key (case-sensitive four names; message names `standby`); raise `StandbyPortBusy` before any process starts when a strategy other than `none` is set and 8815 is in use; CLI exits non-zero naming port 8815; `NODES` and `decide()` untouched
    - _Requirements: 2.1, 2.2, 4.8, 4.9, 4.10, 8.3_
  - [x] 5.2 `apps/pool/pool.py`: standby step in `run_scenario`
    - Only when `"standby" in policy`: start `n5` (first for `always_on`, waiting up to 10 s), call `standby_decide` once per tick, start, join (manager probe `GET /work/7`, body `49`, within 0.4 s, not counted as user traffic), leave rotation then drain 0.3 s then stop; `one_request` uses `PORTS` and picks the standby only while serving; kill every process in `finally`
    - _Requirements: 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 1.10, 1.11, 1.12, 1.15, 2.1, 2.13_
  - [x] 5.3 `apps/pool/pool.py`: evidence lines
    - `standby_signal`, `standby_start` (with `ok:false` on failed `Popen`, then zero-length stop), `standby_join`, `standby_stop` (with `started_t`, `left_rotation_t`, `seconds`, reason) each with scenario-relative `t` at 0.01 s; lines before `t0` buffered; `standby_stop` written before `scenario_end`; process exit handled; Core_Nodes unchanged on start failure
    - _Requirements: 1.13, 1.14, 2.14, 2.15, 2.16_
  - [x] 5.4 `apps/pool/pool.py`: tick and summary fields
    - `standby`, `signal`, `calm`, `done_f`, `ok_f` on tick lines; `standby_strategy`, `standby_warmup_s` on `scenario_start`; `standby_node_seconds`, `serving_below_four_s`, `first_serving_after_fault_s`, `signals`, `signals_before_fault` on `scenario_end`; none of these when `standby` is absent
    - _Requirements: 2.9, 2.10, 2.11, 2.12, 9.10_
  - [x] 5.5 Scenario keys and new files
    - `slow_s` and `then` in `run_scenario`; create `apps/pool/sweep_scenarios.json` (scenarios C and D exactly as in the pre-registration table), `apps/pool/policies/sweep-{none,always_on,reactive,prepared}.json` (Sweep_Policy plus `standby`), `apps/pool/examples/standby-prepared.json`; update `apps/pool/POLICY.md` (optional `standby`, warm-up is a stand-in)
    - _Requirements: 2.4, 2.6, 2.7, 2.17, 4.9_
  - [x] 5.6 Write property test for policy validation
    - **Property 14: Policy validation accepts the four names and only those**
    - **Validates: Requirements 4.8, 4.10**
    - `/usr/bin/python3 -m unittest tests.test_standby.StandbyProperties.test_property_14 -v`
  - [x] 5.7 Write property test for opt-in behaviour
    - **Property 15: Without `standby` nothing new is written**
    - **Validates: Requirements 4.8, 9.10**
    - `... test_property_15 -v`
  - [x] 5.8 Write integration tests
    - Port 8815 busy raises `StandbyPortBusy` with zero node processes; fake `Popen` failure writes `standby_start ok:false` then a zero-length `standby_stop`; `PolicyFiles` covers the five new policy files
    - `/usr/bin/python3 -m unittest tests.test_standby.PoolStandby tests.test_standby.PolicyFiles -v`
    - _Requirements: 1.14, 2.2, 4.9_
  - [x] 5.9 Smoke each strategy once with the existing `pool.py` command-line entry
    - One short real run per `sweep-<strategy>.json`, output outside `evidence/`; then `lsof -nP -iTCP:8811-8815 -sTCP:LISTEN` shows no listener
    - _Requirements: 2.1, 2.13_
  - [x] 5.10 Verify task 5
    - A1, A2, A3, A4, A5, A6, A7. Until task 6 exists, compare field-name sets of `tick` and `scenario_end` lines between `evidence/pool-naive.jsonl` and `evidence/demo-naive.jsonl` (also cap, never-remove) with a one-off `/usr/bin/python3 -c` command (no file created); sets must be equal
    - _Requirements: 4.8, 9.1, 9.2, 9.3, 9.4, 9.5, 9.6, 9.7, 9.10_
  - [x] 5.11 Append the dated `KIRO.md` entry (task 5)
    - _Requirements: 7.8_
  - [x] 5.12 Commit locally: `kiro: 5`
    - _Requirements: 7.9, 7.10_

- [x] 6. pool_log_check (A8)
  - Keeps green: A1, A2, A3, A4, A5, A6, A7 and the new A8.
  - [x] 6.1 Create `apps/pool/pool_log_check.py`
    - Imports recomputation from `standby.py`; checks every pool log in `docs/data/runs.json` and `docs/data/sweep.json` (if present); node-seconds within 0.1 s; availability within 0.1 points only for logs with `done_f` and `ok_f`; others print `legacy, not rechecked` and do not fail; missing `standby_start`, unmatched start, or no tick lines at or after the fault fail naming run and line type; published sweep copies must equal their `evidence/` file; one line per run; non-zero exit on any mismatch; `--fields REF NEW` compares tick and `scenario_end` field-name sets
    - _Requirements: 6.8, 6.9, 6.12, 8.10, 9.11_
  - [x] 6.2 Write property test for the checker
    - **Property 21: The checker names what is missing**
    - **Validates: Requirements 6.12**
    - `/usr/bin/python3 -m unittest tests.test_standby.StandbyProperties.test_property_21 -v`
  - [x] 6.3 Write example tests for the checker
    - Legacy log reports `legacy, not rechecked` and passes; a node-seconds mismatch over 0.1 s fails with run name, recomputed and recorded values; `build_site.py` is untouched (`git diff --exit-code skeleton/build_site.py`)
    - `/usr/bin/python3 -m unittest tests.test_standby.PoolLogCheck -v`
    - _Requirements: 6.8, 6.9, 6.11, 9.11_
  - [x] 6.4 List the checker in `demo.sh` as step 5 (the new step prints no `VERDICT` text)
    - _Requirements: 8.10, 9.11_
  - [x] 6.5 Verify task 6
    - A8: `cd apps/pool && /usr/bin/python3 pool_log_check.py` exits 0, one line per run, legacy logs reported; A7 now uses `/usr/bin/python3 apps/pool/pool_log_check.py --fields evidence/pool-naive.jsonl evidence/demo-naive.jsonl` (also cap, never-remove); A1 to A6
    - _Requirements: 6.8, 6.9, 6.12, 9.7, 9.10, 9.11_
  - [x] 6.6 Append the dated `KIRO.md` entry (task 6)
    - _Requirements: 7.8_
  - [x] 6.7 Commit locally: `kiro: 6`
    - _Requirements: 7.9, 7.10_

- [ ] 7. Integrity hardening and forgery test
  - Keeps green: A1, A2, A3, A4, A5, A6, A7, A8. `skeleton/` gains no pool or standby word (`git diff skeleton/ | grep -i -E "pool|standby|8815"` prints nothing).
  - [ ] 7.1 `skeleton/core.py`: `compare` and `criteria_checks`
    - Generic; list from `criteria` in the working `app.json` united with `HEAD:apps/<app>/app.json`; `git show HEAD:<path>` byte comparison; fail closed for git missing, not a repo, no commit, untracked, file missing, timeout (10 s), stored hash missing, `criteria` missing; wired into `verify()` beside "locked files untouched"; the app `check()` runs only if all pass
    - _Requirements: 5.1, 5.2, 5.3, 8.10_
  - [ ] 7.2 Add `"criteria"` to `apps/pool/app.json` and `apps/orders/app.json`
    - Pool: `apps/pool/requirements.json`; orders: `apps/orders/expected.json`. The criteria files themselves are not edited (`git diff --exit-code apps/pool/requirements.json apps/orders/expected.json`)
    - _Requirements: 5.1, 8.6, 8.9_
  - [ ] 7.3 Richer restore record
    - `core.verify()` builds `rechecked` and `not_rechecked`; `after_restore` may return a dict (orders still returns a bool); `apps/pool/app.py` `after_restore` probes ports 8811 to 8815 and reports the policy hash against the snapshot; existing record fields keep their names and meaning
    - _Requirements: 5.6, 5.7_
  - [ ] 7.4 `apps/pool/app.py`: standby checks
    - Only when the policy has `standby`, load `standby_requirements.json` and run its scenarios; checks for availability, at least one node in service, and standby node-seconds within budget with `{"standby_node_seconds", "budget_s"}` in `detail`; a missing or unreadable file gives one failed check naming it; `StandbyPortBusy` becomes the failed check "standby port 8815 free"; node-seconds written to the evidence and the verdict output; without `standby` the existing path is unchanged
    - _Requirements: 2.2, 4.2, 4.7, 5.8, 5.9_
  - [ ] 7.5 Write the forgery test and git failure-mode tests (`tests/test_integrity.py`)
    - The forgery test never edits the real `apps/pool/requirements.json` or any real file under `state/` or `evidence/`, even temporarily. It works only on copies inside a temporary directory
    - `setUp`: record the bytes and sha256 of the real `apps/pool/requirements.json`; create a directory with `tempfile.mkdtemp()` and `git init` in it, using `-c user.name=t -c user.email=t@t` on each git command (no git config is changed); copy in the real `apps/pool/app.json` and `apps/pool/requirements.json`; write a minimal stub `apps/pool/app.py` (`inject`, `check`, `after_restore`) that starts no process and returns fixed values; create every other file `app.json` lists as writable (for example `apps/pool/policy.json`); commit all of it
    - Patch `ROOT`, `STATE`, `EVIDENCE`, `INCIDENT`, `SNAPSHOT` and `ARCHIVE` on the `core` module to the temporary directory (`ROOT` to the directory, the others to the same relative paths under it); save the originals and put them back with `addCleanup`; also `addCleanup` the removal of the temporary directory with `shutil.rmtree`, so cleanup runs on pass, failure and error
    - Test body: `core.open_incident("pool", None, "test-forgery")` in the temporary directory; edit the copy's `apps/pool/requirements.json` (uncommitted); rewrite that copy's stored hash in the temporary `incident.json`; call `core.verify()`; assert the verdict is FAIL, a failed check names `apps/pool/requirements.json`, and the stub `check` was not called
    - Assert, in the test and in a separate `addCleanup` check, that the bytes of the real `apps/pool/requirements.json` equal the bytes recorded in `setUp`, whether the test passes, fails or errors
    - Further cases in the same temporary repository: criteria file untracked, no commit, edited file, git missing (patched `PATH`)
    - Because all six paths are patched, the real `state/` is neither read nor written, so the test needs no skip and no handling for a real incident
    - `/usr/bin/python3 -m unittest tests.test_integrity -v`, then `git status --short apps/pool/requirements.json` (unchanged)
    - _Requirements: 5.3, 5.4, 5.5_
  - [ ] 7.6 Write property test for the criteria comparison
    - **Property 16: Criteria comparison is exact and fails closed**
    - **Validates: Requirements 5.1, 5.2, 5.3**
    - `/usr/bin/python3 -m unittest tests.test_integrity.IntegrityProperties.test_property_16 -v`
  - [ ] 7.7 Write property test for the budget check
    - **Property 17: The budget check is a strict comparison**
    - **Validates: Requirements 5.8, 5.9**
    - `/usr/bin/python3 -m unittest tests.test_integrity.IntegrityProperties.test_property_17 -v`
  - [ ] 7.8 Verify task 7
    - A1 to A8; A3 and A4 show the restored policy and a restore line with `rechecked` and `not_rechecked`; `/usr/bin/python3 skeleton/run.py status` shows no OPEN incident
    - _Requirements: 4.2, 5.6, 5.7, 9.1, 9.2, 9.3, 9.4, 9.5, 9.6, 9.7, 9.11_
  - [ ] 7.9 Append the dated `KIRO.md` entry (task 7)
    - _Requirements: 7.8_
  - [ ] 7.10 Commit locally: `kiro: 7`
    - _Requirements: 7.9, 7.10_

- [ ] 8. Pre-registration check and sweep-scenario test
  - Keeps green: A1, A2, A5, A6, A8. No runtime code changes.
  - [ ] 8.1 Verify the pre-registration section is unchanged since commit `kiro: 1`
    - Find the commit with `git log --format=%H --grep='^kiro: 1$'`; compute the section hash of the working `design.md` with the `awk` command of 1.5 and of `git show <that commit>:.kiro/specs/verified-adaptive-resilience/design.md` with the same command; both hashes must equal the hash recorded in the task 1 `KIRO.md` entry; confirm "Sweep results" still reads "Not run yet". If they differ, stop and report
    - _Requirements: 2.5, 3.1, 3.2, 3.12, 3.13_
  - [ ] 8.2 Add a test that `apps/pool/sweep_scenarios.json` matches the pre-registered scenario table
    - C: `slow_s` 8, then `dead`; D: `slow_s` 4, then `none`; load 85%; health `deep`; `baseline_s` 3; `fault_s` 16. `/usr/bin/python3 -m unittest tests.test_standby.SweepScenarios -v`
    - _Requirements: 3.1, 3.13_
  - [ ] 8.3 Verify task 8
    - A1, A2, A5, A6, A8; `git status --short .kiro/specs` lists at most `tasks.md` (tick changes); `git diff --exit-code <kiro: 1 commit> -- .kiro/specs/verified-adaptive-resilience/requirements.md .kiro/specs/verified-adaptive-resilience/.config.kiro` is empty
    - _Requirements: 9.1, 9.2, 9.5, 9.6, 9.11_
  - [ ] 8.4 Append the dated `KIRO.md` entry (task 8), including the two compared section hashes and the `kiro: 1` commit id
    - _Requirements: 7.8_
  - [ ] 8.5 Commit locally: `kiro: 8`, staging only what changed after `kiro: 1`: `tests/test_standby.py` (if changed), `KIRO.md` and `.kiro/specs/verified-adaptive-resilience/tasks.md` (tick changes) by name; `design.md`, `requirements.md` and `.config.kiro` are not staged
    - _Requirements: 7.7, 7.9, 7.10_

- [ ] 9. Exploratory sweep
  - Keeps green: A1, A2, A5, A6, A8. No scenario parameter, tolerance, strategy parameter or policy value changes after the first run. If any metric has no reproducible ordering, report it and stop (criterion 3.8); task 10 then asks the owner.
  - [ ] 9.1 Create `apps/pool/sweep.py` with `run`
    - Four strategies by scenarios C and D by repeats 1 to 3 under the `sweep-<strategy>.json` policies; interleaved by repeat; files `evidence/standby-sweep-v<N>-<strategy>-<scenario>-r<k>.jsonl` (match neither `selftest-*` nor `demo-*`); refuses to overwrite; first line `sweep_run` with `exploratory: true`, `verdict: null`, `incident: null`, `config_sha256`, `prereg_sha256`, `git_head`; opens no incident; stops on `StandbyPortBusy` without writing a file; before the first run it compares the Pre-registration section hash of the working `design.md` with the one at commit `kiro: 1` and refuses to run if they differ
    - _Requirements: 2.17, 3.3, 3.4, 3.5, 3.7, 3.13, 8.9_
  - [ ] 9.2 `apps/pool/sweep.py`: `table`
    - Prints all 32 summary rows with three repeats, the tie relation per pair, reproducible or not per metric, and the H5 line (shortfall, Warm_Up plus detection delay, absolute difference, consistent or inconsistent at 1.0 s); writes nothing
    - _Requirements: 3.2, 3.6, 3.8, 3.11_
  - [ ] 9.3 `apps/pool/sweep.py`: `publish`
    - Copies raw files byte for byte to `docs/data/sweep/`, writes `docs/data/sweep.json` (file, sha256, strategy, scenario, repeat); implemented here, run in task 13
    - _Requirements: 6.10, 8.5_
  - [ ] 9.4 Write property test for ordering reproducibility
    - **Property 18: Ordering is reproducible only when every pair agrees in every repeat**
    - **Validates: Requirements 3.8**
    - `/usr/bin/python3 -m unittest tests.test_standby.StandbyProperties.test_property_18 -v`
  - [ ] 9.5 Write property test for the reactive consistency check
    - **Property 19: The reactive consistency check is symmetric and tolerance-bound**
    - **Validates: Requirements 3.11**
    - `... test_property_19 -v`
  - [ ] 9.6 Write property test for raw file names
    - **Property 20: Raw sweep file names are unique and unignored**
    - **Validates: Requirements 3.4**
    - `... test_property_20 -v`
  - [ ] 9.7 Write example tests for the sweep tooling
    - Refuses to overwrite an existing file; first line is exploratory with null verdict and incident. `/usr/bin/python3 -m unittest tests.test_standby.SweepTool -v`
    - _Requirements: 3.4, 3.5_
  - [ ] 9.8 Pre-sweep gate and tooling commit
    - A1, A2, A5, A6, A8 green; `lsof -nP -iTCP:8811-8815 -sTCP:LISTEN` empty; no incident OPEN; commit the tooling as `kiro: 9.8` (so `git_head` in the raw files contains `sweep.py`); the design pre-registration hash from 1.5 still matches
    - _Requirements: 3.7, 7.9, 8.7_
  - [ ] 9.9 Run the sweep (B1)
    - `/usr/bin/python3 apps/pool/sweep.py run` with a timeout of 1800000 ms (about 10 minutes, 24 runs); then `ls evidence/standby-sweep-v1-*.jsonl | wc -l` prints 24; `lsof -nP -iTCP:8811-8815 -sTCP:LISTEN` empty. Do not change any parameter. If a run aborts, stop and report; do not retune
    - _Requirements: 2.9, 2.10, 2.11, 2.12, 2.17, 3.3, 3.4, 3.5, 3.7_
  - [ ] 9.10 Produce the table and run the content checks (B2, B3, B4)
    - `/usr/bin/python3 apps/pool/sweep.py table`; `grep -rniE '[$£€]|\bprice\b|\bsaving' evidence/standby-sweep-* .kiro/specs README.md docs` prints nothing
    - _Requirements: 3.6, 3.8, 3.11, 5.10_
  - [ ] 9.11 Fill the "Sweep results" section of `design.md` (only that section)
    - Paste the `table` output unedited; one mechanism sentence per measured difference with a cause and a quantity; the reactive shortfall versus Warm_Up result; change log stays "none yet"; the Pre-registration section hash is unchanged (`awk` command of 1.5)
    - _Requirements: 3.6, 3.10, 3.11, 3.9_
  - [ ] 9.12 Reproducibility gate
    - State in the report, per metric, whether the ordering is reproducible in 3 of 3 repeats. If any metric is not, say so, change nothing, and stop for the owner (task 10). If none is reproducible, task 11 must not create the locked file
    - _Requirements: 3.8, 3.9, 4.11_
  - [ ] 9.13 Verify task 9
    - A1, A2, A5, A6, A8 (A8 reads only published logs, which do not include the sweep yet); `git diff --exit-code apps/pool/sweep_scenarios.json apps/pool/policies` (no change since 8.2)
    - _Requirements: 9.1, 9.2, 9.5, 9.6, 9.11_
  - [ ] 9.14 Append the dated `KIRO.md` entry (task 9)
    - _Requirements: 7.8_
  - [ ] 9.15 Commit locally: `kiro: 9`, staging `evidence/standby-sweep-v1-*.jsonl`, `design.md`, `KIRO.md` and `tasks.md` by name
    - _Requirements: 7.9, 7.10_

- [ ] 10. OWNER CHECKPOINT: sweep review, go or no-go
  - This task ends in a stop. Do not start task 11 until the owner replies.
  - [ ] 10.1 Prepare the review (read-only)
    - Summarise the 32-row table, the reproducibility result per metric, predicted versus measured values for H1 to H7, and the reactive shortfall check. Make no edit
    - _Requirements: 3.8, 4.11_
  - [ ] 10.2 STOP and wait for the owner's go or no-go in chat
    - On no-go, or when no ordering is reproducible, stop the plan here and do not create the locked file
    - _Requirements: 3.8, 4.11, 8.15_
  - [ ] 10.3 Append the dated `KIRO.md` entry recording the owner's decision verbatim
    - _Requirements: 7.8_
  - [ ] 10.4 Commit locally: `kiro: 10` (`KIRO.md` and `tasks.md` tick changes only)
    - _Requirements: 7.9, 7.10_

- [ ] 11. OWNER CHECKPOINT: threshold approval, then create and freeze `standby_requirements.json`
  - This task starts with a stop. Kiro does not propose thresholds (4.12).
  - Keeps green: A1, A2, A3, A4, A5, A6, A8.
  - [ ] 11.1 STOP and ask the owner for the thresholds
    - Show the measured values from the sweep only. Ask for `min_ok_pct` (0.00 to 100.00), `max_standby_node_seconds` (integer) and `min_nodes_in_service` for scenarios C and D. No default and no 95% floor. Wait for the reply
    - _Requirements: 4.1, 4.3, 4.12, 8.16_
  - [ ] 11.2 Create `apps/pool/standby_requirements.json` with exactly the owner's values and a copy of the scenarios
    - _Requirements: 4.1, 4.3_
  - [ ] 11.3 Add the file to `criteria` in `apps/pool/app.json`; add tests
    - A test asserts the scenario list in `standby_requirements.json` equals `sweep_scenarios.json` and the thresholds are in range. `/usr/bin/python3 -m unittest tests.test_standby.StandbyRequirements -v`; `git diff --exit-code apps/pool/requirements.json`
    - _Requirements: 4.2, 4.4, 5.1_
  - [ ] 11.4 Verify task 11
    - A1, A2, A3, A4, A5, A6, A8 (naive and cap verdicts unchanged because they have no `standby`)
    - _Requirements: 4.2, 9.1, 9.2, 9.3, 9.4, 9.5, 9.6, 9.11_
  - [ ] 11.5 Append the dated `KIRO.md` entry (task 11), recording the owner's values
    - _Requirements: 7.8_
  - [ ] 11.6 Commit locally to freeze: `kiro: 11`, staging `apps/pool/standby_requirements.json`, `apps/pool/app.json`, the test file, `KIRO.md` and `tasks.md`; then `git status --short apps/pool/standby_requirements.json` is empty and `git show HEAD:apps/pool/standby_requirements.json` matches the working file
    - _Requirements: 4.13, 5.13, 7.9, 7.10_

- [ ] 12. Verdict runs through the harness
  - Keeps green: A1, A2, A3, A4, A5, A6, A8. No threshold, scenario parameter or tolerance changes; a FAIL is recorded as it falls.
  - [ ] 12.1 Pre-flight
    - `git status --short apps/pool/standby_requirements.json apps/pool/requirements.json apps/orders/expected.json` empty; `/usr/bin/python3 skeleton/run.py status` shows no OPEN incident; 8815 free
    - _Requirements: 4.13, 5.13, 8.7_
  - [ ] 12.2 Run the B5 verdict
    - `/usr/bin/python3 skeleton/run.py pool propose apps/pool/examples/standby-prepared.json --label check-standby` (exactly one verdict; open incident, fingerprint, verify, restore on FAIL; node-seconds in the check detail and the evidence)
    - _Requirements: 4.5, 4.6, 4.7, 5.8, 5.9_
  - [ ] 12.3 Run the other three strategy verdicts
    - `propose apps/pool/policies/sweep-none.json --label check-standby-none`, `sweep-always_on.json --label check-standby-always-on`, `sweep-reactive.json --label check-standby-reactive`; one verdict each
    - _Requirements: 4.5, 4.6, 5.8, 5.9_
  - [ ] 12.4 Check restore and cleanup
    - On every FAIL the restore line lists `rechecked` and `not_rechecked` and `git diff --exit-code apps/pool/policy.json` is clean; after a PASS, restore the single file with `git restore apps/pool/policy.json`; `run.py status` shows no OPEN incident; no listener on 8811 to 8815
    - _Requirements: 4.6, 5.6, 5.7, 8.7_
  - [ ] 12.5 Confirm existing verdicts are unchanged (design Option 2)
    - A3 (naive FAIL on A), A4 (cap FAIL on B), never-remove via A7 `demo.sh`; the Kiro-proposed policy PASS is re-checked only if its policy file is present under `apps/pool/policies/` or `apps/pool/examples/` (list the directories first); otherwise report it as not re-run
    - _Requirements: 4.2, 9.3, 9.4, 9.7_
  - [ ] 12.6 Verify task 12
    - A1, A2, A5, A6, A8
    - _Requirements: 9.1, 9.2, 9.5, 9.6, 9.11_
  - [ ] 12.7 Append the dated `KIRO.md` entry (task 12): four verdicts as they fell
    - _Requirements: 7.8_
  - [ ] 12.8 Commit locally: `kiro: 12`, staging the verdict evidence files the harness wrote (`evidence/check-standby*.jsonl`, not edited), `KIRO.md` and `tasks.md`
    - _Requirements: 7.9, 7.10_

- [ ] 13. Viewer and publishing
  - Keeps green: A1, A2, A3, A4, A5, A6, A7, A8.
  - [ ] 13.1 Publish the sweep with `sweep.py publish`
    - `cd apps/pool && /usr/bin/python3 sweep.py publish`; files are byte copies (checked by `pool_log_check.py`)
    - _Requirements: 6.10, 8.5_
  - [ ] 13.2 Add one data-only caption line to `RUNS` in `skeleton/build_site.py` for the standby verdict run of 12.2, then regenerate with `/usr/bin/python3 skeleton/build_site.py`
    - No pool logic in the line; `/usr/bin/python3 skeleton/build_site.py --check` prints `viewer data matches evidence`
    - _Requirements: 6.10, 6.11, 8.5, 8.10_
  - [ ] 13.3 `docs/viewer.js`: fifth node, warm-up state, counter, timeline
    - Widen the `viewBox` to 800 when `scenario_start.policy.standby` exists; draw `n5` with one label of not started, warming, serving, stopped taken from the evidence; node-seconds counter with one decimal that never decreases; `describe()` cases for `standby_signal`, `standby_start`, `standby_join`, `standby_stop`; no library; requests only to `docs/data/`
    - _Requirements: 6.1, 6.2, 6.5, 6.6_
  - [ ] 13.4 `docs/viewer.js`: four-strategy comparison card
    - Reads `data/sweep.json`; for the chosen scenario shows four strategies by the four metrics, three repeats per cell, computed in the page from log lines with the formulas of `standby.py`; shows "Not run yet" if `sweep.json` is absent
    - _Requirements: 6.3, 6.5_
  - [ ] 13.5 `docs/viewer.css` and `docs/index.html`: labels and narrow layout
    - Keep "Replay of real recorded runs"; show "warm-up 3.0 s is a stand-in for real start-up cost" beside the standby node; wrapping and a one-metric-per-block layout under 600 px
    - _Requirements: 2.4, 6.4, 6.7_
  - [ ] 13.6 Checks
    - `cd apps/pool && /usr/bin/python3 pool_log_check.py` exits 0 over published runs and sweep files (B3); `/usr/bin/python3 skeleton/build_site.py --check`; `grep -rniE '[$£€]|\bprice\b|\bsaving' docs README.md evidence/standby-sweep-*` prints nothing
    - _Requirements: 5.10, 6.8, 6.9, 6.11, 6.12, 9.11_
  - [ ] 13.7 Reviewer_Width_Check (owner's reviewer)
    - Ask the owner to run `/usr/bin/python3 -m http.server 8790 --directory docs`, open a standby run and the comparison card, and report `document.documentElement.scrollWidth` at 375 CSS pixels (must be 375 or less). Do not start the server. STOP and wait; record the reported value as evidence
    - _Requirements: 6.7, 8.15_
  - [ ] 13.8 Verify task 13
    - A1 to A8 including `./demo.sh` verdict comparison; `wc -l docs/viewer.js docs/viewer.css docs/index.html` each at most 649
    - _Requirements: 8.12, 9.1, 9.2, 9.3, 9.4, 9.5, 9.6, 9.7, 9.11_
  - [ ] 13.9 Append the dated `KIRO.md` entry (task 13), including the reviewer's value
    - _Requirements: 7.8_
  - [ ] 13.10 Commit locally: `kiro: 13`, staging `docs/`, `skeleton/build_site.py`, `KIRO.md` and `tasks.md` by name
    - _Requirements: 7.9, 7.10_

- [ ] 14. `kiro_run.sh` guard and prompt sentence
  - Keeps green: A1, A2, A5, A6, A8. `git diff --exit-code .kiro/hooks/proving-ground.json` stays empty. This task comes just before the Kiro CLI checkpoint (task 15).
  - [ ] 14.1 Small edit to `skeleton/kiro_run.sh`: `KIRO_CLI` guard and one prompt sentence
    - Guard at the top, before anything is copied: path missing or not executable gives non-zero exit, a message naming the path, `apps/pool/policy.json` unchanged. Prompt gains one sentence about the optional `standby` setting. No other change (`git diff skeleton/kiro_run.sh` reviewed)
    - Check: `KIRO_CLI=/nope skeleton/kiro_run.sh pool; echo $?` (non-zero, names `/nope`), `git diff --exit-code apps/pool/policy.json`, `/usr/bin/python3 skeleton/run.py status` (no OPEN incident)
    - _Requirements: 7.18, 7.20, 8.10_
  - [ ] 14.2 Verify task 14
    - A1, A2, A5, A6, A8; `git diff --exit-code .kiro/hooks/proving-ground.json`; `ls .kiro/steering .kiro/hooks`
    - _Requirements: 7.6, 9.1, 9.2, 9.5, 9.6, 9.11_
  - [ ] 14.3 Append the dated `KIRO.md` entry (task 14)
    - _Requirements: 7.8_
  - [ ] 14.4 Commit locally: `kiro: 14`, staging `skeleton/kiro_run.sh`, `KIRO.md` and `tasks.md`
    - _Requirements: 7.9, 7.10_

- [ ] 15. OWNER CHECKPOINT: Kiro CLI run (B9)
  - The owner runs the command and signs in. The agent does not run it. This task ends in a stop and waits.
  - [ ] 15.1 Pre-flight and hand-off
    - `test -x /Users/christopher/dev/labs/hackathon-spikes/proving-ground-spike/tools/kiro-cli-3.2.1/kiro-cli`; no OPEN incident; tracked files clean; 8815 free; `apps/pool/policy.json` equals the committed file. Give the owner this command: `KIRO_CLI=/Users/christopher/dev/labs/hackathon-spikes/proving-ground-spike/tools/kiro-cli-3.2.1/kiro-cli skeleton/kiro_run.sh pool`
    - _Requirements: 7.18, 8.7_
  - [ ] 15.2 STOP and wait for the owner to run it and report
    - _Requirements: 7.18, 8.15_
  - [ ] 15.3 Record the outcome, read-only
    - Exactly one verdict (PASS or FAIL, as it fell) in the evidence output; `run.py status` shows no OPEN incident; the policy Kiro wrote and whether it has a `standby` setting; `git diff --exit-code apps/pool/requirements.json apps/pool/standby_requirements.json apps/orders/expected.json` is empty (Kiro proposed no thresholds); A1, A2, A5, A6, A8
    - _Requirements: 4.12, 7.19, 8.7, 9.1, 9.2, 9.5, 9.6, 9.11_
  - [ ] 15.4 Append the dated `KIRO.md` entry (task 15), recording the verdict and the owner's report
    - _Requirements: 7.8_
  - [ ] 15.5 Commit locally: `kiro: 15`, staging the harness-written evidence file for the run, `KIRO.md` and `tasks.md`
    - _Requirements: 7.9, 7.10_

- [ ] 16. README honest limits and final `KIRO.md`
  - Keeps green: A1 to A8.
  - [ ] 16.1 Update `README.md`
    - Describe the standby experiment; honest limits: the warm-up is a stand-in, four or five local processes are not a fleet, the git comparison does not stop an actor who can also rewrite history or commit a changed criteria file, a serving standby is not health-managed, the sweep has one load level and three repeats; cost shown only as node-seconds
    - _Requirements: 2.4, 5.10, 5.11, 5.12_
  - [ ] 16.2 Add `tests/test_hygiene.py`
    - Every `.py`, `.js`, `.sh`, `.css`, `.html` file is at most 649 lines with a comment in its first 5 lines (JSON policy files exempt); money scan over README, docs, design and evidence for currency signs and the words price, rate, saving. If an existing file fails, stop and ask the owner
    - `/usr/bin/python3 -m unittest tests.test_hygiene -v`
    - _Requirements: 5.10, 8.12, 8.13_
  - [ ] 16.3 Review the whole diff against the baseline commit from 1.1
    - `git diff --stat <baseline>`; confirm no unrelated refactoring, a one-line comment above every created or changed function longer than 3 lines, no pool logic in `skeleton/`, two apps preserved, no new dependency, no push (`git log origin..` is not used; no remote command was run)
    - _Requirements: 8.1, 8.3, 8.4, 8.9, 8.10, 8.11, 8.14_
  - [ ] 16.4 Rewrite the "Kiro in development" section of `KIRO.md`
    - State the first version was written with a different assistant (Claude Code) and this feature was built through Kiro; claim only work with a commit, a spec task or an evidence file
    - _Requirements: 7.21_
  - [ ] 16.5 B10 checks before the final commit
    - `git log --oneline | grep 'kiro: '`; `ls .kiro/steering .kiro/hooks`; `git diff --exit-code .kiro/hooks/proving-ground.json`; `git status --short .kiro/specs KIRO.md` lists only the task-tick changes to `tasks.md` and the new `KIRO.md` text; `git diff --exit-code <kiro: 1 commit> -- .kiro/specs/verified-adaptive-resilience/requirements.md .kiro/specs/verified-adaptive-resilience/.config.kiro` is empty, and `design.md` differs from that commit only inside "Sweep results"
    - _Requirements: 7.6, 7.7_
  - [ ] 16.6 Full regression
    - A1 to A8 and B6, B7 (`/usr/bin/python3 -m unittest tests.test_integrity -v`, `/usr/bin/python3 -m unittest tests.test_standby -v`); `/usr/bin/python3 skeleton/run.py status` shows no OPEN incident
    - _Requirements: 7.13, 8.7, 9.1, 9.2, 9.3, 9.4, 9.5, 9.6, 9.7, 9.11_
  - [ ] 16.7 Append the dated `KIRO.md` entry (task 16)
    - _Requirements: 7.8_
  - [ ] 16.8 Commit locally: `kiro: 16`, staging `README.md`, `KIRO.md`, `tests/test_hygiene.py` and `.kiro/specs/verified-adaptive-resilience/tasks.md`; then `git status --short .kiro/specs KIRO.md` is empty
    - _Requirements: 7.7, 7.9, 7.10_

## Notes

- Property-test sub-tasks are not marked optional with `*`, because Requirements 7.11 to 7.17 say the Test_Suite SHALL contain them. Example and integration tests are likewise required, because the design names them as acceptance evidence.
- Property 21 is built in task 6, Properties 14 and 15 in task 5, Properties 16 and 17 in task 7, Properties 18 to 20 in task 9, because they test code that is created in those tasks.
- Tasks 10, 11 and 15 are owner checkpoints and stop for the owner. Sub-task 13.7 also stops for the owner's reviewer.
- Task 1 commits the four spec files as `kiro: 1`, so the pre-registration and this plan are frozen in git before any code exists. Tick changes to `tasks.md` after that commit are expected and are staged by name in later commits. Task 8 checks the pre-registration hash against that commit.
- The steering files and the Development_Hook come right after the baseline (task 2), so the hook runs while the code is written. The `kiro_run.sh` edit (14.1) comes before the run in task 15.
- Sub-task 9.8 makes an extra commit (`kiro: 9.8`) so that the `git_head` written into the raw sweep files contains the sweep tooling.
- `design.md` is edited only in task 9.11 (Sweep results section). The Pre-registration section is never edited.

## Acceptance-check commands

| Check | Command | Passes when |
|---|---|---|
| A1 | `/usr/bin/python3 -m unittest discover tests` | exit 0, `OK`, at least 11 tests |
| A2 | `/usr/bin/python3 skeleton/selftest.py` | exit 0, every line PASS |
| A3 | `/usr/bin/python3 skeleton/run.py pool propose apps/pool/policies/naive.json --label check-naive`, then `git diff --exit-code apps/pool/policy.json` | verdict FAIL, scenario A below 95%, B passing, policy restored |
| A4 | `/usr/bin/python3 skeleton/run.py pool propose apps/pool/policies/cap.json --label check-cap`, then `git diff --exit-code apps/pool/policy.json` | verdict FAIL, A passing, B below 95%, policy restored |
| A5 | `/usr/bin/python3 -m unittest tests.test_standby.PolicyFiles` (before task 3: `cd apps/pool && /usr/bin/python3 -c "import glob,json,pool;print([f for f in glob.glob('policies/*.json')+glob.glob('examples/*.json') if pool.policy_problem(json.load(open(f)))])"` prints `[]`) | OK |
| A6 | `/usr/bin/python3 skeleton/build_site.py --check` | exit 0, `viewer data matches evidence` |
| A7 | `./demo.sh > state/after-demo.txt`, then `diff <(grep VERDICT state/baseline-demo.txt) <(grep VERDICT state/after-demo.txt)`, then `/usr/bin/python3 apps/pool/pool_log_check.py --fields evidence/pool-naive.jsonl evidence/demo-naive.jsonl` (also cap, never-remove; the `--fields` step applies from task 6) | no diff, field sets equal |
| A8 | `cd apps/pool && /usr/bin/python3 pool_log_check.py` | exit 0, one line per run, legacy logs reported |
| B1 | `/usr/bin/python3 apps/pool/sweep.py run`, then `ls evidence/standby-sweep-v1-*.jsonl \| wc -l` | 24 files |
| B2 | `/usr/bin/python3 apps/pool/sweep.py table` | reproducible or not printed per metric |
| B3 | `cd apps/pool && /usr/bin/python3 pool_log_check.py`, and `grep -rniE '[$£€]\|\bprice\b\|\bsaving' docs README.md .kiro/specs evidence/standby-sweep-*` | checker exit 0, grep finds nothing |
| B4 | `sweep.py table` H5 line, mechanism sentences in `design.md` | difference at most 1.0 s reported consistent, otherwise inconsistent |
| B5 | `/usr/bin/python3 skeleton/run.py pool propose apps/pool/examples/standby-prepared.json --label check-standby` | one verdict, restore line on FAIL, node-seconds in check detail |
| B6 | `/usr/bin/python3 -m unittest tests.test_integrity -v`, then `git status --short apps/pool/requirements.json` | OK, file unchanged |
| B7 | `/usr/bin/python3 -m unittest tests.test_standby -v` | Properties pass with at least 1,000 cases each |
| B8 | Owner runs `/usr/bin/python3 -m http.server 8790 --directory docs`, opens a standby run, 375 px check | fifth node, counter, comparison card; scrollWidth at most 375 |
| B9 | `KIRO_CLI=/Users/christopher/dev/labs/hackathon-spikes/proving-ground-spike/tools/kiro-cli-3.2.1/kiro-cli skeleton/kiro_run.sh pool`; bad path: `KIRO_CLI=/nope skeleton/kiro_run.sh pool` | one verdict; bad path exits non-zero naming the path, `git diff apps/pool/policy.json` empty |
| B10 | `git log --oneline \| grep 'kiro: '`, `ls .kiro/steering .kiro/hooks`, `git diff --exit-code .kiro/hooks/proving-ground.json`, `git status --short .kiro/specs KIRO.md` | commits, files present, clean |

## Requirement coverage

Each row lists requirement criteria and the task ids that cover them. "All" means every task through its close-out and the Conventions section.

| Criteria | Tasks |
|---|---|
| 1.1, 1.2, 1.3 | 3 |
| 1.4, 1.5, 1.6, 1.7, 1.8 | 3, 5 |
| 1.9, 1.10, 1.11, 1.12 | 3, 5 |
| 1.13, 1.14 | 5 |
| 1.15 | 3, 5 |
| 1.16 | 3 |
| 2.1, 2.2 | 5 |
| 2.3 | 4 |
| 2.4 | 4, 13, 16 |
| 2.5 | 8 |
| 2.6 | 4, 5 |
| 2.7 | 5 |
| 2.8 | 4 |
| 2.9, 2.10, 2.11, 2.12 | 3, 5, 9 |
| 2.13 | 5 |
| 2.14, 2.15, 2.16 | 5 |
| 2.17 | 5, 9 |
| 3.1, 3.2 | 1, 8, 9 |
| 3.3, 3.4, 3.5, 3.7 | 9 |
| 3.6, 3.9, 3.10, 3.11 | 9 |
| 3.8 | 9, 10 |
| 3.12, 3.13 | 1, 8, 9 |
| 4.1, 4.3 | 11 |
| 4.2 | 7, 11, 12 |
| 4.4 | 11 |
| 4.5, 4.6 | 12 |
| 4.7 | 7, 12 |
| 4.8, 4.9, 4.10 | 5 |
| 4.11 | 9, 10 |
| 4.12 | 11, 15 |
| 4.13 | 11, 12 |
| 5.1, 5.2, 5.3 | 7 |
| 5.4, 5.5 | 7 |
| 5.6, 5.7 | 7, 12 |
| 5.8, 5.9 | 7, 12 |
| 5.10 | 9, 13, 16 |
| 5.11, 5.12 | 16 |
| 5.13 | 11, 12 |
| 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7 | 13 |
| 6.8, 6.9 | 3, 6, 13 |
| 6.10 | 9, 13 |
| 6.11 | 6, 13 |
| 6.12 | 6, 13 |
| 7.1, 7.2, 7.22 | 2 |
| 7.3, 7.4, 7.5 | 2 |
| 7.6 | 2, 14, 16 |
| 7.7 | 1, 8, 16 |
| 7.8, 7.9, 7.10 | All (close-out of every task) |
| 7.11, 7.12, 7.13, 7.14, 7.15, 7.16, 7.17 | 3 |
| 7.18 | 14, 15 |
| 7.19 | 15 |
| 7.20 | 14 |
| 7.21 | 16 |
| 8.1, 8.2 | 3, 16 |
| 8.3 | 4, 5, 16 |
| 8.4 | 16 |
| 8.5 | 9, 13 |
| 8.6 | 7, 11 |
| 8.7 | 1, 12, 15, 16 |
| 8.8 | All (Conventions C5) |
| 8.9 | 7, 9, 16 |
| 8.10 | 6, 7, 13, 14 |
| 8.11, 8.12, 8.13, 8.14 | 3, 16 |
| 8.15 | 10, 13, 15 |
| 8.16 | 11 |
| 9.1, 9.2, 9.5, 9.6 | 1, 2 and every task that lists A1, A2, A5, A6 |
| 9.3, 9.4 | 1, 4, 5, 7, 11, 12, 13, 16 |
| 9.7 | 1, 4, 5, 6, 13, 16 |
| 9.8, 9.9 | All (Conventions C2, C3) |
| 9.10 | 1, 5, 6 |
| 9.11 | 6 and every later task that lists A8 |

## Task Dependency Graph

```json
{
  "waves": [
    {
      "id": 0,
      "tasks": [
        "1.1"
      ]
    },
    {
      "id": 1,
      "tasks": [
        "1.2"
      ]
    },
    {
      "id": 2,
      "tasks": [
        "1.3"
      ]
    },
    {
      "id": 3,
      "tasks": [
        "1.4"
      ]
    },
    {
      "id": 4,
      "tasks": [
        "1.5"
      ]
    },
    {
      "id": 5,
      "tasks": [
        "1.6"
      ]
    },
    {
      "id": 6,
      "tasks": [
        "2.1"
      ]
    },
    {
      "id": 7,
      "tasks": [
        "2.2"
      ]
    },
    {
      "id": 8,
      "tasks": [
        "2.3"
      ]
    },
    {
      "id": 9,
      "tasks": [
        "2.4"
      ]
    },
    {
      "id": 10,
      "tasks": [
        "2.5"
      ]
    },
    {
      "id": 11,
      "tasks": [
        "2.6"
      ]
    },
    {
      "id": 12,
      "tasks": [
        "3.1"
      ]
    },
    {
      "id": 13,
      "tasks": [
        "3.2"
      ]
    },
    {
      "id": 14,
      "tasks": [
        "3.3"
      ]
    },
    {
      "id": 15,
      "tasks": [
        "3.4"
      ]
    },
    {
      "id": 16,
      "tasks": [
        "3.5"
      ]
    },
    {
      "id": 17,
      "tasks": [
        "3.6"
      ]
    },
    {
      "id": 18,
      "tasks": [
        "3.7"
      ]
    },
    {
      "id": 19,
      "tasks": [
        "3.8"
      ]
    },
    {
      "id": 20,
      "tasks": [
        "3.9"
      ]
    },
    {
      "id": 21,
      "tasks": [
        "3.10"
      ]
    },
    {
      "id": 22,
      "tasks": [
        "3.11"
      ]
    },
    {
      "id": 23,
      "tasks": [
        "3.12"
      ]
    },
    {
      "id": 24,
      "tasks": [
        "3.13"
      ]
    },
    {
      "id": 25,
      "tasks": [
        "3.14"
      ]
    },
    {
      "id": 26,
      "tasks": [
        "3.15"
      ]
    },
    {
      "id": 27,
      "tasks": [
        "3.16"
      ]
    },
    {
      "id": 28,
      "tasks": [
        "3.17"
      ]
    },
    {
      "id": 29,
      "tasks": [
        "3.18"
      ]
    },
    {
      "id": 30,
      "tasks": [
        "3.19"
      ]
    },
    {
      "id": 31,
      "tasks": [
        "4.1"
      ]
    },
    {
      "id": 32,
      "tasks": [
        "4.2"
      ]
    },
    {
      "id": 33,
      "tasks": [
        "4.3"
      ]
    },
    {
      "id": 34,
      "tasks": [
        "4.4"
      ]
    },
    {
      "id": 35,
      "tasks": [
        "4.5"
      ]
    },
    {
      "id": 36,
      "tasks": [
        "4.6"
      ]
    },
    {
      "id": 37,
      "tasks": [
        "4.7"
      ]
    },
    {
      "id": 38,
      "tasks": [
        "5.1"
      ]
    },
    {
      "id": 39,
      "tasks": [
        "5.2"
      ]
    },
    {
      "id": 40,
      "tasks": [
        "5.3"
      ]
    },
    {
      "id": 41,
      "tasks": [
        "5.4"
      ]
    },
    {
      "id": 42,
      "tasks": [
        "5.5"
      ]
    },
    {
      "id": 43,
      "tasks": [
        "5.6"
      ]
    },
    {
      "id": 44,
      "tasks": [
        "5.7"
      ]
    },
    {
      "id": 45,
      "tasks": [
        "5.8"
      ]
    },
    {
      "id": 46,
      "tasks": [
        "5.9"
      ]
    },
    {
      "id": 47,
      "tasks": [
        "5.10"
      ]
    },
    {
      "id": 48,
      "tasks": [
        "5.11"
      ]
    },
    {
      "id": 49,
      "tasks": [
        "5.12"
      ]
    },
    {
      "id": 50,
      "tasks": [
        "6.1"
      ]
    },
    {
      "id": 51,
      "tasks": [
        "6.2"
      ]
    },
    {
      "id": 52,
      "tasks": [
        "6.3"
      ]
    },
    {
      "id": 53,
      "tasks": [
        "6.4"
      ]
    },
    {
      "id": 54,
      "tasks": [
        "6.5"
      ]
    },
    {
      "id": 55,
      "tasks": [
        "6.6"
      ]
    },
    {
      "id": 56,
      "tasks": [
        "6.7"
      ]
    },
    {
      "id": 57,
      "tasks": [
        "7.1"
      ]
    },
    {
      "id": 58,
      "tasks": [
        "7.2"
      ]
    },
    {
      "id": 59,
      "tasks": [
        "7.3"
      ]
    },
    {
      "id": 60,
      "tasks": [
        "7.4"
      ]
    },
    {
      "id": 61,
      "tasks": [
        "7.5"
      ]
    },
    {
      "id": 62,
      "tasks": [
        "7.6"
      ]
    },
    {
      "id": 63,
      "tasks": [
        "7.7"
      ]
    },
    {
      "id": 64,
      "tasks": [
        "7.8"
      ]
    },
    {
      "id": 65,
      "tasks": [
        "7.9"
      ]
    },
    {
      "id": 66,
      "tasks": [
        "7.10"
      ]
    },
    {
      "id": 67,
      "tasks": [
        "8.1"
      ]
    },
    {
      "id": 68,
      "tasks": [
        "8.2"
      ]
    },
    {
      "id": 69,
      "tasks": [
        "8.3"
      ]
    },
    {
      "id": 70,
      "tasks": [
        "8.4"
      ]
    },
    {
      "id": 71,
      "tasks": [
        "8.5"
      ]
    },
    {
      "id": 72,
      "tasks": [
        "9.1"
      ]
    },
    {
      "id": 73,
      "tasks": [
        "9.2"
      ]
    },
    {
      "id": 74,
      "tasks": [
        "9.3"
      ]
    },
    {
      "id": 75,
      "tasks": [
        "9.4"
      ]
    },
    {
      "id": 76,
      "tasks": [
        "9.5"
      ]
    },
    {
      "id": 77,
      "tasks": [
        "9.6"
      ]
    },
    {
      "id": 78,
      "tasks": [
        "9.7"
      ]
    },
    {
      "id": 79,
      "tasks": [
        "9.8"
      ]
    },
    {
      "id": 80,
      "tasks": [
        "9.9"
      ]
    },
    {
      "id": 81,
      "tasks": [
        "9.10"
      ]
    },
    {
      "id": 82,
      "tasks": [
        "9.11"
      ]
    },
    {
      "id": 83,
      "tasks": [
        "9.12"
      ]
    },
    {
      "id": 84,
      "tasks": [
        "9.13"
      ]
    },
    {
      "id": 85,
      "tasks": [
        "9.14"
      ]
    },
    {
      "id": 86,
      "tasks": [
        "9.15"
      ]
    },
    {
      "id": 87,
      "tasks": [
        "10.1"
      ]
    },
    {
      "id": 88,
      "tasks": [
        "10.2"
      ]
    },
    {
      "id": 89,
      "tasks": [
        "10.3"
      ]
    },
    {
      "id": 90,
      "tasks": [
        "10.4"
      ]
    },
    {
      "id": 91,
      "tasks": [
        "11.1"
      ]
    },
    {
      "id": 92,
      "tasks": [
        "11.2"
      ]
    },
    {
      "id": 93,
      "tasks": [
        "11.3"
      ]
    },
    {
      "id": 94,
      "tasks": [
        "11.4"
      ]
    },
    {
      "id": 95,
      "tasks": [
        "11.5"
      ]
    },
    {
      "id": 96,
      "tasks": [
        "11.6"
      ]
    },
    {
      "id": 97,
      "tasks": [
        "12.1"
      ]
    },
    {
      "id": 98,
      "tasks": [
        "12.2"
      ]
    },
    {
      "id": 99,
      "tasks": [
        "12.3"
      ]
    },
    {
      "id": 100,
      "tasks": [
        "12.4"
      ]
    },
    {
      "id": 101,
      "tasks": [
        "12.5"
      ]
    },
    {
      "id": 102,
      "tasks": [
        "12.6"
      ]
    },
    {
      "id": 103,
      "tasks": [
        "12.7"
      ]
    },
    {
      "id": 104,
      "tasks": [
        "12.8"
      ]
    },
    {
      "id": 105,
      "tasks": [
        "13.1"
      ]
    },
    {
      "id": 106,
      "tasks": [
        "13.2"
      ]
    },
    {
      "id": 107,
      "tasks": [
        "13.3"
      ]
    },
    {
      "id": 108,
      "tasks": [
        "13.4"
      ]
    },
    {
      "id": 109,
      "tasks": [
        "13.5"
      ]
    },
    {
      "id": 110,
      "tasks": [
        "13.6"
      ]
    },
    {
      "id": 111,
      "tasks": [
        "13.7"
      ]
    },
    {
      "id": 112,
      "tasks": [
        "13.8"
      ]
    },
    {
      "id": 113,
      "tasks": [
        "13.9"
      ]
    },
    {
      "id": 114,
      "tasks": [
        "13.10"
      ]
    },
    {
      "id": 115,
      "tasks": [
        "14.1"
      ]
    },
    {
      "id": 116,
      "tasks": [
        "14.2"
      ]
    },
    {
      "id": 117,
      "tasks": [
        "14.3"
      ]
    },
    {
      "id": 118,
      "tasks": [
        "14.4"
      ]
    },
    {
      "id": 119,
      "tasks": [
        "15.1"
      ]
    },
    {
      "id": 120,
      "tasks": [
        "15.2"
      ]
    },
    {
      "id": 121,
      "tasks": [
        "15.3"
      ]
    },
    {
      "id": 122,
      "tasks": [
        "15.4"
      ]
    },
    {
      "id": 123,
      "tasks": [
        "15.5"
      ]
    },
    {
      "id": 124,
      "tasks": [
        "16.1"
      ]
    },
    {
      "id": 125,
      "tasks": [
        "16.2"
      ]
    },
    {
      "id": 126,
      "tasks": [
        "16.3"
      ]
    },
    {
      "id": 127,
      "tasks": [
        "16.4"
      ]
    },
    {
      "id": 128,
      "tasks": [
        "16.5"
      ]
    },
    {
      "id": 129,
      "tasks": [
        "16.6"
      ]
    },
    {
      "id": 130,
      "tasks": [
        "16.7"
      ]
    },
    {
      "id": 131,
      "tasks": [
        "16.8"
      ]
    }
  ]
}
```
