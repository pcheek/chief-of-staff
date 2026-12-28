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


class AskedDaysTest(unittest.TestCase):
    def test_separate_days_in_the_asking_sentence(self):
        for text in ("When do you leave for the flights on Mon Mar 1 and Tue Mar 9, and from where?",
                     "Are the talk (Mar 1, 9:00am) and the lunch (Mar 9, noon) in person?"):
            self.assertEqual(cc.asked_days(text), ["Mar 1", "Mar 9"], text)

    def test_one_day_a_range_or_background_is_fine(self):
        for text in ("When do you leave for the Mar 1 flight?",
                     "Where are you Mar 1 to 4?", "Where are you Mar 1 to Mar 4?",
                     "Is the Mar 1 dinner on? It moved from Mar 1 at noon.",
                     "The invite came Feb 20 for Mar 9. Is it in person?", "", None):
            self.assertEqual(cc.asked_days(text), [], text)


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


class OneThingTest(unittest.TestCase):
    def check(self, **item):
        return cc.problems(dict({"status": "open", "kind": "calendar", "title": "Pick a time"}, **item),
                           MEMORY)

    def test_one_question_per_card(self):
        self.assertEqual(len(self.check(kind="question", title="Q1/Q2/Q3: dinner, demo, drive")), 1)
        for ok in ("Q1: is dinner settled?", "Q1: plan for Q4 2026?", "Q1: dinner (Q1)"):
            self.assertEqual(self.check(kind="question", title=ok), [], ok)

    DRAFT = {"to": ["dana@example.com"], "subject": "Re: Demo", "body": "Tue 1:00pm ET works.",
             "replyToMessageId": "m1"}

    def test_there_are_no_to_do_cards(self):
        self.assertEqual(len(self.check(kind="you")), 1)
        self.assertEqual(self.check(kind="you", status="expired"), [])  # closing an old one
        for text in ("Reply to Dana with a time", "Ask Dana to move the 7:00am pickup.",
                     "Skip it: tell Sam you can't make it", "Decline the board call",
                     "Move the gym to 5pm and ask Dana to start later",
                     "Confirm the room", "Have Dana move it", "Send it yourself",
                     "Riley saves a draft to Dana", "Riley emails Dana the new time"):
            self.assertEqual(len(self.check(proposal=text)), 1, text)
            self.assertEqual(self.check(proposal=text, draft=self.DRAFT), [], text)
            option = {"id": "a", "text": text}
            keep = {"id": "b", "text": "Leave it as it is"}
            self.assertEqual(len(self.check(options=[option, keep])), 1, text)
            self.assertEqual(self.check(options=[dict(option, draft=self.DRAFT), keep]), [], text)
            self.assertEqual(len(self.check(parts=[{"id": "p", "text": "x",
                                                    "options": [option, keep]}])), 1, text)
        for ok in ("Riley moves the gym to 5pm.", "Keep the board call and skip the gym",
                   "Move the 2pm call to 3pm", "Riley writes a NOTE on the day",
                   "Create 'Hold: Message review'", "Leave it. The email says 1:00pm.",
                   "Riley accepts the invite on Yes.", "Call it Travel: Lisbon"):
            self.assertEqual(self.check(proposal=ok), [], ok)

    def test_a_draft_is_finished(self):
        ok = self.DRAFT
        self.assertEqual(self.check(draft=ok), [])
        self.assertEqual(self.check(draft=dict(ok, cc=["sam@example.com"])), [])
        for bad in (dict(ok, to=[]), dict(ok, to="dana@example.com"), dict(ok, to=["Dana"]),
                    dict(ok, cc=["Sam"]), dict(ok, body=" "), dict(ok, subject=None),
                    dict(ok, body="Tue at [time] works"), dict(ok, body="Tue works \u2014 thanks"),
                    "Tue works"):
            self.assertEqual(len(self.check(draft=bad)), 1, bad)
        self.assertTrue(self.check(kind="question", draft=ok))
        two = [{"id": "a", "text": "Yes"}, {"id": "b", "text": "No"}]
        self.assertTrue(self.check(options=two, draft=ok))  # a pick would never reach it

    def test_a_second_subject(self):
        self.assertEqual(len(self.check(proposal="Pick a time. Separately, open the other reply.")), 1)
        self.assertEqual(self.check(proposal="The two rooms are booked separately, as usual."), [])

    def test_never_a_meet_link_chore(self):
        for text in ("Remove the Meet link from Travel: Lisbon", "Turn off auto-Meet in settings",
                     "Start it Monday and remove the auto-added Google Meet link.",
                     "Take the Meet link off Travel: Lisbon", "Turn off Google Meet for Riley",
                     "Remove Google Meet from the event"):
            self.assertEqual(len(self.check(proposal=text)), 1, text)
            self.assertEqual(len(self.check(title=text)), 1, text)
        for ok in ("Take the meeting off Monday", "Join by the Google Meet link",
                   "Move it. The Meet link stays.",
                   "Take the Google Meet call from the car", "Clear 3pm for the Google Meet with Dana",
                   "Drop the Google Meet at 3pm and keep the board call",
                   "Turn the 2pm into a Google Meet", "Clearly the Google Meet link works",
                   "Take the call on the Google Meet link", "Drop the 2pm, join by the Meet link"):
            self.assertEqual(self.check(proposal=ok), [], ok)

    def test_a_delete_list_is_what_the_card_shows(self):
        night = {"eventId": "abc123_20270104T220000Z", "title": cc.AWAY_TITLE,
                 "start": "2027-01-04T17:00:00-05:00"}
        card = {"kind": "calendar", "title": "Delete one night?", "when": "Mon Jan 4 2027",
                "dates": ["2027-01-04"], "delete": [night]}

        def found(**over):
            return cc.problems(dict(card, **over), MEMORY)
        self.assertEqual(found(), [])
        self.assertEqual(found(delete=[]), [])
        hidden = dict(night, eventId="abc123_20270105T220000Z", start="2027-01-05T17:00:00-05:00")
        for over in ({"kind": "you"}, {"when": None}, {"delete": [night, hidden]},
                     {"delete": night["eventId"]},
                     {"delete": [dict(night, title="Board dinner")]},
                     {"delete": [dict(night, eventId="abc123")]},
                     {"delete": [], "options": [{"id": "a", "delete": [hidden]}]},
                     {"delete": [], "parts": [{"id": "a", "options": [
                         {"id": "b", "delete": [hidden]}]}]}):
            self.assertTrue(found(**over), over)

    def test_a_card_never_asks_paul_about_a_time_zone(self):
        for text in ("Confirm Q131 zone.", "Confirm the start and fix the zone on the event",
                     "What time and zone is Feb 4?", "Which time zone is Napa in?"):
            self.assertTrue(cc.problems({"kind": "calendar", "proposal": text}, MEMORY), text)
        for text in ("Riley moves it to 8:15am Pacific, the zone the agenda gives.",
                     "Move the 1:00pm ET (10:00am Pacific) call to 2:00pm ET.",
                     "Riley adds the time zone to the note."):
            self.assertEqual(cc.problems({"kind": "calendar", "proposal": text}, MEMORY), [], text)

    def test_finished_work_and_status_writes_pass(self):
        self.assertEqual(self.check(status="applied", title="Q1/Q2: closed"), [])
        self.assertEqual(cc.problems({"status": "applied", "applied": {"result": "Split"}}, MEMORY), [])


if __name__ == "__main__":
    unittest.main()
