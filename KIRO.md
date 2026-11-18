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
