#!/bin/bash
# demo.sh — reproduce the main results on a fresh clone. Python 3 only, nothing to install.
cd "$(dirname "$0")" || exit 1
export PYTHONDONTWRITEBYTECODE=1
PY="${PYTHON:-python3}"
set -e
echo "== 1/6 unit and property tests";            $PY -m unittest discover tests
echo "== 2/6 scripted control run (no AI)";       $PY skeleton/selftest.py | tail -13
set +e
echo "== 3/6 three policies against the locked scenarios (each takes about 30 seconds)"
for p in policies/naive policies/cap examples/never-remove; do
  echo "-- $p"; $PY skeleton/run.py pool propose "apps/pool/$p.json" --label "demo-$(basename $p)"
done
echo "== 4/6 orders: HTTP 200 with wrong data -> FAIL and rollback -> valid repair -> PASS (about 20 seconds)"
cfg() { printf '{\n  "data_file": "%s",\n  "skip_bad_records": false\n}\n' "$1" > apps/orders/service/config.json; }
echo "-- a config typo breaks the service; a plausible repair makes it answer HTTP 200 with the wrong data (2 orders, not 3)"
$PY skeleton/run.py orders break bad-config --label demo-orders-wrong
cfg data/store.backup.json; bash apps/orders/svc.sh restart
$PY skeleton/run.py verify
echo "-- that repair was undone. Break it again and make the valid repair"
$PY skeleton/run.py orders break bad-config --label demo-orders-right
cfg data/store.json; bash apps/orders/svc.sh restart
$PY skeleton/run.py verify
bash apps/orders/svc.sh stop
echo "== 5/6 viewer data equals evidence";        $PY skeleton/build_site.py --check
echo "== 6/6 pool logs recompute (cost, availability)"; (cd apps/pool && $PY pool_log_check.py)
echo
echo "Open the viewer:  $PY -m http.server 8790 --directory docs   then http://localhost:8790"
