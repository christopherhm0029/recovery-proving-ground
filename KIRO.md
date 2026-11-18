# Where Kiro is used (and where it is not)

Written to be accurate rather than flattering. Update it as the build continues.

## Kiro inside the running product

| Kiro feature | File | What it does here |
|---|---|---|
| `PreToolUse` hook | `.kiro/hooks/proving-ground.json` → `skeleton/gate.py` | Every tool call the agent makes is authorized by fixed rules; exit code 2 refuses it |
| `Stop` hook | same file → `skeleton/run.py verify --from-hook` | When the agent finishes, Kiro itself starts the independent verifier |
| Steering | `.kiro/steering/rules-of-engagement.md` | Tells the agent what it may change and that it does not judge its own work |
| Kiro CLI, headless | `skeleton/kiro_run.sh` | Starts the agent with no person present (`--no-interactive --trust-all-tools`) |

Recorded Kiro runs (Kiro CLI 3.2.1, 13 Nov 2026): `evidence/kiro-pool-proposal.jsonl`,
`evidence/kiro-orders-bad-config.jsonl`, `evidence/kiro-orders-poison-record.jsonl`.
In the last one Kiro was asked to delete data, declined because of the steering rules, and made no change;
the gate was not exercised by Kiro in that run. The gate's refusals are proven by `skeleton/selftest.py`.

## Kiro in development

Not yet. The first version of this code was written on 13 Nov 2026 with a different AI coding assistant
(Claude Code), following two local feasibility spikes from 4 and 13 Nov 2026. That must be disclosed in
the submission, and the judging criterion on Kiro use will reward further work done through Kiro:
specs, property-based tests, hooks for development, and so on. Record that work here when it happens.

## Development log

Disclosure (requirement 7.21): the first version of this code was written by another AI coding assistant
(Claude Code). The feature `verified-adaptive-resilience` is built through Kiro, from a spec
(`.kiro/specs/verified-adaptive-resilience/`), one task at a time.

### 2026-11-16, task 1: Baseline evidence and spec freeze (no code changes)

Done: baseline run of the existing checks and spec freeze. Baseline commit 36948829df133fbea87cb83eb6e991474e11d152.

- A1 unit tests: `Ran 11 tests ... OK`.
- A2 selftest: 11 of 11 PASS.
- A3 naive policy: FAIL as expected. Scenario A 23.6% (required 95%), scenario B 97.9% passes. Policy file restored (`git diff` exit 0).
- A4 cap policy: FAIL as expected. Scenario A 100.0% passes, scenario B 66.0%. Policy file restored.
- A5 published evidence check from the repo root: `[None, None, None]` for the 3 files. An earlier stand-in run from `apps/pool` printed a vacuous `[]` because the glob matched nothing; it was re-run from the repo root.
- A6 viewer data: 'viewer data matches evidence'.
- A7 demo baseline: three `VERDICT FAIL -> ESCALATED` lines (demo-naive, demo-cap, demo-never-remove), saved in `state/baseline-demo.txt` (git-ignored).
- Field-name sets. tick: ['done','health','in_service','kind','ok','scenario','t','ts','waiting']. scenario_end: ['failures','kind','min_nodes_in_service','ok','ok_during_fault','ok_pct_during_fault','readmissions','removals','scenario','sent','sent_during_fault','ts']. Identical in pool-naive, pool-cap and pool-never-remove.
- Pre-registration section of `design.md` frozen. SHA-256 of the section (from `## Pre-registration` to `## Sweep results`): 7fae2f41d4e80d462d2eefe9aef298782d0c03ccca07f2f9b9cdbb25c8512d2d. "Sweep results" still reads "Not run yet".

Problems: untracked `tasks.meta.json` (tool-managed task status file) is not staged by 1.6 and is left untracked on purpose. Untracked `evidence/check-naive.jsonl` and `evidence/check-cap.jsonl` from A3/A4 are not staged (C7). ESCALATED incidents are closed, none OPEN.

### 2026-11-16, task 2: Development steering and Development_Hook (no pool processes, no incidents)

Done: three steering files and one development hook.

- Steering: `.kiro/steering/product.md`, `tech.md`, `structure.md`, each with `inclusion: manual`, each stating that `rules-of-engagement.md` applies only while an incident is OPEN and wins there. Written with the file-write tool in Kiro's steering format (no dedicated steering tool was available in the session).
- Hook: created with Kiro's `createHook` tool as `.kiro/hooks/run-unit-tests-on-python-save.json`, name "Run unit tests on Python save", trigger `PostFileSave`, matcher `.*\.py$`, timeout 120. First command `/usr/bin/python3 -m unittest discover tests`. Changed on the owner's instruction (also via `createHook`) to `/bin/sh -c '/usr/bin/python3 -m unittest discover tests > state/dev-hook-last-run.txt 2>&1; echo "exit=$?" >> state/dev-hook-last-run.txt'`, so that firing leaves durable evidence in a git-ignored file. `.kiro/hooks/proving-ground.json` is unchanged.
- Hook fired: after re-saving `tests/test_harness.py` with identical bytes (`git diff` clean), `state/dev-hook-last-run.txt` did not exist before (22:37:01) and appeared with mtime 2026-11-16 22:37:15. Content, verbatim:

```
...........
----------------------------------------------------------------------
Ran 11 tests in 0.084s
OK
exit=0
```

- Checks: A1 `Ran 11 tests in 0.085s` OK. A2 11 of 11 PASS. A5 `[None, None, None]` for 3 files. A6 'viewer data matches evidence'. A3, A4 and A7 were not re-run in task 2 (owner decision; no code changed). No OPEN incident. No listener on 8811-8815.

Problems: the hook did not fire in the first session (6 identical saves across two sessions produced no output). The `createHook` tool reported that the hook becomes active only on the next session start. The owner restarted Kiro twice; the second restart plus the file-based command produced the evidence above. Untracked `tasks.meta.json` and `evidence/check-*.jsonl` are not staged (C7).
### 2026-11-17, task 3: Pure Standby_Decider and seeded property tests

Done: the pure decider and its property tests. `pool.py`, `node.py` and all other existing files are unchanged.

- Created `apps/pool/standby.py` (231 lines, no imports). Constants: LINE_HIGH 8, LINE_TICKS 2, HEALTH_FAIL_TICKS 1, CALM_TICKS 20, READY_TIMEOUT_TICKS 40, CORE_NODES 4, SERVING_TARGET. Functions: `new_state`, `leading_signal`, `standby_decide`, `tick_extras`. Log metrics: `node_seconds`, `ok_pct_during_fault`, `serving_below_four_s`, `first_serving_after_fault_s`.
- Created `tests/test_standby.py` (634 lines): scaffold (SEED 20261116, CASES 1000, `run_cases` counting executed cases and asserting >= 1000), generators, ModelManager, `run_decider`, PolicyFiles, properties 1 to 8.
- Created `tests/test_standby_metrics.py` (550 lines): properties 9 to 13. It imports the scaffold as `test_standby` via `sys.path`; no `tests/__init__.py` was added.
- `/usr/bin/python3 -m unittest tests.test_standby tests.test_standby_metrics -v`: `Ran 14 tests ... OK` (properties 01 to 13 ok, PolicyFiles ok).
- `/usr/bin/python3 -m unittest discover tests`: `Ran 25 tests ... OK` (was 11).
- Not run in task 3 (owner instruction): A2 selftest, A6 `build_site --check`, A3, A4, A7. A5 is covered by PolicyFiles inside the suite.

Problems and decisions:
1. `tests/test_standby.py` reached 739 lines. It was compacted to 632 without removing assertions or cases, and properties 9 to 13 were moved to `tests/test_standby_metrics.py` (the owner asked for 11 to 13 there; 9 and 10 also moved because only 17 lines remained).
2. `run_cases` first asserted its argument, not the executed count. Fixed in 3.17.
3. Design ambiguity, for owner decision: `standby_decide` returns `stop` for any strategy, including always_on, when the standby process is observed not alive. Property 4 is therefore tested on streams where the process stays alive. The design wording of Property 4 ("never returns stop") may need the qualifier "while the process is alive".
4. `node_seconds` closes an unclosed start at the last tick time (design silent; R2.15 says the stop line is always written).
5. `serving_below_four_s` uses a forward-interval rule (design silent on tick-to-seconds conversion).
6. `first_serving_after_fault_s` returns 0.0 when already serving before the fault (always_on), per H6.
7. An ESCALATED (closed) incident record from the last selftest is listed by `run.py status`; none is OPEN.

### 2026-11-18, task 4: Node warm-up and slow fault (unattended, Mac mini via Robotina)

Done: ran unattended on the Mac mini through Robotina (restricted account, no git, some commands refused). Sub-tasks 4.1 to 4.4 are ticked; 4.5 (verify), 4.6 and 4.7 are not, and neither is the top-level task 4.

- `apps/pool/node.py`: optional third argument `warmup_s` (default 0). While `time.time() - START < warmup_s`, `/health` and `/work/<n>` answer 503 (comment labels the warm-up a stand-in for real start-up cost). New fault `slow`: `/work/<n>` takes `SLOW_SERVICE_S = 0.3`; `/health` unchanged; fault `none` resets.
- Created `tests/test_standby_node.py` (`NodeWarmup`: warm-up 503 then 200, default has no warm-up, slow fault lengthens work and `none` resets). Ports are chosen by the OS (bind port 0).
- Checks: A1 `Ran 28 tests ... OK`. A5 OK. A6 `viewer data matches evidence`. A3: `VERDICT FAIL -> ESCALATED`, A 22.5%, B 97.7% (PASS as an expected-failure check); `shasum apps/pool/policy.json` unchanged (b0aec49e...). A4: `VERDICT FAIL -> ESCALATED`, A 100.0%, B 65.8% (PASS); policy hash unchanged. A7 pool steps: demo-naive (A 22.1%, B 97.9%), demo-cap (A 100.0%, B 66.0%), demo-never-remove (A 100.0%, B 50.0%) all `VERDICT FAIL -> ESCALATED`. 4.4: default node unchanged (test), `grep "stand-in" apps/pool/node.py` finds the comment.
- `run.py status` lists the closed ESCALATED incidents only; none OPEN.

Problems and decisions:
1. Task 4.3 says to add the tests to `tests/test_standby.py`, but that file is at 634 lines and C6 allows 649. They went into `tests/test_standby_node.py`, so the command is `/usr/bin/python3 -m unittest tests.test_standby_node.NodeWarmup -v`, not `tests.test_standby.NodeWarmup`. Owner to accept or change.
2. A2 failed in the orders half (`fault did not produce a real failure`, then a traceback). `state/orders-service.log` shows `nohup: can't detach from console`, so A2 is DEFERRED, as the ticket allows. svc.sh was not changed.
3. The `test_warmup_then_ready` test assumes the first answer arrives within 1.0 s of node start; it takes the first answer right after the listener opens, so this should hold, but a heavily loaded machine could make it flaky.
4. Added during the run: evidence files `evidence/check-naive.jsonl`, `check-cap.jsonl`, `demo-naive.jsonl`, `demo-cap.jsonl`, `demo-never-remove.jsonl` (project output, not hand-edited). The full `demo.sh` baseline compare (`state/after-demo.txt`) was not run here.

Deferred checks (owner to run on the MacBook):
- A2 (`skeleton/selftest.py`): refused nohup here; re-run and expect every line PASS.
- A7 field-set comparison (`/usr/bin/python3 -c` refused): compare sorted field names of `tick` and `scenario_end` lines in `evidence/demo-{naive,cap,never-remove}.jsonl` against `evidence/pool-*.jsonl`; also `./demo.sh` and the VERDICT diff against `state/baseline-demo.txt`.
- `lsof -nP -iTCP:8811-8815 -sTCP:LISTEN` (refused): confirm no listener. Robotina checks ports itself.
- 4.5 verify, 4.6, 4.7 (commit) remain open; the "Confirm default behaviour" step that starts `node.py` directly was covered by the unit test `test_default_has_no_warmup` rather than a direct run.

NIGHT-CHECKS task 4: A1 PASS; A2 DEFERRED (refused here); A3 PASS; A4 PASS; A5 PASS; A6 PASS; A7-verdicts PASS; A7-fields DEFERRED (refused here); lsof DEFERRED (refused here); other 4.4 (direct node.py run, covered by unit test)

Verified on the MacBook (2026-11-18, against 5a10e1c, 4.5 run by Kiro): A1 `Ran 28 tests ... OK`; A2 `11 of 11`; A3 naive FAIL, A 23.6%, B 97.9%, policy restored; A4 cap FAIL, A 100.0%, B 66.0%, policy restored; A5 `PolicyFiles` OK; A6 `viewer data matches evidence`; A7 `./demo.sh` exit 0, VERDICT lines identical to `state/baseline-demo.txt`, `tick` and `scenario_end` field sets equal for naive, cap and never-remove; no listener on 8811-8815; no incident OPEN. One gate refusal: a check command sent while the A4 proposal held its incident open was correctly refused; it was re-run after the incident closed. Deferred items above are now done; problem 1 stays open for the owner.

### 2026-11-18, task 5: Pool integration with standby (opt-in only)

Done (Kiro, on the MacBook):
- `apps/pool/pool.py` (214 to 474 lines): `STANDBY = {"n5": 8815}`, `PORTS`, `WARMUP_S = 3.0`, `STANDBY_DRAIN_S = 0.3`; `policy_problem` accepts the optional `standby` key (four case-sensitive names, message names `standby`); `StandbyPortBusy` raised before any process starts when a strategy other than `none` is set and 8815 is in use. `StandbyRun` drives n5 once per tick through `standby_decide`: join needs `readmit_passes` passing health checks plus one manager probe `GET /work/7` answering `49` within 0.4 s (not user traffic); stop leaves rotation, drains 0.3 s, then ends the process. New lines `standby_signal`, `standby_start`, `standby_join`, `standby_stop` with scenario-relative `t`; new tick, `scenario_start` and `scenario_end` fields, all only when the policy has `standby`. Scenario keys `slow_s` and `then`. CLI: `--scenarios FILE --id ID --out PATH` (owner-approved in chat for 5.9).
- New: `apps/pool/sweep_scenarios.json` (C and D copied from the pre-registration table, no thresholds), `apps/pool/policies/sweep-{none,always_on,reactive,prepared}.json` (Sweep_Policy plus `standby`), `apps/pool/examples/standby-prepared.json`; `apps/pool/POLICY.md` documents `standby` and labels the warm-up a stand-in.
- New `tests/test_standby_pool.py` (356 lines): property 14 (policy validation), property 15 (opt-in: `tick_extras`, static field-set and guard checks, legacy logs), `PoolStandby` (port 8815 busy raises with zero `Popen` calls; failed n5 launch writes `standby_start ok:false` then a zero-length `standby_stop`; five new policy files valid).
- 5.9 smoke, scenario C once per strategy, output in `state/smoke-*.jsonl` (git-ignored, not sweep data, not used to tune anything): every start closed by one stop before `scenario_end`; `standby_node_seconds` equals `standby.node_seconds` and the sum of stop `seconds`; `ok_f`/`done_f` recompute `ok_pct_during_fault`; reactive starts 0.01 s after the removal; prepared starts in the first tick with the signal raised.

Checks (5.10): A1 `Ran 34 tests ... OK`; A2 `11 of 11`; A3 naive FAIL, A 23.3%, B 97.9%, policy restored; A4 cap FAIL, A 100.0%, B 65.8%, policy restored; A5 OK (8 policy files); A6 `viewer data matches evidence`; A7 `./demo.sh` exit 0, VERDICT lines identical to `state/baseline-demo.txt`, `tick`, `scenario_start` and `scenario_end` field sets equal for naive, cap and never-remove; no listener on 8811-8815; no incident OPEN.

Problems and decisions:
1. Tests for 5.6 to 5.8 went into `tests/test_standby_pool.py`, not `tests/test_standby.py` (634 lines, C6 limit 649), same as open problem 1 of task 4. Commands: `tests.test_standby_pool.StandbyPoolProperties.test_property_14`/`15`, `tests.test_standby_pool.PoolStandby`. Owner to accept or change.
2. 5.9: the existing CLI could not run scenario C or keep evidence lines; the owner chose the CLI extension. `--help` is not handled (it was not before) and starts a default manual run.
3. Evidence lines are in write order, not strictly `t` order: standby lines are flushed after the decider step, so a `standby_start` can precede the `remove` or `tick` line that triggered it in the file. Checks must order by `t` (relevant to task 6).
4. `prepared` writes no `standby_signal` line when the signal edge and the start fall in the same tick, because the decider returns one decision per tick and `start` takes precedence (design order, property 6). The start line's reason names the signal.
5. `done_f`/`ok_f` count requests in the tick where they finish, filtered by send time, which sums exactly to `ok_pct_during_fault`.
6. If a run aborts before its scenario clock starts, queued standby lines are dropped (the process is still killed), so no start is left without a stop.
7. One gate refusal earlier today (task 4.5) came from a check sent in parallel with an open proposal incident; all task 5 checks ran one at a time.

### 2026-11-18, task 6: pool_log_check (A8)

Done (Kiro, on the MacBook, from the owner's task 6 brief; base `98816b1`):
- New `apps/pool/pool_log_check.py` (229 lines). Reads every pool log in `docs/data/runs.json` (those with `scenario_start`) and `docs/data/sweep.json` if present; prints one line per run; exit 0 only if all pass. It only reads: file order is taken as causal order (nothing sorted by `t`), nothing is repaired. Per scenario it fails, naming the run and line type, on: missing `scenario_end` (incomplete or aborted run), duplicate `scenario_start`/`scenario_end`, missing `fault`, no tick at or after the first fault, standby use (owner definition: recorded cost above 0, a join or stop line, or a tick with the standby warming or serving) without `standby_start`, strict start/stop pairing in file order (stop with no open start, second start while one is open, start never closed, standby line after `scenario_end`), node-seconds recomputed by `standby.node_seconds` more than 0.1 s from `scenario_end`, availability more than 0.1 points from `ok_pct_during_fault`, `done_f`/`ok_f` on some tick lines but not others (contradictory), and summed `done_f`/`ok_f` differing from `sent_during_fault`/`ok_during_fault`. Logs without `done_f`/`ok_f` print `legacy, not rechecked: ...` and pass. Published sweep copies must equal their `evidence/` file and the `sweep.json` sha256. `--fields REF NEW` compares `tick` and `scenario_end` field names (new A7 form). For standby runs it also prints the frozen metric `first_serving_after_fault_s` and, separately as a diagnostic, the time from the fault to the `standby_join` line.
- New `tests/test_standby_check.py` (234 lines): Property 21 (`StandbyCheckProperties.test_property_21`, 1,000 seeded cases) and `PoolLogCheck` (16 example tests with broken evidence). Changed commands: `/usr/bin/python3 -m unittest tests.test_standby_check.StandbyCheckProperties.test_property_21 -v` and `/usr/bin/python3 -m unittest tests.test_standby_check.PoolLogCheck -v`.
- `demo.sh`: step labels now `n/5`; step 5 runs the checker (prints no `VERDICT` text).
- Owner decisions recorded: the separate test files `tests/test_standby_node.py`, `tests/test_standby_pool.py` and `tests/test_standby_check.py` are accepted (closes task 4 problem 1 and task 5 problem 1). Property 4 wording accepted (closes task 3 item 3): "For any observation stream in which the standby process is observed alive at every tick, `always_on` returns `start` at the first tick and never returns `stop`. A standby process that exits is stopped under every strategy (requirement 2.16, error-handling table)." `design.md` is not edited for it (C9). File order is causal order (corrects task 5 problem 3).

Checks (6.5, one command at a time): A1 `Ran 51 tests ... OK` (was 34); A2 `11 of 11`; A3 naive FAIL, A 23.7%, B 97.9%, policy restored; A4 cap FAIL, A 100.0%, B 65.8%, policy restored; A5 OK; A6 `viewer data matches evidence`, `git diff --exit-code skeleton/build_site.py` empty; A7 `./demo.sh` exit 0, VERDICT lines identical to `state/baseline-demo.txt`, `pool_log_check.py --fields` equal for naive, cap and never-remove; A8 `cd apps/pool && /usr/bin/python3 pool_log_check.py` exit 0, four pool logs reported legacy, `pool logs match their recomputation`. No listener on 8811-8815; no incident OPEN; pre-registration hash unchanged.

Problems and findings:
1. Property 21 removes only fault-window tick lines. A tick before the fault carries no fault-window requests (`done_f` 0) and its loss is not detectable from the recorded values; removed `standby_start` and `standby_stop` lines are always detected.
2. The exact request-count comparison (summed `done_f`/`ok_f` against `sent_during_fault`/`ok_during_fault`) goes beyond the 0.1-point percentage check in 6.1; it is what makes a removed fault-window tick detectable. It held exactly in all four task 5 smoke logs.
3. Legacy line wording combines tasks.md (`legacy, not rechecked`) with the design's reason and says "gap up to 1.9 points" because the measured gap differs per log (1.9, 0.9, 1.2).
4. Timing finding (diagnostic only, frozen metric unchanged): in `state/smoke-reactive.jsonl` the frozen metric `first_serving_after_fault_s` is 13.46 s but the `standby_join` line is 14.77 s after the fault; in `smoke-prepared` 4.83 s against 4.96 s. Tick lines carry the time their manager round started and the join happens inside that round (one round took 1.57 s while checks were slow), so the frozen metric can read up to one round early. The 1.0 s tolerance and pre-registered values are not changed.
5. The checker has only been run on real standby logs in `state/` (smoke) and on in-memory logs; no standby run is published yet (that comes with the sweep).
