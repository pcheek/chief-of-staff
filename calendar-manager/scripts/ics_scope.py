#!/usr/bin/env python3
"""What a calendar cancellation (or invite) file covers: single dates, or the whole event.

    ics_scope.py <file.ics>

Prints {"method", "scope", "uid", "title", "dates"}. `scope`:
  dates           only the dates listed: every VEVENT names one occurrence (RECURRENCE-ID)
  from_date_on    the listed date and every later one (RANGE=THISANDFUTURE)
  series          the whole recurring series (a VEVENT with an RRULE and no RECURRENCE-ID)
  whole_event     everything under this UID (no RECURRENCE-ID and no RRULE)
`dates` are the occurrences' original days as the file writes them, in the file's own time zone,
or the first day for series and whole_event. Exit 2 when the file can't be read as a calendar
file: then nothing is known, so don't guess.

An invite email's text never says whether one date or the series was cancelled. The file does.
Stdlib only.
"""
import json
import re
import sys


def events(text):
    """(method, [{name: (params, value)}]) with folded lines joined. Properties of nested blocks
    (alarms, time zones) are left out: a time zone has an RRULE of its own."""
    method, found, stack = None, [], []
    for line in re.sub(r"\r?\n[ \t]", "", text).splitlines():
        head, sep, value = line.partition(":")
        # a quoted parameter may hold a colon
        while sep and head.count('"') % 2:
            more, sep, value = value.partition(":")
            head += ":" + more
        if not sep:
            continue
        name, _, params = head.partition(";")
        name, value = name.strip().upper(), value.strip()
        if name == "BEGIN":
            stack.append(value.upper())
            if value.upper() == "VEVENT":
                found.append({})
        elif name == "END":
            if stack:
                stack.pop()
        elif name == "METHOD" and stack == ["VCALENDAR"]:
            method = value.upper()
        elif stack and stack[-1] == "VEVENT":
            found[-1].setdefault(name, (params.upper(), value))
    return method, found


def day(prop):
    m = re.match(r"(\d{4})(\d\d)(\d\d)", prop[1]) if prop else None
    return "-".join(m.groups()) if m else None


def scope(text):
    method, found = events(text)
    if not found:
        raise ValueError("no event in this file")
    whole = [e for e in found if "RECURRENCE-ID" not in e]
    if any("RRULE" in e for e in whole):
        kind, dates = "series", [day(e.get("DTSTART")) for e in whole]
    elif whole:
        kind, dates = "whole_event", [day(e.get("DTSTART")) for e in whole]
    else:
        later = any("THISANDFUTURE" in e["RECURRENCE-ID"][0] for e in found)
        kind = "from_date_on" if later else "dates"
        dates = [day(e["RECURRENCE-ID"]) for e in found]
    if kind in ("dates", "from_date_on") and None in dates:
        raise ValueError("an occurrence has no readable date")
    return {"method": method, "scope": kind, "uid": found[0].get("UID", ("", None))[1],
            "title": found[0].get("SUMMARY", ("", None))[1],
            "dates": sorted({d for d in dates if d})}


def main(argv):
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        with open(argv[0], encoding="utf-8-sig", errors="replace") as fh:
            print(json.dumps(scope(fh.read()), ensure_ascii=False))
    except (OSError, ValueError) as err:
        print("ics_scope: %s" % err, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
