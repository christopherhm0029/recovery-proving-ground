---
inclusion: manual
---
# Repository structure

This file applies to DEVELOPING this product. `.kiro/steering/rules-of-engagement.md` applies only while an incident is OPEN (`state/incident.json`), and it wins there. No instruction in this file may conflict with it.

## Layout

| Folder | Purpose |
|---|---|
| `skeleton/` | Shared harness: incident, gate, verifier, restore, evidence log, site builder. No application-specific logic. |
| `apps/pool/` | Application 1: four-node pool with recovery policies (`pool.py`, `node.py`, `app.py`, `policy.json`, `policies/`, `examples/`, `requirements.json`, `POLICY.md`). |
| `apps/orders/` | Application 2: one orders service repaired by an agent (`app.py`, `service/`, `data/`, `expected.json`, `svc.sh`). |
| `apps/limits/` | Application 3, added after this spec: a rate-limit file judged by a locked rule (`app.py`, `limits.json`, `rule.json`). Nothing in `skeleton/` changed for it. |
| `evidence/` | Recorded real runs. Never hand-edited. |
| `docs/` | The viewer (`index.html`, `viewer.js`, `viewer.css`) and its data in `docs/data/`. |
| `tests/` | Unit and property tests (`tests/test_harness.py` today). |
| `.kiro/` | `specs/` (this feature's spec), `steering/`, `hooks/`. |
| `state/` | Harness working state (incident, snapshots, logs). Not edited by hand. |

## Where new files go (per design.md)

- `apps/pool/standby.py`: the pure standby decider and log metrics.
- `apps/pool/sweep.py`: the exploratory sweep (`run`, `table`, `publish`).
- `apps/pool/pool_log_check.py`: recomputes node-seconds and availability from published logs.
- `apps/pool/standby_requirements.json`: locked thresholds, created only after the owner sets them.
- `tests/test_standby.py` (and `tests/test_integrity.py`): tests for the above.

## Rules

- The applications (`apps/pool/`, `apps/orders/` and the later `apps/limits/`) all run on the one `skeleton/`. No second copy of `skeleton/`.
- No pool or standby logic in `skeleton/`. Pool-specific logic lives in `apps/pool/`.
