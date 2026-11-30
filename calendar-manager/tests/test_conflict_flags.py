"""Tests for scripts/conflict_flags.py. Run: python3 -m unittest discover -s calendar-manager/tests"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "scripts", "conflict_flags.py")


class ConflictFlagsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = dict(os.environ, CALENDAR_MANAGER_HOME=self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_cf(self, *args, ok=True):
        res = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True,
                             env=self.env, timeout=20)
        if ok:
            self.assertEqual(res.returncode, 0, res.stderr)
        return res

    def decide(self, event, current, events="a,b", kind="overlap"):
        out = self.run_cf("decide", "--event", event, "--kind", kind, "--events", events,
                          "--current-color", current).stdout
        return json.loads(out)["action"]

    def flag(self, event, original, events="a,b", kind="overlap"):
        self.run_cf("flag", "--event", event, "--kind", kind, "--events", events,
                    "--original-color", original)

    def test_new_conflict_is_flagged_once(self):
        self.assertEqual(self.decide("a", ""), "flag")
        self.flag("a", "")
        self.assertEqual(self.decide("a", "11"), "already_flagged")

    def test_paul_reset_is_never_reflagged(self):
        self.flag("a", "5")
        self.assertEqual(self.decide("a", "2"), "skip")
        # next run: still the same conflict, still left alone, whatever the color is now
        self.assertEqual(self.decide("a", "2"), "skip")
        self.assertEqual(self.decide("a", "11"), "skip")
        res = self.run_cf("flag", "--event", "a", "--kind", "overlap", "--events", "b,a",
                          "--original-color", "2", ok=False)
        self.assertNotEqual(res.returncode, 0)

    def test_conflict_key_ignores_order(self):
        self.flag("a", "", events="b,a")
        self.assertEqual(self.decide("a", "11", events="a,b"), "already_flagged")

    def test_new_conflict_after_paul_reset_is_flagged(self):
        self.flag("a", "")
        self.assertEqual(self.decide("a", ""), "skip")
        self.assertEqual(self.decide("a", "", events="a,c"), "flag")
        self.assertEqual(self.decide("a", "", kind="dns"), "flag")

    def test_release_returns_original_color(self):
        self.flag("a", "1")
        rec = json.loads(self.run_cf("release", "--event", "a").stdout)["released"]
        self.assertEqual(rec["original_color"], "1")
        self.assertEqual(rec["status"], "flagged")
        self.assertIsNone(json.loads(self.run_cf("release", "--event", "a").stdout)["released"])
        self.assertEqual(self.decide("a", ""), "flag")

    def test_release_of_paul_managed_reports_it(self):
        self.flag("a", "5")
        self.decide("a", "3")
        rec = json.loads(self.run_cf("release", "--event", "a").stdout)["released"]
        self.assertEqual(rec["status"], "paul_managed")
        self.assertEqual(rec["paul_color"], "3")

    def test_reflag_keeps_true_original_color(self):
        self.flag("a", "5")
        self.flag("a", "11", events="a,c")
        rec = json.loads(self.run_cf("release", "--event", "a").stdout)["released"]
        self.assertEqual(rec["original_color"], "5")

    def test_list_ids(self):
        self.flag("a", "")
        self.flag("b", "2")
        self.assertEqual(self.run_cf("list", "--ids").stdout.split(), ["a", "b"])
        self.assertTrue(os.path.isfile(os.path.join(self.tmp.name, "conflict-flags", "a.json")))


if __name__ == "__main__":
    unittest.main()
