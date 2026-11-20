# NIGHT-IDS: incident id uniqueness (ticket #201)

Result: the repeat is **confirmed** and fixed in `skeleton/core.py` (`open_incident`).

## Step 1: findings (line numbers refer to core.py at fc9e30f)

Cause: the id was `"%s-%s" % (app, stamp)` (inc dict in `open_incident`, about line 109), with `stamp = time.strftime("%Y%m%d-%H%M%S")` (about line 105). It had one-second resolution and no check against earlier ids. Only the evidence `label` (lines 105-112) got the `-2`, `-3` suffix loop (`kiro: 19`). `run.py` propose/assess/break (lines 41-56) call `open_incident` once per run, so runs in the same second repeat the id.

- (a) Incident uniqueness: affected. Two runs in one second got the identical `id`. Nothing in `open_incident` or `save_incident` compared it with earlier ids.
- (b) Evidence attribution: lines are attributed correctly by file. `open_incident` truncates `state/evidence.jsonl` (`open(EVIDENCE, "w")`) and `verify`/`confirm` copy it to `evidence/<label>.jsonl` (end of `verify`, end of `confirm`). The label is unique for automatic labels, so each file holds one run's lines. The id inside the files, however, was identical across files (`incident_open`, `verdict`, `incident_close`, `after_exit_result` all carry `inc["id"]`). Not affected: runs that really overlap in time would share the single `state/evidence.jsonl`, but that is a separate matter, not tested here, and not changed.
- (c) Status updates: `state/incident.json` is a single file holding only the current incident, overwritten by every `open_incident`. A repeated id does not cause a wrong update, but an old and a new incident were indistinguishable by id. Not otherwise affected.
- (d) Restoration: `state/snapshot` is a single folder, recreated on every `open_incident` (`shutil.rmtree`, then `makedirs`) and keyed by writable file, not by id. A repeated id does not affect which snapshot is restored. Not affected.
- (e) Audit traceability: affected. From evidence alone, two files from the same second showed the same incident id, so a reader could tell them apart only by file name. An explicit `--label` that reuses a file name also overwrote the earlier file, and the id could not show a second run.

## Step 2: reproduction

`tests/test_incident_ids.py` fixes `core.time.strftime` to one stamp, patches the six core paths to a temp dir (as `tests/test_evidence_labels.py` does) and opens incidents back to back. Before the change the ids were identical (checked by reading the code; the old line has no uniqueness logic).

## Step 3: change

In `skeleton/core.py` only: new `archived_ids()` (ids found in `evidence/*.jsonl` plus the id in the current `state/incident.json`, read before the evidence log is reset) and `unique_id(base, used)` (`base`, then `base-2`, `base-3`). `open_incident` uses it for `inc["id"]`. An id from a different second keeps today's format `app-YYYYMMDD-HHMMSS`. `--label` behaviour is unchanged (may reuse a file name) but the id inside is unique. No evidence file or existing id is rewritten. No gate decision, allow-list or threshold touched.

Assumption: the current `state/incident.json` id counts as "in use" so an incident left open (`break`) is not repeated before it is archived.

## Step 4: tests (`tests/test_incident_ids.py`)

- test_same_second_gets_different_ids
- test_each_evidence_file_carries_exactly_its_own_id
- test_explicit_label_reused_still_gets_unique_id
- test_different_seconds_keep_todays_format
- test_open_unarchived_incident_id_is_not_reused
- test_existing_evidence_is_not_modified

`tests.test_incident_ids` and `tests.test_evidence_labels` together: 8 tests OK.

## Unit test output (`/usr/bin/python3 -m unittest discover tests`, this worker copy)

```
Ran 99 tests in 10.417s

FAILED (failures=2)
```

The two failures are `test_standby_sweep.SweepTool.test_busy_port_stops_without_writing_that_file` and `test_run_writes_24_exploratory_files_interleaved_by_repeat`. `apps/pool/sweep.py` runs `git -C ROOT ...` and refuses without a repository, and this copy has no `.git`. They do not touch `core.open_incident`. I could not confirm this against the base commit here, so the owner should check that the full suite is 99 OK in the real repository (93 base + 6 new).

## DEFERRED (owner runs at review)

- `/usr/bin/python3 skeleton/selftest.py`
- runner selftest (`skeleton/kiro_run.sh` / `demo.sh`), including one `run.py <app> propose` triple in the same second, and a look at the three `evidence/*.jsonl` ids.
- Full `/usr/bin/python3 -m unittest discover tests` in the real git checkout.
