"""card_check.py: a card's dates and claimed approvals."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import card_check as cc  # noqa: E402

MEMORY = {"rules": [{"id": "G12"}],
          "questions": [{"id": "Q49", "status": "answered"}, {"id": "Q178", "status": "open"}]}


class DatesTest(unittest.TestCase):
    def check(self, when, *dates):
        return cc.date_problems({"when": when, "dates": list(dates)})

    def test_every_day_named_must_be_listed(self):
        self.assertEqual(self.check("Mon Dec 28 2026 and Wed Jan 6 2027",
                                    "2026-12-28", "2027-01-06"), [])
        self.assertEqual(len(self.check("Mon Dec 28 2026 and Wed Jan 6 2027", "2026-12-28")), 1)
        self.assertEqual(len(self.check("Tue Dec 29, Wed Dec 30 or Thu Dec 31, 1:00-3:00pm ET",
                                        "2026-12-29")), 2)

    def test_both_ends_of_a_range(self):
        for when in ("Jan 8-10", "Jan 8 to 10", "January 8 through 10, 2027"):
            self.assertEqual(self.check(when, "2027-01-08", "2027-01-10"), [], when)
            self.assertEqual(len(self.check(when, "2027-01-08")), 1, when)

    def test_times_are_not_days(self):
        self.assertEqual(self.check("Fri Jan 8, 7:15am-5:00pm ET", "2027-01-08"), [])
        self.assertEqual(self.check("Fri Jan 8 to 5pm", "2027-01-08"), [])
        self.assertEqual(self.check("Any weekday, 1-3pm, with Marco 1 to 1"), [])

    def test_wrong_year(self):
        self.assertIn("Thursday", self.check("Fri Jan 8", "2026-01-08")[0])
        self.assertEqual(len(self.check("Jan 8 2027", "2026-01-08")), 1)
        self.assertEqual(len(self.check("Jan 8", "Jan 8")), 1)


class ClaimsTest(unittest.TestCase):
    def check(self, text, key="why"):
        return cc.claim_problems({key: text}, MEMORY)

    def test_a_claim_needs_a_recorded_decision(self):
        self.assertEqual(len(self.check("You approved moving both calls to 10:00am.")), 1)
        self.assertIn("Q178", self.check("Paul already approved this (Q178).")[0])
        self.assertEqual(len(self.check("Rule G12 applies. This was approved by Paul.")), 1)
        for ok in ("You approved this (Q49).", "Paul decided it in G12.",
                   "You approved this on 2026-12-24-daily-0356-02."):
            self.assertEqual(self.check(ok), [], ok)

    def test_plain_text_passes(self):
        for ok in ("If you approved the move, Riley writes it.", "Proposed: move both calls.",
                   "The board approved the budget.", None):
            self.assertEqual(self.check(ok), [], ok)

    def test_parts_and_options_are_read(self):
        text = "You've approved the skip."
        self.assertEqual(len(self.check([{"text": text}], "options")), 1)
        self.assertEqual(len(self.check([{"text": "x", "options": [{"text": text}]}], "parts")), 1)


if __name__ == "__main__":
    unittest.main()
