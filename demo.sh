#!/bin/bash
# demo.sh — reproduce the main results on a fresh clone. Python 3 only, nothing to install.
cd "$(dirname "$0")" || exit 1
export PYTHONDONTWRITEBYTECODE=1
PY="${PYTHON:-python3}"
set -e
echo "== 1/4 unit and property tests";            $PY -m unittest discover tests
echo "== 2/4 scripted control run (no AI)";       $PY skeleton/selftest.py | tail -13
set +e
echo "== 3/4 three policies against the locked scenarios (each takes about 30 seconds)"
for p in policies/naive policies/cap examples/never-remove; do
  echo "-- $p"; $PY skeleton/run.py pool propose "apps/pool/$p.json" --label "demo-$(basename $p)"
done
echo "== 4/4 viewer data equals evidence";        $PY skeleton/build_site.py --check
echo
echo "Open the viewer:  $PY -m http.server 8790 --directory docs   then http://localhost:8790"
