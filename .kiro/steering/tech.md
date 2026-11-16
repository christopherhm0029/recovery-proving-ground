---
inclusion: manual
---
# Technology and working rules

This file applies to DEVELOPING this product. `.kiro/steering/rules-of-engagement.md` applies only while an incident is OPEN (`state/incident.json`), and it wins there. No instruction in this file may conflict with it.

## Stack

- Python 3.9, standard library only, run with `/usr/bin/python3`. No new dependency.
- Property tests are seeded random tests (fixed `random.Random` seed), at least 1,000 cases each.
- No network beyond `127.0.0.1`. No cloud, no spending, no `git push`, no remote.

## Never do

- Hand-edit `evidence/*.jsonl` or `docs/data/*`. Regenerate them with the project commands.
- Edit `apps/pool/requirements.json`, `apps/orders/expected.json` or `apps/pool/standby_requirements.json` without the owner's approval in chat.
- Leave an incident OPEN. `/usr/bin/python3 skeleton/run.py status` must show none OPEN after every task.
- Use `break` outside `skeleton/kiro_run.sh`. Use only `assess` or `propose` of `skeleton/run.py`.
- Retry by another route if the Gate refuses an edit: run `/usr/bin/python3 skeleton/run.py status`, report the output and tell the owner.

## Code style

- Each code file is under 650 lines.
- A purpose comment in the first 5 lines of every created or changed file (JSON policy files exempt).
- A one-line comment (what and why) above every non-trivial function.
- Comment only non-obvious reasons.

## Acceptance commands (from tasks.md)

- A1: `/usr/bin/python3 -m unittest discover tests`
- A2: `/usr/bin/python3 skeleton/selftest.py`
- A3: `/usr/bin/python3 skeleton/run.py pool propose apps/pool/policies/naive.json --label check-naive`, then `git diff --exit-code apps/pool/policy.json`
- A4: the same with `apps/pool/policies/cap.json --label check-cap`
- A5: `/usr/bin/python3 -m unittest tests.test_standby.PolicyFiles`
- A6: `/usr/bin/python3 skeleton/build_site.py --check`
- A7: `./demo.sh > state/after-demo.txt`, compare the `VERDICT` lines with `state/baseline-demo.txt`, then the `--fields` check
- A8: `cd apps/pool && /usr/bin/python3 pool_log_check.py`

## Task close-out and mode

- Supervised mode: the owner approves each task before the next starts.
- Every task ends with a dated `KIRO.md` entry, then one local commit `kiro: <task id>`, naming files explicitly (never `git add -A`).
