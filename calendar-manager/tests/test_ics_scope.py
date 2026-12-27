"""ics_scope.py: does a cancellation cover one date or the whole series?"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import ics_scope as ics  # noqa: E402

ZONE = """BEGIN:VTIMEZONE
TZID:Eastern Standard Time
BEGIN:STANDARD
DTSTART:16010101T020000
RRULE:FREQ=YEARLY;INTERVAL=1;BYDAY=1SU;BYMONTH=11
END:STANDARD
END:VTIMEZONE
"""


def cal(*bodies, method="CANCEL"):
    blocks = "".join("BEGIN:VEVENT\nUID:u1\nSUMMARY:Weekly sync\n%s\nEND:VEVENT\n" % b
                     for b in bodies)
    return ("BEGIN:VCALENDAR\nMETHOD:%s\n%s%sEND:VCALENDAR\n" % (method, ZONE, blocks)
            ).replace("\n", "\r\n")


START = "DTSTART;TZID=Eastern Standard Time:20270104T140000"
ONE = "RECURRENCE-ID;TZID=Eastern Standard Time:20270104T140000"


class ScopeTest(unittest.TestCase):
    def test_one_date(self):
        # the time zone's own RRULE must not read as a series
        got = ics.scope(cal(START + "\n" + ONE))
        self.assertEqual((got["method"], got["scope"], got["dates"]),
                         ("CANCEL", "dates", ["2027-01-04"]))

    def test_several_dates(self):
        other = ONE.replace("20270104", "20270111")
        self.assertEqual(ics.scope(cal(ONE, other))["dates"], ["2027-01-04", "2027-01-11"])

    def test_series_and_whole_event(self):
        self.assertEqual(ics.scope(cal(START + "\nRRULE:FREQ=WEEKLY"))["scope"], "series")
        self.assertEqual(ics.scope(cal(START + "\nRRULE:FREQ=WEEKLY", ONE))["scope"], "series")
        self.assertEqual(ics.scope(cal(START))["scope"], "whole_event")

    def test_from_a_date_on(self):
        got = ics.scope(cal("RECURRENCE-ID;RANGE=THISANDFUTURE:20270104T190000Z"))
        self.assertEqual(got["scope"], "from_date_on")

    def test_folded_lines_quotes_and_alarms(self):
        body = ('ORGANIZER;CN="Team: Ops":mailto:a@example.com\nRECURRENCE-ID;TZID=Eastern\n'
                "  Standard Time:20270104T140000\nBEGIN:VALARM\nRRULE:X\nEND:VALARM")
        self.assertEqual(ics.scope(cal(body))["scope"], "dates")

    def test_unreadable_is_an_error_not_a_guess(self):
        for bad in ("", "hello", cal(), cal("RECURRENCE-ID:soon")):
            with self.assertRaises(ValueError):
                ics.scope(bad)


if __name__ == "__main__":
    unittest.main()
