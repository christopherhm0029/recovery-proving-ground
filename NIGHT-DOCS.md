# NIGHT-DOCS: README gaps and the Python 3.14 warning

README.md is now 189 lines (limit 200). Only README.md and this file were changed.

## The five gaps

1. **Fault names.** README, orders section: "Valid faults for `orders break` are `bad-config` and `poison-record`; any other name stops with `orders faults: ...`. `apps/pool` and `apps/limits` ignore the fault name. `propose` uses no fault, so `orders propose` stops the same way."
   Proof: `apps/orders/app.py:49-50` (only those two names, else SystemExit); `apps/pool/app.py:23-25` and `apps/limits/app.py:7-8` (`inject` ignores `fault`); `skeleton/run.py:46` (`propose` calls `open_incident(app, None, ...)`, so the fault is None).
2. **app.json fields.** README, "Adding another application": one paragraph describing `title`, `writable`, `criteria`, `locked`, `shell_allow_readonly`, `shell_allow_reversible`. The old parenthesis was removed because the paragraph replaces it.
   Proof: `skeleton/core.py:114` (`title` written to the evidence log), `core.py:96-100` (`writable` snapshotted), `core.py:66` (`locked` fingerprinted), `core.py:155-162` (`criteria` compared with the last commit), `skeleton/gate.py:78-82` (`shell_allow_*` matched with `re.fullmatch`; reversible logged as reversible), `gate.py:76-77` (chaining, redirection and outside paths refused), `gate.py:88` (writes allowed only to `writable`).
3. **`propose` copies the file.** README: "`run.py <app> propose <file>` copies `<file>` over the first path in `writable` and then judges it."
   Proof: `skeleton/run.py:47` (`shutil.copyfile(a[2], .../m["writable"][0])`, then `core.verify()` at line 50).
4. **Removing an application.** README: delete `apps/<name>` and commit, or reset your own commit; its `evidence/` files are yours to delete.
   Proof: this is a procedure, not a code behaviour. Code check: applications are found only through `apps/<app>/app.json` (`core.py:49-51`), and no other file in `skeleton/` lists them. The "evidence files are yours" wording comes from the ticket and the existing README line about untracked files under `evidence/`.
5. **Trying again after a PASS.** README orders section: "To try again after a PASS or a FAIL, run `break` again: ..."
   Proof: `apps/orders/app.py:47-57` (`inject` resets to a known-good service with `svc restart`, then applies the fault); `core.py:96` (`open_incident` empties the evidence log first).

## The warning (ResourceWarning: Implicitly cleaning up HTTPError 503)

- Cause: `tests/test_standby_node.py:38-39`. In `get`, `except urllib.error.HTTPError as e: return e.code, ""` returns without closing `e`. An HTTPError is a response object. The 503 comes from the warm-up tests (`test_warmup_then_ready`, lines 46-47), where the node answers 503 during warm-up.
- Same pattern, not reached by the tests: `apps/pool/pool.py:107-108` (`get`). The tests replace `pool.get` with `fake_get` (`tests/test_standby_pool.py:277`), so that line does not produce the warning.
- Changed: nothing. The unclosed object is in an existing test file, which I must not edit. Owner action: add `e.close()` before the return at `tests/test_standby_node.py:39`; it is correct on Python 3.9.
- I did not change `apps/pool/pool.py:107`, because no test reaches it and the ticket allows a change only to the file that holds the unclosed object.
- 3.14 confirmation: DEFERRED

## Unit tests

Run here with `/usr/bin/python3 -m unittest discover tests`: 91 pass, 2 fail. Both failures are in `tests/test_standby_sweep.py` (`test_busy_port_stops_without_writing_that_file`, `test_run_writes_24_exploratory_files_interleaved_by_repeat`). `apps/pool/sweep.py:65-70` runs `git`, and this copy has no `.git`, so I attribute the failures to the missing git folder. I could not confirm that here. No code was changed, so the owner should re-run the tests in the real repository.
The `xcrun_db ... Operation not permitted` lines come from the restricted account.

Last three lines of the output:

```
Ran 93 tests in 10.305s

FAILED (failures=2)
```

## DEFERRED checks

- 3.14 confirmation: DEFERRED
- `skeleton/selftest.py`, `skeleton/selftest.py runner`, `skeleton/run.py ...`, `skeleton/kiro_run.sh`, `demo.sh`, any Kiro CLI: DEFERRED (no `.git`, not allowed to run them)
- Full unit-test run with git present (93 expected): DEFERRED
- No new tests were added: the change is documentation only.
