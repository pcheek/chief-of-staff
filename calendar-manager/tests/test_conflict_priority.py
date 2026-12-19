"""Tests for scripts/conflict_priority.py. Run: python3 -m unittest discover -s calendar-manager/tests"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import conflict_flags as cf  # noqa: E402
import conflict_priority as cp  # noqa: E402


def ev(id, priority, created="2026-12-01T09:00:00Z", start="2026-12-21T15:00:00Z", **kw):
    return dict({"id": id, "title": "T " + id, "priority": priority, "created": created, "start": start}, **kw)


def conflict(*events, kind="overlap"):
    return {"kind": kind, "events": list(events)}


class RankTests(unittest.TestCase):
    def one(self, *events, kind="overlap"):
        return cp.rank([conflict(*events, kind=kind)])[0]

    def test_family_then_teaching_then_external_then_team(self):
        order = ["family", "teaching_speaking", "external", "team_one_on_one", "other"]
        for i in range(len(order) - 1):
            hi, lo = order[i], order[i + 1]
            r = self.one(ev("lo", lo), ev("hi", hi))
            self.assertEqual(r["keep"]["event"], "hi", (hi, lo))
            self.assertEqual(r["flag"], ["lo"], (hi, lo))

    def test_students_and_recruiting_count_as_external_and_projects_as_team(self):
        self.assertEqual(self.one(ev("t", "team_project"), ev("s", "student"))["keep"]["event"], "s")
        self.assertEqual(self.one(ev("t", "team_one_on_one"), ev("r", "recruiting"))["keep"]["event"], "r")
        self.assertEqual(self.one(ev("a", "team_project"), ev("b", "team_one_on_one"))["keep"]["tier"], 4)

    def test_callies_invite_is_family_whatever_clef_says(self):
        r = self.one(ev("talk", "teaching_speaking"), ev("dinner", "other", organizer="calliemcheek@gmail.com"))
        self.assertEqual((r["keep"]["event"], r["keep"]["tier"], r["flag"]), ("dinner", 1, ["talk"]))

    def test_exactly_one_event_keeps_its_color_in_a_three_way_conflict(self):
        r = self.one(ev("a", "external"), ev("b", "teaching_speaking"), ev("c", "team_project"))
        self.assertEqual(r["keep"]["event"], "b")
        self.assertEqual(sorted(r["flag"]), ["a", "c"])

    def test_a_tie_goes_to_the_event_booked_first_then_the_earlier_start_then_the_id(self):
        r = self.one(ev("late", "external", created="2026-12-05T00:00:00Z"), ev("early", "external", created="2026-12-01T00:00:00Z"))
        self.assertEqual(r["keep"]["event"], "early")
        r = self.one(ev("b", "external", start="2026-12-21T16:00:00Z"), ev("a", "external", start="2026-12-21T15:00:00Z"))
        self.assertEqual(r["keep"]["event"], "a")
        r = self.one(ev("y", "external"), ev("x", "external"))
        self.assertEqual(r["keep"]["event"], "x")

    def test_an_event_that_already_started_is_never_flagged_but_still_ranks_by_priority(self):
        r = self.one(ev("running", "team_project", started=True), ev("next", "family"))
        self.assertEqual((r["keep"]["event"], r["flag"]), ("next", []))   # the family event wins, the running one can't be recolored
        r = self.one(ev("running", "teaching_speaking", started=True), ev("next", "external"))
        self.assertEqual((r["keep"]["event"], r["flag"]), ("running", ["next"]))

    def test_a_fixed_block_is_never_flagged_and_the_event_booked_over_it_is(self):
        r = self.one(ev("dns", "other", fixed=True), ev("mtg", "family"), kind="dns")
        self.assertEqual((r["keep"], r["flag"]), (None, ["mtg"]))
        r = self.one(ev("ooo", "other", fixed=True), ev("mtg", "teaching_speaking"), kind="ooo")
        self.assertEqual(r["flag"], ["mtg"])

    def test_a_single_event_conflict_flags_it(self):
        self.assertEqual(self.one(ev("late", "external"), kind="wrong_hour")["flag"], ["late"])
        self.assertEqual(self.one(ev("late", "external", started=True), kind="wrong_hour")["flag"], [])

    def test_the_conflict_key_matches_the_ledgers(self):
        r = self.one(ev("b", "external"), ev("a", "team_project"))
        self.assertEqual(r["key"], cf.conflict_key("overlap", "a,b"))


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["CALENDAR_MANAGER_HOME"] = self.tmp.name

    def tearDown(self):
        os.environ.pop("CALENDAR_MANAGER_HOME", None)
        self.tmp.cleanup()

    def record(self, event, original, status="flagged", key="overlap:a,b"):
        cf.save({"event": event, "conflict": key, "status": status, "original_color": original, "title": "T " + event})

    def test_a_flagged_event_that_no_longer_conflicts_goes_back_to_its_own_color(self):
        self.record("a", "5")      # was Banana, not the calendar default
        self.record("b", "none")   # was the default
        out = cp.plan([], [])
        self.assertEqual({r["event"]: r["color"] for r in out["restore"]}, {"a": "5", "b": ""})
        self.assertEqual(sorted(out["release"]), ["a", "b"])

    def test_a_loser_that_still_conflicts_is_left_flagged(self):
        self.record("b", "5")
        out = cp.plan([conflict(ev("a", "family"), ev("b", "teaching_speaking"))])
        self.assertEqual((out["restore"], out["release"]), ([], []))
        self.assertEqual(out["conflicts"][0]["flag"], ["b"])

    def test_a_new_higher_priority_event_demotes_the_old_winner_and_keeps_the_old_loser_flagged(self):
        self.record("b", "none")  # b lost to a earlier
        out = cp.plan([conflict(ev("a", "external"), ev("b", "team_project"), ev("c", "family"))])
        self.assertEqual(out["conflicts"][0]["keep"]["event"], "c")
        self.assertEqual(sorted(out["conflicts"][0]["flag"]), ["a", "b"])
        self.assertEqual(out["restore"], [])

    def test_the_winner_moving_away_frees_the_loser(self):
        self.record("b", "5")
        out = cp.plan([])  # a moved, so the conflict is gone
        self.assertEqual(out["restore"][0]["color"], "5")

    def test_a_flag_paul_reset_by_hand_is_released_without_touching_its_color(self):
        self.record("a", "5", status="paul_managed")
        out = cp.plan([])
        self.assertEqual((out["restore"], out["release"]), ([], ["a"]))

    def test_an_event_that_has_started_is_released_with_no_color_change(self):
        self.record("a", "5")
        out = cp.plan([], started=["a"])
        self.assertEqual((out["restore"], out["release"]), ([], ["a"]))

    def test_plan_never_writes_the_ledger(self):
        self.record("a", "5")
        cp.plan([])
        self.assertIsNotNone(cf.load("a"))


class CliTests(unittest.TestCase):
    def test_bad_input_exits_2_and_rank_prints_json(self):
        with tempfile.TemporaryDirectory() as d:
            good, bad = os.path.join(d, "g.json"), os.path.join(d, "b.json")
            json.dump([conflict(ev("a", "family"), ev("b", "other"))], open(good, "w"))
            json.dump({"nope": 1}, open(bad, "w"))
            self.assertEqual(cp.main(["rank", "--in", good]), 0)
            self.assertEqual(cp.main(["rank", "--in", bad]), 2)
            self.assertEqual(cp.main(["rank", "--in", os.path.join(d, "missing.json")]), 2)


class DocsTests(unittest.TestCase):
    def test_agent_and_sop_use_the_new_order_and_the_script(self):
        root = os.path.join(HERE, "..")
        agent = open(os.path.join(root, "agents", "conflict-scanner.md"), encoding="utf-8").read()
        sop = open(os.path.join(root, "skills", "calendar-sop", "SKILL.md"), encoding="utf-8").read()
        bank = open(os.path.join(root, "skills", "calendar-sop", "references", "classification.md"), encoding="utf-8").read()
        for needle in ("conflict_priority.py", "plan", "restore", "keeps its original color", "original_color"):
            self.assertIn(needle, agent)
        self.assertLess(sop.index("1. Family"), sop.index("2. Teaching and speaking"))
        self.assertLess(sop.index("2. Teaching and speaking"), sop.index("3. External"))
        self.assertLess(sop.index("3. External"), sop.index("4. Team"))
        self.assertIn("`family`", bank)


if __name__ == "__main__":
    unittest.main()
