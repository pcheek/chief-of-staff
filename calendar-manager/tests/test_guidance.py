"""Tests for scripts/guidance.py. Run: python3 -m unittest discover -s calendar-manager/tests"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TRIED = ("--checked", "the email thread", "--only-paul", "preference")
GUIDANCE = os.path.join(HERE, "..", "scripts", "guidance.py")


class GuidanceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = dict(os.environ, CALENDAR_MANAGER_HOME=self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def g(self, *args):
        out = subprocess.run([sys.executable, GUIDANCE, *args], capture_output=True,
                             text=True, env=self.env, timeout=20)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout

    def data(self):
        with open(os.path.join(self.tmp.name, "guidance.json")) as fh:
            return json.load(fh)

    def test_init_is_idempotent(self):
        self.g("init")
        n = len(self.data()["questions"])
        self.g("init")
        self.assertEqual(len(self.data()["questions"]), n)

    def test_ask_refuses_two_decisions_in_one_question(self):
        self.g("init")
        before = len(self.data()["questions"])
        ask = ["ask", *TRIED, "--agent", "travel-planner", "--question",
               "When do you leave for the flights on Mar 1 and Mar 9?"]
        out = subprocess.run([sys.executable, GUIDANCE, *ask], capture_output=True, text=True,
                             env=self.env, timeout=20)
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("Mar 1, Mar 9", out.stderr)
        self.assertEqual(len(self.data()["questions"]), before)
        self.g(*ask, "--one-answer")
        self.assertIn("already open", self.g(*ask))  # asked before: counted, not refused
        self.assertEqual(len(self.data()["questions"]), before + 1)

    def test_answered_seed_is_not_reasked(self):
        self.g("init")
        self.g("answer", "Q1", "--answer", "red", "--rule", "Notes are red.")
        self.g("init")
        open_qs = json.loads(self.g("open", "--json"))
        self.assertNotIn("Q1", [q["id"] for q in open_qs])

    def test_v01_install_gets_only_new_seeds(self):
        # A real v0.1 guidance.json: its five seeds, a single "seeded" flag, no seeded_keys.
        v01 = [
            "Notes and holds: the 2024 calendar doc says purple, the Apr 2025 SOP says red "
            "(Tomato). Which color marks a note that needs your review?",
            "Airport transit: the SOP's flight steps say purple, its color legend says lavender "
            "for travel. Which color for driving to the airport?",
            "The 1:1 roster in the calendar doc is the MIT Trust Center team from 2024. Which of "
            "those 1:1s still exist, and who is on your current roster with what cadence?",
            "Which days and where do you commute now (the doc assumes MIT, 45 minutes, blocked "
            "as one hour)? Is Friday still the standard work-from-home day?",
            "Which email is the calendar these runs manage (paul@cheek.org or pcheek@mit.edu)? "
            "If it differs from config.json owner_emails, edit ~/.claude/calendar-manager/"
            "config.json yourself: the agents are not allowed to.",
        ]
        d = {"rules": [], "seeded": "2026-10-01T00:00:00-04:00",
             "questions": [{"id": "Q%d" % (i + 1), "agent": "x", "question": q,
                            "status": "open", "created": "2026-10-01", "last_asked": "",
                            "times_asked": 1, "events": []} for i, q in enumerate(v01)]}
        with open(os.path.join(self.tmp.name, "guidance.json"), "w") as fh:
            json.dump(d, fh)
        self.g("init")
        qs = self.data()["questions"]
        added = [q["question"] for q in qs[5:]]
        self.assertEqual(len(added), 2, added)  # time zone + who schedules for you
        self.assertTrue(any("time zone" in q for q in added))
        self.assertTrue(any("schedules on your behalf" in q for q in added))

    def test_fresh_install_never_asks_the_retired_notes_color(self):
        self.g("init")
        texts = [q["question"] for q in self.data()["questions"]]
        self.assertEqual(len(texts), 6)
        self.assertFalse([t for t in texts if t.startswith("Notes and holds")])

    def test_duplicate_question_is_merged(self):
        self.g("ask", *TRIED, "--agent", "a", "--question", "Overlap Tue 2pm?")
        out = self.g("ask", *TRIED, "--agent", "a", "--question", "overlap tue 2pm")
        self.assertIn("already open", out)

    def test_rule_lifecycle(self):
        self.g("add-rule", "--rule", "Release holds after 5 days.", "--scope",
               "offered-times-tracker")
        self.g("tick")
        self.g("tick")
        self.assertEqual(len(json.loads(self.g("candidates"))), 1)
        self.g("supersede", "G1", "--rule", "Release holds after 3 days.")
        rules = json.loads(self.g("rules", "--json"))
        self.assertEqual([r["id"] for r in rules], ["G2"])
        md = open(os.path.join(self.tmp.name, "guidance.md")).read()
        self.assertIn("3 days", md)
        self.assertNotIn("5 days", md)

    def test_instruction_source_is_recorded(self):
        self.g("add-rule", "--rule", "No meetings before 10am after a red-eye.",
               "--source", "instruction:i_20261005T141601_o5e6")
        self.g("supersede", "G1", "--rule", "No meetings before 10:30am after a red-eye.",
               "--source", "instruction:i_20261006T090000_ab12")
        rules = {r["id"]: r for r in self.data()["rules"]}
        self.assertEqual(rules["G1"]["source"], "instruction:i_20261005T141601_o5e6")
        self.assertEqual(rules["G2"]["source"],
                         "instruction:i_20261006T090000_ab12, correcting G1")
        self.assertEqual(rules["G1"]["status"], "superseded")

    def backlog(self, n, answered=()):
        qs = [{"id": "Q%d" % i, "agent": "a", "question": "Question %d?" % i, "default": "",
               "context": "", "events": [], "created": "2026-10-01", "last_asked": "",
               "times_asked": 1, "checked": "x", "only_paul": "preference",
               "status": "answered" if i in answered else "open"}
              for i in range(1, n + 1)]
        with open(os.path.join(self.tmp.name, "guidance.json"), "w") as fh:
            json.dump({"rules": [], "questions": qs}, fh)

    def pick(self, items=(), *args):
        path = os.path.join(self.items_dir(), "items.jsonl")
        with open(path, "w", encoding="utf-8") as fh:
            for i, item in enumerate(items):
                item = dict({"status": "open", "kind": "question"}, **item)
                fh.write(json.dumps({"id": item.pop("id", "i%d" % i), "data": item}) + "\n")
        out = json.loads(self.g("pick-cards", "--json", "--items", path, *args))
        return [q["id"] for q in out["cards"]], out["waiting"], out["bundles"]

    def refused(self, *args):
        out = subprocess.run([sys.executable, GUIDANCE, *args], capture_output=True, text=True,
                             env=self.env, timeout=20)
        self.assertNotEqual(out.returncode, 0, args)
        return out.stderr

    def test_ask_needs_a_try_first(self):
        ask = ["ask", "--agent", "a", "--question", "Keep the Tuesday hold?"]
        for extra in ([], ["--checked", "thread"], ["--only-paul", "approval"],
                      ["--checked", " ", "--only-paul", "approval"]):
            self.assertIn("answer it yourself first", self.refused(*ask, *extra))
        self.g(*ask, *TRIED)
        self.assertEqual(self.data()["questions"][-1]["only_paul"], "preference")
        self.assertIn("already open", self.g(*ask))

    def test_time_zones_and_tool_errors_never_reach_paul(self):
        for q in ("Napa isn't in the time zone table. Confirm Pacific?",
                  "Is Orlando America/New_York?", "He picked 1-1.30 with no time zone. ET or UK?",
                  "The guard blocked my command. Did I miss something?",
                  "One command failed to parse. Any action needed?"):
            self.assertIn("not asked", self.refused("ask", "--agent", "a", *TRIED,
                                                    "--question", q), q)
        for q in ("Is the end zone seat fine?", "Keep the 1pm ET slot open for them?"):
            self.g("ask", "--agent", "a", *TRIED, "--question", q)

    def test_claude_tries_every_question_before_it_gets_a_card(self):
        self.backlog(5)
        data = self.data()
        for q in data["questions"]:
            q.pop("only_paul")
        data["questions"][3]["question"] = "Which time zone is Napa in?"
        with open(os.path.join(self.tmp.name, "guidance.json"), "w") as fh:
            json.dump(data, fh)
        self.assertEqual(self.pick()[:2], ([], 5))
        path = os.path.join(self.items_dir(), "items.jsonl")
        with open(path, "w") as fh:
            fh.write(json.dumps({"id": "c2", "data": {"status": "open", "kind": "question",
                                                       "title": "Q2: a question?"}}) + "\n")
        out = json.loads(self.g("untried", "--items", path, "--first", "Q1", "--limit", "3"))
        self.assertEqual([(q["id"], q["card"]) for q in out["questions"]],
                         [("Q2", "c2"), ("Q1", None), ("Q5", None)])
        self.assertEqual(out["left"], 2)
        self.g("settle", "Q2", "--answer", "Yes", "--basis", "the invite")
        self.g("keep", "Q1", "--checked", "thread says nothing", "--only-paul", "private-fact")
        self.assertIn("time zone", self.refused("keep", "Q4", "--checked", "x", "--only-paul",
                                                "private-fact"))
        self.assertEqual(self.pick()[:2], (["Q1"], 3))

    def test_a_settled_question_is_followed_not_reasked_and_paul_can_overrule(self):
        self.backlog(1)
        self.g("settle", "Q1", "--answer", "Same dinner", "--basis", "same venue and host")
        self.assertIn("already worked out: Same dinner",
                      self.g("ask", "--agent", "a", "--question", "Question 1?"))
        self.assertEqual(self.data()["rules"], [])
        with open(os.path.join(self.tmp.name, "questions.md")) as fh:
            self.assertIn("Answer: Same dinner (same venue and host)", fh.read())
        self.g("answer", "Q1", "--answer", "No, two dinners")
        self.assertEqual(self.data()["questions"][0]["status"], "answered")
        self.assertIn("answered by Paul",
                      self.refused("settle", "Q1", "--answer", "Same", "--basis", "x"))

    def test_pauls_answer_beats_claudes_when_runs_overlap(self):
        sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
        import guidance
        self.backlog(1)
        base = {"rules": [], "questions": self.data()["questions"]}
        mine = json.loads(json.dumps(base))
        mine["questions"][0].update(status="settled", answer="A", basis="b", settled="t")
        his = json.loads(json.dumps(base))
        his["questions"][0].update(status="answered", answer="B", answered="t")
        for a, b, want in ((mine, his, "B"), (his, mine, "B"), (base, mine, "A"),
                           (mine, base, "A")):
            self.assertEqual(guidance.merge_data(base, a, b)["questions"][0]["answer"], want)

    def items_dir(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        return d

    @staticmethod
    def own(*ids, **kw):
        return [dict({"title": "Q%d: a question?" % i}, **kw) for i in ids]

    def test_pick_cards_caps_new_cards_per_run(self):
        self.backlog(251)
        ids, waiting, _ = self.pick()
        self.assertEqual(ids, ["Q%d" % i for i in range(251, 236, -1)])
        self.assertEqual(waiting, 236)

    def test_pick_cards_caps_open_cards(self):
        self.backlog(60)
        ids, waiting, _ = self.pick(self.own(*range(1, 21)))
        self.assertEqual(ids, ["Q60", "Q59", "Q58", "Q57", "Q56"])
        self.assertEqual(waiting, 35)
        self.assertEqual(self.pick(self.own(*range(1, 31)))[0], [])

    def test_pick_cards_order_and_no_repeats(self):
        self.backlog(30, answered={7})
        items = self.own(30) + self.own(29, 2, status="expired")
        ids, _, _ = self.pick(items, "--first", "q5,Q7,Q3,Q5,Q2")
        self.assertEqual(ids[:3], ["Q5", "Q3", "Q28"])
        self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse({"Q2", "Q7", "Q29", "Q30"} & set(ids))

    def test_pick_cards_first_takes_bare_numbers(self):
        self.backlog(30)
        self.assertEqual(self.pick((), "--first", "5, 003 q4,Q2")[0][:4],
                         ["Q5", "Q3", "Q4", "Q2"])

    def test_pick_cards_first_rejects_unknown_ids(self):
        self.backlog(30)
        for bad in ("Q5,Q99", "99", "G5", "Q5;Q3"):
            with self.assertRaisesRegex(AssertionError, "no such question"):
                self.pick((), "--first", bad)

    def test_pick_cards_a_bundled_question_has_no_card_yet(self):
        self.backlog(60, answered={12})
        ids, _, bundles = self.pick([
            {"id": "late", "title": "Open questions Q10 to Q12 and Q3", "dates": ["2027-02-01"]},
            {"id": "soon", "kind": "you", "title": "Confirm the trip", "dates": ["2026-12-27"],
             "proposal": "Answer Q8 and I add it. Also Q9."},
            {"title": "Pick a trip (Q20)"}], "--first", "Q40")
        self.assertEqual(ids[:7], ["Q40", "Q8", "Q9", "Q10", "Q11", "Q3", "Q60"])
        self.assertNotIn("Q20", ids)
        self.assertEqual([(b["id"], b["ready"]) for b in bundles],
                         [("soon", True), ("late", True)])

    def test_pick_cards_bundle_waits_for_room(self):
        self.backlog(60)
        bundle = {"id": "b", "title": "Q31/Q32/Q33: three things"}
        ids, _, bundles = self.pick(self.own(*range(1, 24)) + [bundle])
        self.assertEqual(ids, ["Q31", "Q32"])
        self.assertEqual((bundles[0]["ready"], bundles[0]["waiting"]), (False, ["Q33"]))
        # The next run: two are carded, one of those is answered, so the last one fits.
        ids, _, bundles = self.pick(self.own(*range(1, 23)) + self.own(31)
                                    + self.own(32, status="applied") + [bundle])
        self.assertEqual(ids[0], "Q33")
        self.assertTrue(bundles[0]["ready"])

    def test_pick_cards_ignores_closed_bundles_and_mentions_in_why(self):
        self.backlog(5)
        _, _, bundles = self.pick([
            {"title": "Q1/Q2: two things", "status": "applied"},
            {"kind": "you", "title": "Forward the confirmation", "why": "Q3 and Q4 wait on it."}])
        self.assertEqual(bundles, [])

    def test_pick_cards_closed_bundles_leave_no_question_behind(self):
        self.backlog(40, answered={4})
        items = [
            {"id": "old", "kind": "you", "title": "Answer Q2 and Q3", "status": "applied",
             "dates": ["2026-12-06"]},
            {"id": "new", "kind": "you", "title": "Answer Q4, Q5 and Q6", "status": "expired",
             "dates": ["2026-12-13"]},
            {"id": "live", "kind": "you", "title": "Answer Q8 and Q9"}] + self.own(6, status="ignored")
        ids, _, bundles = self.pick(items, "--first", "Q7")
        self.assertEqual(ids[:7], ["Q7", "Q8", "Q9", "Q5", "Q2", "Q3", "Q40"])
        self.assertNotIn("Q6", ids)  # it had a card of its own
        self.assertEqual([b["id"] for b in bundles], ["live"])

    def test_pick_cards_rejects_a_file_that_is_not_the_items(self):
        self.backlog(3)
        path = os.path.join(self.items_dir(), "bad.json")
        for text in ('{"count": 386, "nextCursor": ""}', "saved to a file"):
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
            with self.assertRaisesRegex(AssertionError, "not a saved copy"):
                self.g("pick-cards", "--json", "--items", path)

    def day_cards(self, *items):
        path = os.path.join(self.items_dir(), "items.jsonl")
        with open(path, "w", encoding="utf-8") as fh:
            for item in items:
                item = dict({"status": "open", "kind": "you", "category": "conflict"}, **item)
                fh.write(json.dumps({"id": item.pop("id"), "data": item}) + "\n")
        return json.loads(self.g("day-cards", "--items", path))

    def test_day_cards_puts_one_days_conflicts_on_one_card(self):
        jan4 = {"dates": ["2027-01-04"], "why": "You are away."}
        out = self.day_cards(
            dict(jan4, id="a1", title="Board call", proposal="Keep, move or skip.",
                 eventIds=["e1"]),
            dict(jan4, id="a2", title="Team meeting", proposal="Keep, move or skip.",
                 eventIds=["e2", "e1"], options=[{"id": "keep", "text": "Keep"}]),
            dict(jan4, id="q", kind="question", title="Q9: a conflict rule?"),
            dict(jan4, id="t", category="travel", title="Add a flight"),
            dict(jan4, id="old", title="Settled", status="applied"),
            {"id": "b", "title": "Alone that day", "dates": ["2027-01-05"]},
            {"id": "wide", "title": "Two days", "dates": ["2027-01-06", "2027-01-07"]})
        self.assertEqual(out["split"], [{"id": "wide", "title": "Two days",
                                         "dates": ["2027-01-06", "2027-01-07"]}])
        self.assertEqual(len(out["merge"]), 1)
        m = out["merge"][0]
        self.assertEqual((m["id"], m["close"]), ("day-2027-01-04-conflicts", ["a1", "a2"]))
        card = m["write"]
        self.assertEqual(card["title"], "Mon Jan 4: 2 conflicts")
        self.assertEqual((card["dates"], card["kind"], card["status"], card["choice"]),
                         (["2027-01-04"], "calendar", "open", None))
        self.assertEqual([p["text"] for p in card["parts"]],
                         ["Board call: Keep, move or skip.", "Team meeting: Keep, move or skip."])
        self.assertEqual(card["parts"][1]["options"], [{"id": "keep", "text": "Keep"}])
        self.assertEqual((card["eventIds"], card["why"]), (["e1", "e2"], "You are away."))

    def test_day_cards_adds_to_the_days_card(self):
        day = {"dates": ["2027-01-04"]}
        base = dict(day, id="day-2027-01-04-conflicts", kind="calendar",
                    title="Mon Jan 4: 2 conflicts", parts=[{"id": "a1", "text": "One"},
                                                         {"id": "a2", "text": "Two"}])
        new = dict(day, id="n1", title="Three", proposal="Pick.")
        m = self.day_cards(base, new)["merge"][0]
        self.assertEqual((m["id"], m["close"]), (base["id"], ["n1"]))
        self.assertEqual([p["id"] for p in m["write"]["parts"]], ["a1", "a2", "n1"])
        self.assertEqual(m["write"]["title"], "Mon Jan 4: 3 conflicts")
        self.assertEqual(self.day_cards(base)["merge"], [])  # nothing new: left alone
        # already decided: later conflicts get a card of their own, never the decided one's ID
        m = self.day_cards(dict(base, status="queued"), new, dict(new, id="n2"))["merge"][0]
        self.assertEqual((m["id"], m["close"]), (base["id"] + "-2", ["n1", "n2"]))


if __name__ == "__main__":
    unittest.main()
