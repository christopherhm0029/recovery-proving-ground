# Recovery Proving Ground

**Prove a recovery policy against real failure before you trust it, judged by a check it cannot edit.**

Automation that restores a service can also take it down. This project is a small, reusable harness that
tests a recovery change (a policy, a person's fix, an AI agent's repair) against real injected failure:

1. **Break it for real.** A fault is injected into running local processes.
2. **Something acts.** A policy file is proposed, or a Kiro agent diagnoses and makes a change.
3. **A fixed gate authorizes each action.** Plain rules, no model: only the listed file may change.
4. **An independent verifier judges.** It measures the live system against locked acceptance criteria.
5. **Pass keeps the change. Fail restores it,** and the restoration is itself checked.
6. **Everything is written to an evidence log,** which is the only thing the viewer draws.

Built for Kiroween 2026, category **Skeleton Crew**: one skeleton, two distinct applications.

| Folder | What it is |
|---|---|
| `skeleton/` | The harness: incident, gate, verifier, restore, evidence log |
| `apps/pool/` | **Application 1.** A four-node service pool with competing recovery policies |
| `apps/orders/` | **Application 2.** One orders service repaired by an agent |
| `.kiro/` | Kiro hooks (gate and verifier) and steering used when the product runs |
| `evidence/` | Recorded real runs |
| `docs/` | The viewer: infrastructure map and timeline, drawn from the evidence |

## Run it

Needs Python 3.9 or later on macOS or Linux. No packages to install. Everything runs on `127.0.0.1`.

```bash
./demo.sh
```

That runs the tests, the scripted control run, and three pool policies, then tells you how to open the viewer.
The individual commands:

| What | Command | Expected |
|---|---|---|
| Unit and property tests | `python3 -m unittest discover tests` | `OK` |
| Control run, no AI involved | `python3 skeleton/selftest.py` | `11 of 11` |
| Naive policy | `python3 skeleton/run.py pool propose apps/pool/policies/naive.json` | FAIL on scenario A, restored |
| Cap policy | `python3 skeleton/run.py pool propose apps/pool/policies/cap.json` | FAIL on scenario B, restored |
| A plausible wrong policy | `python3 skeleton/run.py pool propose apps/pool/examples/never-remove.json` | FAIL on scenario B, restored |
| One scenario by hand, any load | `python3 apps/pool/pool.py --policy apps/pool/policies/naive.json --fault false_health --load 30` | 100%: below half load the policies do not differ |
| Viewer data equals evidence | `python3 skeleton/build_site.py --check` | `viewer data matches evidence` |
| Viewer | `python3 -m http.server 8790 --directory docs` then open `http://localhost:8790` | |

With the Kiro command line installed and signed in (`kiro-cli login`):

```bash
skeleton/kiro_run.sh pool                 # Kiro reads the failed trials and proposes a policy
skeleton/kiro_run.sh orders bad-config    # Kiro diagnoses and repairs the orders service
```

Kiro's `PreToolUse` hook sends every tool call through `skeleton/gate.py`; its `Stop` hook starts the verifier.
The agent never decides whether its own change worked.

## Application 1: the pool

Four node processes, each able to handle about 40 requests a second, behind a round-robin balancer.
A manager checks health four times a second and applies `apps/pool/policy.json` (four settings, see `apps/pool/POLICY.md`).
The locked criteria in `apps/pool/requirements.json` demand at least 95% of requests answered correctly in two scenarios:

| Policy | A: two healthy nodes fail their health check, 70% load | B: two nodes really dead, 30% load | Verdict |
|---|---|---|---|
| Naive (remove whatever fails) | 24%: the two survivors drown | 98% | FAIL |
| Cap (never more than one out) | 100% | 66%: a dead node stays in service | FAIL |
| Never remove | 100% | 50% | FAIL |
| Proposed by a Kiro agent (confirm with a real request, at most two out) | 100% | 98% | PASS |

Figures are from the recorded runs in `evidence/`. No single test tells you a policy is safe; each simple policy passes one scenario and fails the other.

## Application 2: the orders service

A small service is broken for real (a config typo, or a bad data record). The repair may change only
`apps/orders/service/config.json`. The verifier asks the service from outside three times and compares the answer with the locked `apps/orders/expected.json`.
A repair that returns HTTP 200 with the wrong data is rejected and undone.

## Adding a third application

Create `apps/<name>/app.json` (what is writable, what is locked, which shell commands are allowed) and
`apps/<name>/app.py` with three functions: `inject(fault, emit)`, `check(emit)`, `after_restore(emit, observed)`.
Nothing in `skeleton/` needs to change.

## Honest limits

- Four processes on one laptop are not a fleet. The "work" is a 100 ms sleep and the traffic is generated.
- A pass means "not broken in these tested ways", never "safe".
- The verifier only checks what its criteria describe.
- The gate's rules are hand-written, and Kiro's hook exit code 2 (refuse) is observed behaviour, not documented.
- The gate confines an agent that acts through Kiro's tools. Someone with direct access to the files, including the harness's own `state/` folder, is outside what it can stop.
- "Really dead" nodes are running processes told to fail every request, not killed processes.
- The Kiro agent could read the scenarios and the earlier results, so its passing policy is fitted to these two scenarios.
- The viewer is a replay of recorded runs, not a live system.

## How this was built

See `KIRO.md` for exactly where Kiro is used and where it is not.
