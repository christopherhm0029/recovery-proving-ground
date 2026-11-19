# Tests for the example third application apps/limits: the committed limits pass, the too-high example fails.
# Stdlib only, no process; the app module's folder is patched to a temporary directory, so nothing in the repo is written.
# Run: /usr/bin/python3 -m unittest tests.test_limits -v
import importlib.util
import os
import shutil
import tempfile
import unittest

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "apps", "limits")


class LimitsApp(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("limits_app_under_test", os.path.join(APP, "app.py"))
        self.app = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.app)
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        shutil.copyfile(os.path.join(APP, "rule.json"), os.path.join(self.dir, "rule.json"))
        self.app.HERE = self.dir

    def check_with(self, source):
        shutil.copyfile(source, os.path.join(self.dir, "limits.json"))
        return self.app.check(lambda e: None)

    def test_committed_limits_pass_both_checks(self):
        self.assertEqual([c["ok"] for c in self.check_with(os.path.join(APP, "limits.json"))], [True, True])

    def test_too_high_example_fails_the_first_check(self):
        checks = self.check_with(os.path.join(APP, "examples", "too-high.json"))
        self.assertFalse(checks[0]["ok"])
        self.assertEqual(checks[0]["detail"], {"measured": 5000, "required": 100})

    def test_ok_example_passes(self):
        self.assertEqual([c["ok"] for c in self.check_with(os.path.join(APP, "examples", "ok.json"))], [True, True])


if __name__ == "__main__":
    unittest.main()
