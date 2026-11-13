#!/bin/bash
# svc.sh — start/stop/restart/status for the orders service. Restart is the one
# reversible operation a repairing agent is allowed to run.
cd "$(dirname "$0")/../.." || exit 1
mkdir -p state
PIDF=state/orders.pid
stop() { [ -f $PIDF ] && kill "$(cat $PIDF)" 2>/dev/null; rm -f $PIDF; sleep 0.3; }
start() { nohup /usr/bin/python3 apps/orders/service/app.py >> state/orders-service.log 2>&1 & echo $! > $PIDF; sleep 0.7; }
case "$1" in
  start) start ;;
  stop) stop ;;
  restart) stop; start ;;
  status) if [ -f $PIDF ] && kill -0 "$(cat $PIDF)" 2>/dev/null; then echo "running pid $(cat $PIDF)"; else echo "stopped"; fi ;;
  *) echo "usage: svc.sh start|stop|restart|status"; exit 1 ;;
esac
