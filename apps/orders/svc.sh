#!/bin/bash
# svc.sh — start/stop/restart/status for the orders service. Restart is the one
# reversible operation a repairing agent is allowed to run.
# start() runs the service in its own session: it must outlive the session that restarted it (an agent's tool call).
# stop and start poll instead of sleeping a fixed time, so a loaded machine cannot race them:
# stop returns once the process has exited and port 8765 refuses connections; start returns once the service answers.
cd "$(dirname "$0")/../.." || exit 1
mkdir -p state
PIDF=state/orders.pid
URL=http://127.0.0.1:8765/health
TRIES=200                                  # 200 x 0.05 s = 10 s at most for each wait
# HTTP status of /health, or 000 when nothing accepts the connection. Any status counts as answering:
# a broken config answers 500 on purpose.
code() { curl -s -o /dev/null -w '%{http_code}' --max-time 1 "$URL" 2>/dev/null || true; }
stop() {
  if [ -f $PIDF ]; then
    pid="$(cat $PIDF)"
    kill "$pid" 2>/dev/null
    for _ in $(seq $TRIES); do kill -0 "$pid" 2>/dev/null || break; sleep 0.05; done
    kill -0 "$pid" 2>/dev/null && kill -9 "$pid" 2>/dev/null      # did not exit on TERM in 10 s
    rm -f $PIDF
  fi
  for _ in $(seq $TRIES); do [ "$(code)" = "000" ] && return 0; sleep 0.05; done
  echo "svc.sh: port 8765 still answers after stop (another process holds it)" >&2
  return 1
}
start() {
  /usr/bin/python3 - <<'PY' > $PIDF
import subprocess
log = open("state/orders-service.log", "a")
print(subprocess.Popen(["/usr/bin/python3", "apps/orders/service/app.py"], stdin=subprocess.DEVNULL,
                       stdout=log, stderr=log, start_new_session=True).pid)
PY
  pid="$(cat $PIDF)"
  for _ in $(seq $TRIES); do
    if ! kill -0 "$pid" 2>/dev/null; then
      rm -f $PIDF
      echo "svc.sh: the orders service exited during start-up; see state/orders-service.log" >&2
      return 1
    fi
    [ "$(code)" != "000" ] && return 0
    sleep 0.05
  done
  echo "svc.sh: the orders service did not answer within 10 s; see state/orders-service.log" >&2
  return 1
}
case "$1" in
  start) start ;;
  stop) stop ;;
  restart) stop; start ;;
  status) if [ -f $PIDF ] && kill -0 "$(cat $PIDF)" 2>/dev/null; then echo "running pid $(cat $PIDF)"; else echo "stopped"; fi ;;
  *) echo "usage: svc.sh start|stop|restart|status"; exit 1 ;;
esac
