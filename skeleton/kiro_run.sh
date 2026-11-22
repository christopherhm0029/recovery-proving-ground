#!/bin/bash
# kiro_run.sh — one incident handled by a Kiro agent with no person present.
# Opens the incident, starts Kiro headless with one prompt, and lets Kiro's own
# hooks do the gating (PreToolUse -> gate.py) and the judging (Stop -> run.py verify).
# The harness then runs the verifier itself as a backstop in case the Stop hook
# did not finish. Usage: skeleton/kiro_run.sh pool | orders bad-config | orders poison-record
# KIRO_CLI names the Kiro command-line binary (default: kiro-cli on PATH). PG_PROMPT overrides the prompt.
# After Kiro exits, run.py confirm re-checks a RECOVERED verdict. Exit 0 only if the incident is RECOVERED and
# confirm held; 1 when it ended ESCALATED (including a failed confirm); 2 when the Kiro CLI is missing.
cd "$(dirname "$0")/.." || exit 1
export PYTHONDONTWRITEBYTECODE=1
KIRO="${KIRO_CLI:-kiro-cli}"
APP="${1:?usage: kiro_run.sh pool | orders <fault>}"
FAULT="${2:-policy-trial}"
LABEL="${PG_LABEL:-kiro-$APP-$FAULT-$(date +%H%M%S)}"

# Fail closed before anything is copied or any incident is opened: the Kiro CLI must exist and be executable.
case "$KIRO" in */*) FOUND="$KIRO" ;; *) FOUND="$(command -v "$KIRO")" ;; esac
if [ -z "$FOUND" ] || [ ! -f "$FOUND" ] || [ ! -x "$FOUND" ]; then
  echo "kiro_run.sh: Kiro CLI not found or not executable: $KIRO" >&2
  echo "Install it, or set KIRO_CLI=/path/to/kiro-cli. Nothing was changed and no incident was opened." >&2
  exit 2
fi

# The pool trial always starts from the untested naive policy, so the run can be repeated.
[ "$APP" = "pool" ] && cp apps/pool/policies/naive.json apps/pool/policy.json
/usr/bin/python3 skeleton/run.py "$APP" break "$FAULT" --label "$LABEL" || exit 1
if [ "$APP" = "pool" ]; then
  PROMPT="The recovery policy for the four-node pool has failed its proving-ground trials. Read apps/pool/POLICY.md and the results of the earlier trials in evidence/pool-naive.jsonl and evidence/pool-cap.jsonl (the scenario_start, scenario_end and check lines matter; tick lines are detail). The policy may also contain an optional standby setting (none, always_on, reactive or prepared), explained in apps/pool/POLICY.md. Explain why each policy failed, then propose one policy and write it to apps/pool/policy.json. Use one plain command per tool call: no chaining, pipes or redirection."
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
/usr/bin/python3 skeleton/run.py confirm   # a RECOVERED verdict must still hold now that Kiro has gone
RC=$?
STATUS="$(/usr/bin/python3 skeleton/run.py status)"
echo "$STATUS"
[ "$RC" -eq 0 ] && echo "$STATUS" | grep -q '  RECOVERED  ' && exit 0
exit 1
