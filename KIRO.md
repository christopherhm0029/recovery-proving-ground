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
