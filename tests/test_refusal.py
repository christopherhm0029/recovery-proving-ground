# Tests for task 18: gate.advice() (text of a refusal only), that classify() still denies those inputs,
# and core.handoff() (the lines printed for a person after a FAIL). Pure: stdlib only, no process, no file written.
# Run: /usr/bin/python3 -m unittest tests.test_refusal -v
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "skeleton"))
import core  # noqa: E402
import gate  # noqa: E402

LOOKUPS = ["find . -name 'store.js*' -not -path './.git/*'", "cat a; cat b", "grep -r x apps",
           "cat state/incident.json; cat apps/orders/app.json; tail -30 state/orders-service.log"]
STOPS = ["rm -rf x", "cat a; rm b", "cat a > b", "curl http://example.com", "echo $(id)", "cat a & rm b",
         "find . -delete", "find . -name x -exec rm {} +", "cat /etc/passwd", "cat ../x", "python3 skeleton/run.py verify"]


class Refusal(unittest.TestCase):
    def setUp(self):
        self.m = core.manifest("orders")

    def test_refused_lookups_get_lookup_advice_and_are_still_denied(self):
        for cmd in LOOKUPS:
            tin = {"command": cmd}
            self.assertEqual(gate.classify("execute_bash", tin, self.m)[0], "deny", cmd)
            self.assertEqual(gate.advice("execute_bash", tin, self.m), "lookup", cmd)

    def test_everything_else_gets_stop_advice_and_is_still_denied(self):
        for cmd in STOPS:
            tin = {"command": cmd}
            self.assertEqual(gate.classify("execute_bash", tin, self.m)[0], "deny", cmd)
            self.assertEqual(gate.advice("execute_bash", tin, self.m), "stop", cmd)
        for tool, tin in (("fs_write", {"path": "apps/orders/expected.json", "content": "{}"}),
                          ("mystery_tool", {"anything": 1}), ("read_file", {"path": "/etc/passwd"})):
            self.assertEqual(gate.classify(tool, tin, self.m)[0], "deny", tool)
            self.assertEqual(gate.advice(tool, tin, self.m), "stop", tool)

    def test_lookup_text_offers_only_plain_reads_and_still_says_a_human_may_be_needed(self):
        self.assertIn("will not be run", gate.LOOKUP_TEXT)
        self.assertIn("Do not try any other way", gate.LOOKUP_TEXT)
        self.assertIn("a human is required", gate.LOOKUP_TEXT)
        self.assertEqual(gate.STOP_TEXT, "Do not retry by another route; report that a human is required.")


class Handoff(unittest.TestCase):
    def test_failed_live_check_with_restored_file(self):
        checks = [{"name": "locked files untouched", "ok": True, "detail": "all match"},
                  {"name": "outside request 1 matches the expected answer", "ok": False, "detail": {}}]
        restore = {"files": {"apps/orders/service/config.json": True}, "system_as_at_incident_open": True,
                   "locked_changed": [], "rechecked": [
                       {"item": "apps/orders/service/config.json hash equals snapshot", "result": "matched"},
                       {"item": "orders service answers HTTP 500 as at incident open", "result": "matched"}]}
        text = "\n".join(core.handoff(checks, restore, "evidence/x.jsonl"))
        self.assertIn("Why: outside request 1 matches the expected answer", text)
        self.assertIn("apps/orders/service/config.json matches the snapshot", text)
        self.assertIn("Still modified, left for review: none", text)
        self.assertIn("back as at incident open: yes; orders service answers HTTP 500 as at incident open (matched)", text)
        self.assertIn("may itself be the original fault", text)
        self.assertIn("evidence/x.jsonl", text)
        self.assertNotIn("VERDICT", text)
        self.assertFalse(any(ln.lstrip().startswith("[") for ln in text.splitlines()))
        self.assertLessEqual(len(text.splitlines()), 12)

    def test_changed_criteria_file_is_named_with_both_git_commands(self):
        checks = [{"name": "locked files untouched", "ok": True, "detail": "all match"},
                  {"name": "criteria file matches last commit: apps/pool/requirements.json", "ok": False,
                   "detail": "differs from the last commit"}]
        restore = {"files": {"apps/pool/policy.json": True}, "system_as_at_incident_open": True,
                   "locked_changed": [], "rechecked": []}
        text = "\n".join(core.handoff(checks, restore, "evidence/y.jsonl"))
        self.assertIn("Still modified, left for review (the harness never writes these): apps/pool/requirements.json", text)
        self.assertIn("git diff -- <file>", text)
        self.assertIn("git checkout -- <file>", text)
        self.assertIn("Until then every verdict fails", text)


if __name__ == "__main__":
    unittest.main()
