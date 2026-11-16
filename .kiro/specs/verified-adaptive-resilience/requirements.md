# Requirements Document

## Introduction

Agent Proving Ground: Verified Adaptive Resilience extends the Recovery Proving Ground (Skeleton Crew foundation: one harness in `skeleton/`, two applications in `apps/pool/` and `apps/orders/`). It tests, against real injected failure on local processes, whether a recovery approach can:

1. anticipate disruption from a leading signal,
2. contain a cascading failure,
3. prepare temporary recovery capacity in time,
4. repair,
5. have its recovery verified independently, and
6. keep extra infrastructure minimal.

The centrepiece is a real local experiment on the four-node pool. It compares three standby-capacity strategies and today's behaviour:

- `always_on`: a fifth node is warm from the start.
- `reactive`: the fifth node starts only after a node has been removed.
- `prepared`: the fifth node starts on a leading signal before capacity is lost, and stops after a calm period.
- `none`: no fifth node (today's behaviour).

Cost is measured in node-seconds of standby processes, taken from real start and stop times written to the evidence log. No money figure, price, rate or hypothetical saving appears anywhere in this feature.

This phase produces requirements only. Nothing is implemented, and no locked criteria, evidence or viewer data are changed.

### How the groups map

The user's groups R1 to R7 are Requirements 1 to 7 below. Requirement 8 holds the project constraints. Requirement 9 holds the regression and acceptance checks. The traceability table at the end maps the acceptance codes A1 to A8 and B1 to B10 to acceptance criteria. A1 to A7 are the existing green baseline and are preserved exactly. A8 is the new pool log check. The user's approved decisions are recorded in the Decisions section before the traceability table.

### Baseline observed before writing (2026-11-16, Python 3.9.6, macOS, clean git tree, incident state ESCALATED, not OPEN)

| Check | Command | Result |
|---|---|---|
| Unit and property tests | `/usr/bin/python3 -m unittest discover tests` | `Ran 11 tests ... OK` |
| Control run | `/usr/bin/python3 skeleton/selftest.py` | Every line PASS, `11 of 11` |
| Viewer data | `/usr/bin/python3 skeleton/build_site.py --check` | All six runs `ok`, `viewer data matches evidence` |
| Port 8815 | `lsof -nP -iTCP:8815 -sTCP:LISTEN` | No listener, so the port is free |

No baseline check failed. The naive, cap and never-remove verdicts (A3, A4, A7) were not re-run for this document. The figures quoted below come from `HANDOVER.md` (re-run 2026-11-16) and the recorded runs: naive FAIL on A at 23.6%, cap FAIL on B at 65.8%, never-remove FAIL on B at 50.0%.

### Findings from inspecting the repository that shape these requirements

- `core.record()` stamps each evidence line with a `ts` of one-second resolution. The 0.1 s cost tolerance therefore needs a separate scenario-relative time field of at least 0.01 s resolution on process start and stop lines.
- The pool manager already observes, every 0.25 s tick, each node's health result and waiting-line length (`/stats`). The existing `tick` line records both. Both are available for the leading signal without new instrumentation.
- `pool.policy_problem()` demands exactly four keys, and `POLICY.md` says the same. A standby setting changes the accepted shape, so old files must stay valid.
- `core.verify()` records `restore.verified` as true when the writable file hash matches the snapshot and `after_restore()` does not return False. The pool's `after_restore()` returns nothing, so for the pool "verified" means only a file hash match.
- The locked-file fingerprints and the writable-file snapshots are stored in `state/incident.json` and `state/snapshot/`. An actor outside the gate can edit both. The fingerprint also covers `.kiro/` as a whole, so spec, steering and hook files must not change while an incident is OPEN.
- `.gitignore` excludes `state/`, `HANDOVER.md`, `evidence/selftest-*` and `evidence/demo-*`. New sweep logs that must be committed need names outside those patterns.
- `skeleton/build_site.py --check` already contains pool-shaped checks (`tick`, `scenario_end`). Decision 5 places the new cost and availability recomputation in a separate pool-side command in `apps/pool/`, and leaves `build_site.py --check` unchanged.
- `demo.sh` exits 0 even when a verdict changes, so its printed verdicts must be read.

## Glossary

- **Harness**: The shared code in `skeleton/` (`core.py`, `gate.py`, `run.py`, `selftest.py`, `build_site.py`, `kiro_run.sh`) that opens incidents, gates actions, verifies, restores and records evidence.
- **Pool**: The four core nodes `n1` to `n4` on ports 8811 to 8814 behind a round-robin balancer, under test in `apps/pool/`.
- **Pool_Manager**: The part of `apps/pool/pool.py` that checks health every tick (0.25 s) and applies the recovery policy.
- **Core_Node**: One of `n1` to `n4`.
- **Standby_Node**: The optional fifth node process `n5` on port 8815.
- **Warm_Up**: A fixed period after the Standby_Node process starts during which its health check and its work endpoint fail. It is a stand-in, like the 100 ms work sleep, for real start-up cost.
- **Serving**: In rotation of the balancer and receiving requests. A node is Serving only after joining rotation.
- **Standby_Strategy**: One of `none`, `always_on`, `reactive`, `prepared`, set by the `standby` setting of the policy file.
- **Leading_Signal**: A condition computed by the Standby_Decider from per-tick health results and per-tick waiting-line lengths, which indicates capacity may be lost soon.
- **Calm_Period**: A run of consecutive ticks with no Leading_Signal and all four Core_Nodes in service. Its length is stated in `design.md`.
- **Standby_Decider**: The pure function that decides when the Standby_Node starts, joins rotation and stops. It takes the settings, the observation history and the standby state as inputs, and reads no clock and no process.
- **Standby_Node_Seconds**: The sum over all Standby_Node processes in a run of (process stop time minus process start time), from the evidence lines. Warm_Up counts. Core nodes do not count.
- **Scenario**: A run definition with a fault, load, health-check kind and durations. Existing Scenarios are A and B in `apps/pool/requirements.json`.
- **Degrading_Scenario**: A new Scenario in which a node slows for a period before it dies, so a Leading_Signal exists before capacity is lost.
- **False_Alarm_Scenario**: A new Scenario in which a Leading_Signal appears but no node is lost.
- **Sweep**: The exploratory run of every Standby_Strategy against every new Scenario, three repeats each, before any pass or fail threshold exists. A Sweep opens no incident and produces no verdict.
- **Sweep_Runner**: The command that performs a Sweep and writes raw results.
- **Evidence_Log**: The append-only JSON-lines record (`state/evidence.jsonl`, archived in `evidence/`).
- **Locked_Criteria**: Acceptance thresholds that nothing under test may edit: `apps/pool/requirements.json`, `apps/orders/expected.json`, and any new locked file added by this feature.
- **Verifier**: The `core.verify()` path that fingerprints locked files, runs `app.check()`, records the verdict and restores on FAIL.
- **Gate**: `skeleton/gate.py`, which authorizes tool calls while an incident is OPEN.
- **Restore_Record**: The `restore` evidence line written after a FAIL.
- **Viewer**: The static replay page in `docs/` (`index.html`, `viewer.css`, `viewer.js`) reading `docs/data/`.
- **Site_Checker**: `skeleton/build_site.py --check`. It keeps its existing checks unchanged and gains no pool cost or availability logic.
- **Pool_Log_Checker**: The separate command in `apps/pool/` that recomputes Standby_Node_Seconds from every published pool log, and availability from every published pool log whose `tick` lines carry the per-tick fields `done_f` and `ok_f`. Older logs without those fields are reported as "legacy, not rechecked". It is run on its own, is listed in `demo.sh` and in the acceptance checks, and is not called through any hook, plugin or callback framework.
- **Sweep_Policy**: The recovery policy under which the Sweep runs: the Kiro-proposed removal policy with `confirm_with_request` true, `max_out` 2, `strikes` 2 and `readmit_passes` 2.
- **Standby_Readiness**: The condition that lets a Standby_Node join rotation: `readmit_passes` consecutive passing health checks after Warm_Up and, where `design.md` states a health check alone cannot prove correct answers, one correct real work request.
- **Unverified_Standby_Node**: A Standby_Node that has not met Standby_Readiness.
- **Reviewer_Width_Check**: A manual check of the Viewer at 375 CSS pixels, made by the user's reviewer in a browser and reported as evidence.
- **Test_Suite**: The tests run by `/usr/bin/python3 -m unittest discover tests`.
- **Development_Steering**: Steering files in `.kiro/steering/` for building this product (product, technology, structure). They are distinct from `rules-of-engagement.md`.
- **Development_Hook**: A Kiro hook in `.kiro/hooks/` that supports development, distinct from `proving-ground.json`.
- **Task_Log**: `KIRO.md`.

## Requirements

### Requirement 1: Proactive failure containment

**User Story:** As a pool operator, I want precisely defined, checkable rules for when standby capacity starts, joins and stops, so that proactive containment can be tested as properties instead of argued.

#### Acceptance Criteria

1. THE Standby_Decider SHALL compute the Leading_Signal for a tick only from the per-node health results and per-node waiting-line lengths observed in that tick and in earlier ticks of the same run, and SHALL produce the same Leading_Signal value for identical inputs on every evaluation.
2. THE Standby_Decider SHALL be a pure function of the settings, the observation history and the standby state, with no access to a clock, a process or a network, and SHALL return exactly one decision per tick from the set {no action, raise signal, start, join rotation, stop}.
3. THE `design.md` document SHALL state the Leading_Signal definition, the Calm_Period length in ticks, and the Standby_Readiness rule, each with numeric values (thresholds, window sizes in ticks, and the `readmit_passes` value), before the Sweep runs.
4. WHERE the Standby_Strategy is `prepared`, WHEN the Leading_Signal is raised and no Standby_Node exists, THE Pool_Manager SHALL start one Standby_Node within the same tick.
5. WHERE the Standby_Strategy is `reactive`, WHEN the Pool_Manager removes a Core_Node and no Standby_Node exists, THE Pool_Manager SHALL start one Standby_Node within the same tick.
6. WHERE the Standby_Strategy is `always_on`, THE Pool_Manager SHALL start one Standby_Node before the baseline traffic period begins and SHALL keep the Standby_Node running until the run ends.
7. WHERE the Standby_Strategy is `none`, THE Pool_Manager SHALL start zero Standby_Nodes during the entire run.
8. WHILE one Standby_Node process exists, THE Pool_Manager SHALL start no further Standby_Node, so that the count of Standby_Node processes is at most 1 at every tick.
9. WHILE a Standby_Node is an Unverified_Standby_Node, THE Pool_Manager SHALL keep the Standby_Node out of rotation and SHALL send it 0 user requests, so that no user traffic is routed to an Unverified_Standby_Node. The single manager probe request that verifies the Standby_Node under criterion 15 is not user traffic and is not counted as a user request.
10. WHEN a Standby_Node meets Standby_Readiness, THE Pool_Manager SHALL place the Standby_Node in rotation within the same tick. A failed health check SHALL reset the consecutive-pass count to 0. THE Standby_Node SHALL reuse `readmit_passes` as its health-check count only if `design.md` states that the meaning matches (consecutive passing health checks after Warm_Up).
11. WHERE the Standby_Strategy is `prepared` or `reactive`, WHEN a Calm_Period has elapsed while a Standby_Node exists, THE Pool_Manager SHALL stop the Standby_Node within the same tick.
12. WHEN the Pool_Manager stops a Standby_Node, THE Pool_Manager SHALL remove the Standby_Node from rotation in an earlier tick than, or the same tick as but before, process termination, and SHALL send it 0 requests after removal.
13. WHEN the Standby_Decider raises the signal, or the Pool_Manager starts a Standby_Node, places it in rotation, or stops it, THE Pool_Manager SHALL write one evidence line for that decision carrying the tick time and a reason that names the triggering condition.
14. IF a Standby_Node process fails to start, THEN THE Pool_Manager SHALL write an evidence line carrying the tick time and a reason indicating start failure, SHALL leave the Standby_Node out of rotation, and SHALL keep the existing Core_Nodes in rotation unchanged.
15. IF a health check alone cannot prove that the Standby_Node serves correct answers, THEN THE Pool_Manager SHALL also send one manager probe request (not user traffic) to the Standby_Node and SHALL require a correct answer to it before the Standby_Node joins rotation, and THE `design.md` document SHALL state which readiness rule was chosen (health checks only, or health checks plus one correct work request) and why.
16. THE Calm_Period stop of criterion 11 SHALL apply identically to `reactive` and `prepared` (confirmed, Decision 2).

### Requirement 2: Real standby experiment

**User Story:** As a researcher, I want a real local experiment that measures all standby strategies on the same scenarios, so that differences in availability, exposure and cost come from running processes.

#### Acceptance Criteria

1. WHEN the Pool starts a run that uses the Standby_Node, THE Pool SHALL start the Standby_Node as a real operating-system process listening on port 8815.
2. IF a run needs the Standby_Node and port 8815 is already in use, THEN THE Pool_Manager SHALL abort the run before any traffic starts, SHALL start no node process for that run, SHALL exit with a non-zero status, and SHALL report an error that names port 8815 as occupied.
3. WHILE the Warm_Up of a Standby_Node has not elapsed, THE Standby_Node SHALL answer both its health check and its work endpoint with a failure status.
4. THE Warm_Up SHALL be labelled as a stand-in for real start-up cost in the node's source comment, in `design.md`, in the README and in the Viewer.
5. THE `design.md` document SHALL state the Warm_Up duration in seconds before the Sweep runs.
6. THE Pool SHALL provide the Degrading_Scenario, in which a Core_Node's real service time increases for a stated period of between 1 and 60 seconds before the node stops answering work.
7. THE Pool SHALL provide the False_Alarm_Scenario, in which the Leading_Signal appears and no Core_Node is lost for the full duration of the run.
8. THE Pool SHALL run each fault as a real change to a running node process, so that no outcome is scripted.
9. FOR each Standby_Strategy (`none`, `always_on`, `reactive`, `prepared`) and each new Scenario, THE Sweep_Runner SHALL record the percentage of requests answered correctly during the fault, in the range 0.0 to 100.0, using the same definition as `ok_pct_during_fault` today.
10. FOR each Standby_Strategy and each new Scenario, THE Sweep_Runner SHALL record the seconds during which fewer than four nodes are Serving, computed from the `tick` lines, as a value of 0.0 or more.
11. FOR each Standby_Strategy and each new Scenario, THE Sweep_Runner SHALL record the time in seconds from the fault to the first tick at which the Standby_Node is Serving, or SHALL record that the Standby_Node never served.
12. FOR each Standby_Strategy and each new Scenario, THE Sweep_Runner SHALL record Standby_Node_Seconds, computed from the recorded process start and stop times, as 0.0 when no Standby_Node process was started.
13. WHEN a run ends or fails, THE Pool_Manager SHALL terminate every node process it started, including the Standby_Node, within 10 seconds, and no listener SHALL remain on ports 8811 to 8815 after that.
14. THE Pool_Manager SHALL write `standby_start` and `standby_stop` evidence lines, each with a scenario-relative time field of at least 0.01 s resolution, so that Standby_Node_Seconds can be recomputed to within 0.1 s.
15. WHEN a Standby_Node process is still running at the end of a run, THE Pool_Manager SHALL write the `standby_stop` line before the run summary line, so that the cost interval is closed.
16. IF a Standby_Node process exits or fails to start during a run, THEN THE Pool_Manager SHALL write a `standby_stop` line for it and SHALL keep the evidence recorded so far.
17. THE Sweep_Runner SHALL run every Sweep run under the Sweep_Policy, so that standby is tested on top of good containment, and THE `design.md` document SHALL state the Sweep_Policy values before the Sweep runs.

### Requirement 3: Validate before locking

**User Story:** As a researcher, I want to validate the experiment before any threshold is locked, so that thresholds come from measured behaviour and the strategies are not tuned until a preferred one wins.

#### Acceptance Criteria

1. THE `design.md` document SHALL state, before the Sweep runs, the hypothesis and every Scenario parameter, including the Warm_Up duration in seconds, the Leading_Signal definition (the observable quantity and the value at which it counts as present) and the Calm_Period duration in seconds.
2. THE `design.md` document SHALL state, before the Sweep runs, a numeric tolerance for each metric (in that metric's unit), inside which two measured values count as tied when ordering strategies.
3. WHEN the Sweep starts, THE Sweep_Runner SHALL run every Standby_Strategy against every new Scenario exactly three times, giving 3 runs per Standby_Strategy and Scenario pair.
4. WHEN a run finishes, THE Sweep_Runner SHALL write its raw result as a separate file under `evidence/`, with a file name that matches neither `evidence/selftest-*` nor `evidence/demo-*`, and with a file name that is unique to the Standby_Strategy, Scenario and repeat number.
5. WHEN the Sweep_Runner writes a raw result, THE Sweep_Runner SHALL label that result as exploratory and SHALL leave its verdict field and its incident field empty.
6. WHEN the Sweep has finished, THE `design.md` document SHALL contain a summary table with one row for every combination of strategy, Scenario and metric, showing the values of all three repeats.
7. WHEN a Scenario parameter changes after the Sweep has started, THE `design.md` document SHALL record the parameter name, its old value, its new value and the reason for the change, and THE Sweep_Runner SHALL keep all raw results written before the change on disk without modification or deletion.
8. WHEN the Sweep has finished AND the strategies do not show the same ordering on a metric in all 3 of 3 repeats, with ties judged by the tolerances from criterion 2, THE Sweep report SHALL state for that metric that the strategies do not differ reproducibly, AND THE work SHALL stop and ask the user before any further step.
9. IF the strategies do not differ reproducibly on a metric, THEN THE work SHALL NOT change any strategy parameter or Scenario parameter in order to alter the ordering of strategies on that metric.
10. THE `design.md` document SHALL explain the mechanism behind each measured difference between strategies in exactly one sentence per difference, in the style of the existing "two survivors overload above 50% load" explanation (a cause stated with a quantity).
11. WHEN the Sweep has finished, THE `design.md` document SHALL state the measured `reactive` shortfall, the sum of the stated Warm_Up duration and the measured detection delay (in seconds), and the absolute difference between them. THE `design.md` document SHALL report the measured value as consistent with the sum only if that difference is within the tolerance stated under criterion 2, and otherwise as inconsistent.
12. THE `design.md` document SHALL describe each of `always_on`, `reactive`, `prepared` and `none` concretely: when the fifth process starts, when it may serve, when it stops, and what each run measures.
13. THE `design.md` document SHALL state the hypothesis, every Scenario parameter, the Warm_Up length, the Leading_Signal definition, the Calm_Period and the tie tolerances before any Sweep runs.

### Requirement 4: Locked criteria and verdicts

**User Story:** As a project owner, I want the new thresholds locked and judged by the existing harness, so that a policy's standby settings pass or fail by criteria the policy cannot edit.

#### Acceptance Criteria

1. WHEN the Sweep reports a reproducible ordering and the owner sets thresholds in chat from the Sweep measurements, THE Harness SHALL judge each policy that has a `standby` setting against the locked file `apps/pool/standby_requirements.json`, which contains a minimum availability percentage (0.00 to 100.00, two decimal places) and a maximum Standby_Node_Seconds budget (integer from 0 to 86,400,000), both set to the values the owner set.
2. THE new Scenarios C and D and their thresholds SHALL live in `apps/pool/standby_requirements.json` (Decision 17) and SHALL NOT be added to `apps/pool/requirements.json`, and THE Harness SHALL use `apps/pool/standby_requirements.json` only for policies with a `standby` setting, so that the PASS or FAIL verdict of each of naive, cap, never-remove and the Kiro-proposed policy on the existing Scenarios is unchanged. THE `design.md` document SHALL state this unchanged-verdict result for each of those four policies.
3. THE Harness SHALL NOT create or edit `apps/pool/standby_requirements.json` before the owner has set its thresholds after the Sweep, and no default threshold and no 95% floor SHALL apply to Scenario C or D.
4. IF a change to `apps/pool/requirements.json`, `apps/orders/expected.json` or the new locked file has no approval given in chat, THEN THE Harness SHALL NOT make the change and SHALL leave the file byte-identical to its prior content.
5. WHEN a standby verdict is run, THE Verifier SHALL open an incident, fingerprint the locked files, run the new Scenarios, and record exactly one verdict of PASS or FAIL in the evidence file.
6. IF a standby verdict is FAIL, THEN THE Verifier SHALL restore the policy file to its pre-run content, and the restored file SHALL match the fingerprint taken before the run.
7. IF a locked file fingerprint differs after the run from before the run, THEN THE Verifier SHALL record FAIL, restore the policy file, and record that a locked file changed.
8. WHERE a policy file has no `standby` setting, THE Pool_Manager SHALL treat the Standby_Strategy as `none` and SHALL produce the same scaling decisions and the same existing-Scenario verdicts as before this feature.
9. THE `pool.policy_problem()` function SHALL return None for every file in `apps/pool/policies/` and `apps/pool/examples/`.
10. IF a policy's `standby` value is anything other than `none`, `always_on`, `reactive` or `prepared` (case-sensitive), THEN THE `pool.policy_problem()` function SHALL return a non-None problem description naming the `standby` setting.
11. IF the Sweep reports no reproducible ordering, THEN THE work SHALL NOT create the locked file and SHALL report the absence of an ordering to the user in chat.
12. THE Locked_Criteria SHALL stay independent of Kiro: Kiro MAY propose policy settings, and Kiro SHALL NOT propose thresholds and SHALL NOT edit any locked criteria file.
13. THE owner's thresholds in `apps/pool/standby_requirements.json` SHALL be committed and frozen before any standby verdict run, and no threshold SHALL change after freezing except through a logged change that the owner approves in chat (Decision 18).

### Requirement 5: Stronger verification, rollback and cost

**User Story:** As an auditor, I want the lock, the rollback record and the cost to resist forgery and to say exactly what was checked, so that a PASS or FAIL can be trusted.

#### Acceptance Criteria

1. WHEN the Verifier judges an incident, THE Verifier SHALL compare the byte content of each locked criteria file (`apps/pool/requirements.json`, `apps/orders/expected.json` and any new locked criteria file) with its content in the last git commit (HEAD), in addition to the fingerprints stored in `state/`. THE git comparison SHALL cover only those locked criteria files, so that normal uncommitted edits to other files do not fail a verdict. THE existing fingerprint lock SHALL continue to cover every other fingerprinted file.
2. IF a locked criteria file differs from its content in the last git commit, THEN THE Verifier SHALL record a failed check that names the file and SHALL return the verdict FAIL, regardless of whether the fingerprints stored in `state/` match.
3. IF any integrity check cannot be performed (git is not installed or unreadable, the directory is not a git repository, the repository has no commits, a locked file is missing or not tracked in the last commit, or a stored hash cannot be read), THEN THE Verifier SHALL record a failed check that states why the check could not be performed and SHALL return the verdict FAIL.
4. THE Test_Suite SHALL include a forgery test that runs in a temporary directory holding a minimal git repository, with the skeleton files and app files that the Verifier needs committed in it, and with the `ROOT`, `STATE`, `EVIDENCE`, `INCIDENT`, `SNAPSHOT` and `ARCHIVE` values of `skeleton/core.py` pointed at that directory. THE forgery test SHALL edit the copy of `apps/pool/requirements.json` in that directory, SHALL rewrite the stored hash of that copy in the directory's `state/`, and SHALL confirm that the Verifier returns the verdict FAIL and a failed check naming `apps/pool/requirements.json`.
5. THE forgery test SHALL NOT edit `apps/pool/requirements.json`, any other real locked criteria file, or any real file under `state/`, even temporarily, and SHALL confirm that the bytes of the real `apps/pool/requirements.json` are identical before and after the test, whether the test passes, fails or raises an error.
6. WHEN the Verifier restores a failed proposal for the pool, THE Restore_Record SHALL list each item re-checked with its result (matched or not matched), including at least the policy file hash against its snapshot and the absence of listeners on ports 8811 to 8815.
7. WHEN the Verifier restores a failed proposal, THE Restore_Record SHALL list each item that was not re-checked, with one entry per item.
8. WHEN the Verifier finishes a Scenario, THE Verifier SHALL record Standby_Node_Seconds for that Scenario, in seconds with at least one decimal place, in both the Evidence_Log and the verdict output.
9. IF Standby_Node_Seconds for a Scenario exceed the locked budget, THEN THE Verifier SHALL record a failed check that shows the measured value and the budget in the same unit and SHALL return the verdict FAIL.
10. THE evidence, verdicts, Viewer, `README.md` and `design.md` SHALL contain no money figure, price, rate or hypothetical saving, and SHALL show cost only as measured Standby_Node_Seconds.
11. THE `README.md` honest limits SHALL state that the Warm_Up is a stand-in and that four or five local processes are not a fleet.
12. THE `README.md` honest limits SHALL state that the git comparison does not stop an actor who can also rewrite git history or commit a changed criteria file.
13. WHEN the user approves a change to a locked criteria file, THE work SHALL commit that change before the next verdict is run.

### Requirement 6: Viewer

**User Story:** As a reviewer, I want the viewer to show the fifth node, the running cost and the strategy comparison from the evidence, so that I can see the result without trusting hand-written numbers.

#### Acceptance Criteria

1. WHEN the replay reaches an evidence line that changes the Standby_Node state, THE Viewer SHALL draw the Standby_Node on the infrastructure map from that evidence line, labelled with exactly one Warm_Up state from: not started, warming, serving, stopped, taken from that evidence line.
2. WHILE a replay is playing, THE Viewer SHALL show a Standby_Node_Seconds counter in seconds with one decimal place, whose value is taken from the evidence lines up to the current replay position and never decreases.
3. WHEN a new Scenario is selected, THE Viewer SHALL show a comparison of exactly four strategies, with each displayed number (including Standby_Node_Seconds and the percentage of requests answered correctly during the fault) computed in the page from evidence lines and not read from a hand-written value.
4. THE Viewer SHALL display the page label "Replay of real recorded runs" and SHALL label the Warm_Up as a stand-in in text visible on the same screen as the Standby_Node.
5. THE Viewer SHALL show standby cost only as measured Standby_Node_Seconds and SHALL show no money figure, price, rate or hypothetical saving.
6. THE Viewer SHALL use plain HTML, CSS and JavaScript with no external library and SHALL make no network request except to files under its own `docs/data/` directory.
7. WHEN the Viewer is displayed at a width of 375 CSS pixels, THE Viewer SHALL fit without horizontal scrolling, so that the document scroll width is no greater than 375 CSS pixels. A Reviewer_Width_Check reported as evidence SHALL satisfy this criterion, and no browser-automation dependency SHALL be added.
8. WHEN the Pool_Log_Checker runs, THE Pool_Log_Checker SHALL recompute Standby_Node_Seconds from the `standby_start` and `standby_stop` lines of each published pool log, and IF the recomputed value differs from the recorded total by more than 0.1 s, THEN THE Pool_Log_Checker SHALL fail, report the run name, the recomputed value and the recorded value, and exit with a non-zero status.
9. WHEN the Pool_Log_Checker runs, THE Pool_Log_Checker SHALL check the percentage of requests answered correctly during the fault only for a published pool log whose `tick` lines carry the exact per-tick fields `done_f` and `ok_f`. For such a log, THE Pool_Log_Checker SHALL recompute the percentage from those fields, and IF the result differs from the recorded `ok_pct_during_fault` by more than 0.1 percentage points, THEN THE Pool_Log_Checker SHALL fail, report the run name, the recomputed value and the recorded value, and exit with a non-zero status. For a published pool log whose `tick` lines lack `done_f` or `ok_f`, THE Pool_Log_Checker SHALL report that run as "legacy, not rechecked", SHALL NOT count it as a failure, and SHALL NOT re-record or modify the log.
10. WHEN a run is published to `docs/data/`, THE Harness SHALL copy it from `evidence/` byte for byte and SHALL list it in `docs/data/runs.json` with no hand edit, using the existing `build_site.py` command for existing runs and the pool-side command `sweep.py publish` in `apps/pool/` for sweep logs. WHERE a standby verdict run is published, one data-only caption line in `skeleton/build_site.py` is allowed, and that line SHALL contain no pool logic.
11. WHEN all published runs match their evidence, THE Site_Checker SHALL keep all existing checks unchanged, SHALL print `viewer data matches evidence`, and SHALL exit with status 0.
12. IF a published log of a run that uses the Standby_Node has no `standby_start` line, a `standby_start` line without a matching `standby_stop` line, or no `tick` lines during the fault (legacy logs are still checked for these line types), THEN THE Pool_Log_Checker SHALL fail, report the run name and the missing line type, and exit with a non-zero status.

### Requirement 7: Evidence of Kiro-led development

**User Story:** As a hackathon entrant, I want visible evidence that Kiro led this development, so that judges can verify specs, steering, hooks, tests and dated entries.

#### Acceptance Criteria

1. THE repository SHALL contain Development_Steering files covering product, technology and structure, with one file per topic, under `.kiro/steering/`, each non-empty.
2. THE Development_Steering SHALL state that `rules-of-engagement.md` applies only while an incident is OPEN, and SHALL contain no instruction that conflicts with it.
3. THE repository SHALL contain at least one Development_Hook in a file other than `.kiro/hooks/proving-ground.json`, that file SHALL be valid JSON, and the hook SHALL match Python files (`*.py`). THE Development_Hook SHALL be created through Kiro's own hook feature, in the file name, trigger name and format that the Kiro IDE itself writes, and SHALL NOT be written by hand from an assumed file name or trigger name.
4. WHEN a Python file (`*.py`) is saved, THE Development_Hook SHALL run `/usr/bin/python3 -m unittest discover tests` from the repository root. THE task evidence SHALL show that the Development_Hook actually fired at least once, for example by including the test output that the hook produced.
5. WHEN the Development_Hook runs, THE Development_Hook SHALL start zero pool processes and open zero incidents.
6. THE work SHALL leave `.kiro/hooks/proving-ground.json` byte-for-byte identical to its content at the start of the work, as shown by an empty `git diff` for that file.
7. THE spec files `.config.kiro`, `requirements.md`, `design.md` and `tasks.md` SHALL be committed under `.kiro/specs/verified-adaptive-resilience/`, and `git status` SHALL show no uncommitted changes to them at the end of the work.
8. WHEN a task is completed, THE Task_Log SHALL receive one appended entry containing the date in YYYY-MM-DD format, the task identifier, a description of what was done, the unittest output, and any problems encountered, or the text "none" if there were none.
9. WHEN a task is completed, THE work SHALL create one local git commit whose message starts with `kiro: ` followed by the task identifier.
10. IF a git commit for a completed task fails, THEN THE work SHALL report the failure, SHALL keep the task's file changes in the working tree, and SHALL NOT mark the task as completed.
11. THE Test_Suite SHALL contain property tests derived from the Requirement 1 rules.
12. THE property tests SHALL generate cases with `random.Random` seeded with a fixed integer constant, and SHALL import only modules from the Python standard library.
13. FOR EACH property test of the Standby_Decider, THE Test_Suite SHALL run at least 1,000 generated cases.
14. THE property tests SHALL check that, in every generated case, the Standby_Decider has at most one Standby_Node requested and not yet in rotation at any time.
15. THE property tests SHALL check that, in every generated case, a Standby_Node enters rotation only after its health checks have passed.
16. THE property tests SHALL check that, in every generated case, the `none` strategy starts zero Standby_Nodes.
17. THE property tests SHALL check that, in every generated case, the `prepared` strategy starts a Standby_Node only after the Leading_Signal has been raised, and starts zero before it.
18. WHEN `KIRO_CLI=<path> skeleton/kiro_run.sh pool` is run, THE Harness SHALL allow Kiro to propose `standby` settings in `apps/pool/policy.json`. The vetted binary is `/Users/christopher/dev/labs/hackathon-spikes/proving-ground-spike/tools/kiro-cli-3.2.1/kiro-cli`, passed as `KIRO_CLI`, and the user signs in when this task is reached. A minimal prompt edit in `skeleton/kiro_run.sh` that mentions `standby` is allowed, and, together with the `KIRO_CLI` guard of criterion 20, SHALL be the only change to that file.
19. WHEN the Kiro run in criterion 18 finishes, THE Harness SHALL record exactly one verdict, either PASS or FAIL, in the evidence output.
20. IF the path in `KIRO_CLI` does not exist or is not executable, THEN THE `KIRO_CLI` guard, a small check at the top of `skeleton/kiro_run.sh` that runs before anything is copied, SHALL fail closed: THE Harness SHALL exit with a non-zero status, SHALL display an error message naming the invalid path, and SHALL leave `apps/pool/policy.json` unchanged.
21. THE Task_Log SHALL state that the first version was written with a different assistant and that this feature was built through Kiro, and SHALL NOT claim Kiro work that has no corresponding commit, spec task or evidence file in the repository.
22. THE Development_Steering files SHALL have the inclusion mode manual, so that no Development_Steering file is included automatically in a session.

### Requirement 8: Project constraints

**User Story:** As the project owner, I want hard constraints on dependencies, network, data integrity and structure, so that the feature stays safe, small and consistent with the Skeleton Crew foundation.

#### Acceptance Criteria

1. THE work SHALL use only modules from the Python 3.9 standard library, SHALL be executed with `/usr/bin/python3`, and SHALL add zero third-party dependencies.
2. IF a property-testing library appears necessary, THEN THE work SHALL stop, make no change that installs or imports the library, and ask the user before adding it.
3. THE work SHALL open zero network connections to any address other than 127.0.0.1.
4. THE work SHALL use zero cloud services, SHALL incur zero monetary spending, and SHALL perform zero publishing operations and zero `git push` or other remote git operations.
5. THE work SHALL NOT hand-edit any file under `evidence/` or `docs/data/`; those files SHALL change only by re-recording through the project commands and then running `/usr/bin/python3 skeleton/build_site.py` or, for sweep logs, `sweep.py publish` in `apps/pool/`.
6. IF a change to `apps/pool/requirements.json` or `apps/orders/expected.json` is needed, THEN THE work SHALL leave the file unchanged until the user gives explicit approval in chat for that change.
7. WHEN the work finishes any task, THE work SHALL leave zero incidents in the OPEN state, SHALL use only the `assess` or `propose` commands of `skeleton/run.py`, and SHALL invoke `break` only from within `skeleton/kiro_run.sh`.
8. IF the Gate refuses an edit, THEN THE work SHALL run `/usr/bin/python3 skeleton/run.py status`, SHALL report the output to the user, and SHALL NOT retry the refused edit by another route.
9. THE work SHALL keep exactly two applications, located in `apps/pool/` and `apps/orders/`, both running on the same `skeleton/` directory, with no second copy of `skeleton/`.
10. THE work SHALL put all pool-specific cost and availability logic in `apps/pool/` (the Pool_Log_Checker), SHALL add no pool logic to `skeleton/`, and SHALL add no general callback, plugin or per-app hook framework. THE Harness SHALL publish sweep logs only through the pool-side `sweep.py publish` command in `apps/pool/` (criterion 6.10). THE only permitted changes under `skeleton/` for standby are: the minimal prompt edit in `skeleton/kiro_run.sh` that mentions `standby` and the `KIRO_CLI` guard at the top of that file (criteria 7.18 and 7.20), and one data-only caption line in `skeleton/build_site.py` for a standby verdict run (criterion 6.10).
11. THE work SHALL limit each diff to lines needed for the requested change and SHALL include zero unrelated refactoring.
12. THE work SHALL keep every created or changed code file at 649 lines or fewer.
13. THE work SHALL place a comment in the first 5 lines of every created or changed file stating the file's purpose, except JSON policy files (such as files in `apps/pool/policies/` and `apps/pool/policy.json`), which are exempt because JSON has no comment syntax.
14. THE work SHALL place a one-line comment stating what the function does and why immediately above or inside the first line of every created or changed function longer than 3 lines.
15. WHERE the repository does not state how to decide a matter, THE work SHALL ask the user before proceeding and SHALL NOT guess.
16. WHERE a change would alter stored data, locked criteria, cost or security behavior, THE work SHALL ask the user and receive a reply in chat before making the change.

### Requirement 9: Regression and acceptance preservation

**User Story:** As the project owner, I want every existing behaviour and recorded result preserved, so that adding the standby experiment breaks nothing already proven.

#### Acceptance Criteria

1. WHEN `/usr/bin/python3 -m unittest discover tests` is run after a task, THE Test_Suite SHALL exit with code 0, print OK, and report at least 11 tests run with 0 failures and 0 errors (A1).
2. WHEN `/usr/bin/python3 skeleton/selftest.py` is run after a task, THE Harness SHALL exit with code 0 and print PASS on every result line, with 0 lines reporting FAIL (A2).
3. WHEN `/usr/bin/python3 skeleton/run.py pool propose apps/pool/policies/naive.json --label check-naive` is run, THE Verifier SHALL record an overall verdict of FAIL, with scenario A below 95% and scenario B passing, and THE Harness SHALL restore `apps/pool/policy.json` to content byte-identical to its content before the run (A3). THE Harness SHALL print the measured scenario A percentage for information only. As an optional sanity band, the printed value is expected between 20 and 28 (the observed range of 23.3 to 24.1 across the recorded naive scenario A results 24.1, 23.3, 23.6 and 23.6, plus a margin), and a value outside the band SHALL NOT change the verdict.
4. WHEN `/usr/bin/python3 skeleton/run.py pool propose apps/pool/policies/cap.json --label check-cap` is run, THE Verifier SHALL record an overall verdict of FAIL, with scenario A passing and scenario B below 95%, and THE Harness SHALL restore `apps/pool/policy.json` to content byte-identical to its content before the run (A4). THE Harness SHALL print the measured scenario B percentage for information only. As an optional sanity band, the printed value is expected between 62 and 70 (the recorded cap scenario B result of 65.8 plus a margin), and a value outside the band SHALL NOT change the verdict.
5. WHEN `pool.policy_problem` is applied to each file in `apps/pool/policies/` and `apps/pool/examples/`, THE function SHALL return None for every file (A5).
6. WHEN `/usr/bin/python3 skeleton/build_site.py --check` is run after a task, THE Site_Checker SHALL exit with code 0 and print `viewer data matches evidence` (A6).
7. WHEN `./demo.sh` is run, THE Harness SHALL print verdicts identical, line for line, to the verdicts printed before this feature, and the verifier of that output SHALL compare the printed verdicts rather than the exit code, because `demo.sh` exits 0 whatever the verdicts are (A7).
8. IF any check in this requirement fails, THEN THE work SHALL report the failing command and its full output to the user, SHALL make at most 3 fix attempts, with each attempt followed by a re-run of the failing check, and SHALL report any check still failing, with its command and output, to the user after the third attempt.
9. WHEN a task is reported, THE report SHALL contain exactly the headings Task, Result, Evidence, Changed and Not done, in that order.
10. WHEN a recovery policy file has no `standby` setting, THE Harness SHALL write tick lines and scenario summary lines whose set of field names is identical to the set written before this feature, with no field added, removed or renamed.
11. WHEN the Pool_Log_Checker is run as its own command from `apps/pool/` over the published pool logs, THE Pool_Log_Checker SHALL exit with code 0 when Standby_Node_Seconds matches the recorded value, and availability matches the recorded value for every non-legacy log, within the tolerances of criteria 6.8 and 6.9, SHALL print one line per run (a legacy log prints "legacy, not rechecked" for availability), and SHALL be listed in `demo.sh` and in the acceptance checks (A8).


## Decisions

All former open questions are resolved by the user's approved decisions below. Each is a record, and the criteria cited carry the testable wording.

1. **Sweep policy (Resolved).** The Sweep runs on the Kiro-proposed removal policy (`confirm_with_request` true, `max_out` 2, `strikes` 2, `readmit_passes` 2), so standby is tested on top of good containment. See 2.17.
2. **Calm rule (Resolved, confirmed).** The same Calm_Period stop applies to `reactive` and `prepared`. See 1.11 and 1.16.
3. **Standby join (Resolved).** `readmit_passes` is reused only if its meaning matches (consecutive passing health checks after Warm_Up). No traffic reaches an Unverified_Standby_Node. If a health check alone cannot prove correct answers, one correct real work request is also required. `design.md` states which was chosen and why. See 1.9, 1.10 and 1.15.
4. **Money (Resolved).** None. Illustrative_Cost, the old 5.10 and the old 6.5 are removed. Cost is shown only as measured node-seconds. See 5.10 and 6.5.
5. **Recomputation location (Resolved).** A small pool-side Pool_Log_Checker in `apps/pool/`, run as its own command, listed in `demo.sh` and the acceptance checks (A8). No general callback, plugin or per-app hook framework, and no pool logic in `skeleton/`. `build_site.py --check` keeps its existing checks and still prints `viewer data matches evidence`. See 6.8, 6.9, 6.11, 6.12, 8.10 and 9.11.
6. **Uncommitted locked-file edits (Resolved).** An approved change to locked criteria is committed before the next verdict. See 5.13.
7. **Git unreadable (Resolved).** Fail closed for any integrity check that cannot be performed. See 5.3.
8. **Kiro command line (Resolved).** The vetted 3.2.1 binary is `/Users/christopher/dev/labs/hackathon-spikes/proving-ground-spike/tools/kiro-cli-3.2.1/kiro-cli`, passed as `KIRO_CLI`. The user signs in when criteria 7.18 to 7.20 are reached.
9. **`kiro_run.sh` prompt (Resolved).** A minimal prompt edit mentioning `standby` is allowed. See 7.18 and 8.10.
10. **Viewer width check (Resolved).** A manual check at 375 CSS pixels by the user's reviewer, reported as evidence, satisfies 6.7. No new dependency.

11. **Verdict-based naive and cap checks (Resolved).** A3 and A4 judge verdicts, with the measured percentage printed for information and an optional sanity band. See 9.3 and 9.4.
12. **Availability recheck scope (Resolved).** Only logs with the per-tick fields `done_f` and `ok_f` get the 0.1-point availability check. Older logs are reported as "legacy, not rechecked". See 6.9, 6.12 and 9.11.
13. **Publishing sweep logs (Resolved).** `sweep.py publish` in `apps/pool/` publishes sweep logs, and one data-only caption line in `skeleton/build_site.py` is allowed. See 6.10 and 8.10.
14. **`KIRO_CLI` guard (Resolved).** A fail-closed guard at the top of `skeleton/kiro_run.sh`, before anything is copied, is allowed in addition to the prompt edit. See 7.18, 7.20 and 8.10.
15. **Development hook and steering (Resolved).** The hook is created through Kiro's hook feature and shown to fire once. Development steering is manual inclusion. JSON policy files are exempt from the header comment. See 7.3, 7.4, 7.22 and 8.13.
16. **Manager probe (Resolved).** The single manager probe request is not user traffic. See 1.9 and 1.15.
17. **Location of new Scenarios and thresholds (Resolved, owner).** The new Scenarios C and D and their thresholds live in a separate locked file, `apps/pool/standby_requirements.json`, used only by policies with a `standby` setting. Existing verdict behaviour for naive, cap, never-remove and Kiro-proposed policies is unchanged. See 4.1, 4.2 and 4.3.
18. **Threshold setting and freezing (Resolved, owner).** The owner sets the thresholds after the exploratory Sweep from its measurements. They are committed and frozen before any standby verdict run, with no change after freezing except through a logged change the owner approves. There is no default threshold and no 95% floor for Scenario C or D. See 4.1, 4.3 and 4.13.
19. **Implementation mode (Resolved, owner).** Implementation runs in Supervised mode.

20. **Forgery test isolation (Resolved, owner).** The forgery test runs in a temporary git repository with core's paths pointed at it, and never edits a real locked file or real `state/` file, even temporarily. It checks that the real `apps/pool/requirements.json` bytes are unchanged. See 5.4 and 5.5.

Other recorded corrections: 6.1 has no timing bound. The git comparison in 5.1 covers only the locked criteria files. The development hook matches `*.py` (7.3, 7.4). Kiro never proposes thresholds or edits a locked criteria file (4.12).

## Traceability

| Code | Meaning | Acceptance criteria |
|---|---|---|
| A1 | Unit and property tests OK, at least 11 | 9.1 |
| A2 | Selftest every line PASS | 9.2 |
| A3 | Naive FAIL (A below 95%, B passing), restored, percentage printed | 9.3 |
| A4 | Cap FAIL (A passing, B below 95%), restored, percentage printed | 9.4 |
| A5 | Old policies still valid | 4.8, 4.9, 9.5 |
| A6 | Site check passes, existing checks unchanged | 6.11, 9.6 |
| A7 | `demo.sh` same verdicts, unchanged field sets | 9.7, 9.10 |
| A8 | Pool_Log_Checker recomputes node-seconds and availability (legacy logs reported, not rechecked), listed in `demo.sh` | 6.8, 6.9, 6.12, 8.10, 9.11 |
| B1 | Real sweep under the Sweep_Policy, 4 strategies, at least 2 scenarios, 3 repeats, summary in `design.md` | 2.6, 2.7, 2.17, 3.1, 3.3, 3.4, 3.6, 3.12, 3.13 |
| B2 | Reproducible ordering in 3 of 3, or report and stop | 3.8, 3.9, 4.11 |
| B3 | Node-seconds recompute within 0.1 s, no money figure | 2.12, 2.14, 2.15, 2.16, 5.10, 6.5, 6.8, 6.12 |
| B4 | Every difference explained, reactive loss checked against warm-up | 3.10, 3.11 |
| B5 | Locked verdicts, restore, restore record content | 4.1, 4.5, 4.6, 4.7, 4.12, 5.6, 5.7, 5.8, 5.9, 5.13 |
| B6 | Forgery test in a temporary git repository, real locked file unchanged | 5.1, 5.2, 5.3, 5.4, 5.5 |
| B7 | Seeded property tests, at least 1,000 cases each | 1.9, 1.10, 1.15, 7.11 to 7.17 |
| B8 | Viewer renders fifth node, cost counter, comparison, no horizontal scroll at 375 px (reviewer check) | 6.1, 6.2, 6.3, 6.5, 6.7 |
| B9 | Kiro proposes standby settings, verdict recorded, `KIRO_CLI` guard fails closed | 7.18, 7.19, 7.20, 8.10 |
| B10 | Spec, steering (manual), hook created by Kiro and shown firing, committed, dated log entries, `kiro:` commits | 7.1 to 7.10, 7.21, 7.22 |
