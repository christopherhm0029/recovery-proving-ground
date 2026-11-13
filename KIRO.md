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
