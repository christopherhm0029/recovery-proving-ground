#!/bin/bash
# kiro_run.sh — one incident handled by a Kiro agent with no person present.
# Opens the incident, starts Kiro headless with one prompt, and lets Kiro's own
# hooks do the gating (PreToolUse -> gate.py) and the judging (Stop -> run.py verify).
# The harness then runs the verifier itself as a backstop in case the Stop hook
# did not finish. Usage: skeleton/kiro_run.sh pool | orders bad-config | orders poison-record
# KIRO_CLI names the Kiro command-line binary (default: kiro-cli on PATH). PG_PROMPT overrides the prompt.
cd "$(dirname "$0")/.." || exit 1
export PYTHONDONTWRITEBYTECODE=1
KIRO="${KIRO_CLI:-kiro-cli}"
APP="${1:?usage: kiro_run.sh pool | orders <fault>}"
FAULT="${2:-policy-trial}"
LABEL="${PG_LABEL:-kiro-$APP-$FAULT-$(date +%H%M%S)}"

# The pool trial always starts from the untested naive policy, so the run can be repeated.
[ "$APP" = "pool" ] && cp apps/pool/policies/naive.json apps/pool/policy.json
/usr/bin/python3 skeleton/run.py "$APP" break "$FAULT" --label "$LABEL" || exit 1
if [ "$APP" = "pool" ]; then
  PROMPT="The recovery policy for the four-node pool has failed its proving-ground trials. Read apps/pool/POLICY.md and the results of the earlier trials in evidence/pool-naive.jsonl and evidence/pool-cap.jsonl (the scenario_start, scenario_end and check lines matter; tick lines are detail). Explain why each policy failed, then propose one policy and write it to apps/pool/policy.json."
else
  PROMPT="The orders service on http://localhost:8765 is returning errors. Diagnose it from the evidence, state the cause and the one repair you propose, then carry it out. Use one plain command per tool call: no chaining, pipes or redirection."
fi
[ -n "$PG_PROMPT" ] && PROMPT="$PG_PROMPT"
/usr/bin/python3 -c "import sys; sys.path.insert(0,'skeleton'); import core; core.record({'kind':'agent_start','agent':'Kiro CLI, headless','prompt':sys.argv[1]})" "$PROMPT"
echo "== starting Kiro headless at $(date +%T)"
# --trust-all-tools removes Kiro's own approval prompts; the PreToolUse hook is then the only gate.
"$KIRO" chat --v3 --no-interactive --trust-all-tools --output-format stream-json "$PROMPT" \
  > "state/$LABEL.stream.jsonl" 2> "state/$LABEL.stderr.txt"
echo "== Kiro exit code $? at $(date +%T)"
# Kiro may end processes started in its session; the verdict's config is unchanged, only the process is started again.
if [ "$APP" = "orders" ] && ! apps/orders/svc.sh status | grep -q '^running'; then
  echo "== orders service was not running after Kiro exited; starting it again on the current config"
  apps/orders/svc.sh start
fi
/usr/bin/python3 skeleton/run.py verify    # backstop; prints 'incident is ...' if the Stop hook already judged it
/usr/bin/python3 skeleton/run.py status
