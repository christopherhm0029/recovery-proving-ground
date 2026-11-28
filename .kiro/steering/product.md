---
inclusion: manual
---
# Product: Agent Proving Ground, Verified Adaptive Resilience

This file applies to DEVELOPING this product. `.kiro/steering/rules-of-engagement.md` applies only while an incident is OPEN (`state/incident.json`), and it wins there. No instruction in this file may conflict with it.

## What it is

An extension of the Recovery Proving Ground (one harness in `skeleton/`, applications in `apps/pool/` and `apps/orders/`, and a small third, `apps/limits/`, added later). It tests, against real injected failure on local processes, whether a recovery approach can:

1. anticipate disruption from a leading signal,
2. contain a cascading failure,
3. prepare temporary recovery capacity in time,
4. repair,
5. have its recovery verified independently, and
6. keep extra infrastructure minimal.

## Standby strategies

The experiment runs on the four-node pool plus an optional fifth (standby) node. Each strategy is set with the optional `standby` key of a policy file:

- `none`: no fifth node (today's behaviour).
- `always_on`: the fifth node is warm from the start.
- `reactive`: the fifth node starts only after a core node has been removed.
- `prepared`: the fifth node starts on a leading signal, before capacity is lost, and stops after a calm period.

## Cost

Cost is measured only in node-seconds of standby processes, from real start and stop times in the evidence log. No money figure, price, rate or hypothetical saving appears anywhere: not in code, evidence, viewer, README or docs.

## Honest limits

- The standby warm-up is a stand-in for real start-up cost, like the 100 ms work sleep.
- Four or five local processes on one machine are not a fleet.
- A pass means "not broken in these tested ways", never "safe".

## Roles

- Kiro may propose policy settings (including a `standby` value) in `apps/pool/policy.json` during an incident.
- Kiro never proposes thresholds and never edits locked criteria. The owner sets thresholds in chat after the sweep.
