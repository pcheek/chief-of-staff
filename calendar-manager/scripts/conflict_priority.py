#!/usr/bin/env python3
"""Rank the events in a calendar conflict, so only the highest-priority one keeps its color. Stdlib only.

conflict-scanner used to color EVERY event in a conflict Tomato (11). Paul's rule now: in a conflict, exactly one
event stays in its original color (the one he will go ahead with), and every other event is flagged Tomato. When a
flagged event stops conflicting it goes back to the color it had before, which the conflict ledger recorded.

Priority, highest first (Paul, 2026-12-19):
    1 family            dinner with Kyla and Cora, evening routine, date night, school, Callie's invites
    2 teaching and speaking (usually Banana, 5)
    3 meetings with external parties (clients, prospects, partners, students, recruiting)
    4 meetings with the team (1:1s, team projects)
    5 anything else
Within one tier the event booked first (earliest `created`) keeps its color, then the earlier start, then the id.
An event that has already started cannot be recolored, so it is never flagged, but it still ranks by its
priority: a started low-priority event does not win just for having started. An event marked `fixed` (a Graphite DNS
block, an out-of-office entry) is never flagged and never a loser.

    conflict_priority.py rank --in conflicts.json
    conflict_priority.py plan --in conflicts.json [--started ID,ID]

conflicts.json is a list of conflicts: {"kind": "overlap|travel|dns|wrong_hour|ooo",
"events": [{"id", "title", "start", "created", "priority", "organizer", "color", "started", "fixed"}]}, where
`priority` is Clef's verdict on the `priority` question (family, teaching_speaking, external, student, recruiting,
team_one_on_one, team_project, other). `rank` prints, per conflict, its winner and losers. `plan` also reads the
conflict ledger and prints what to flag, what to return to its original color and what to release:

    {"conflicts": [{"key", "kind", "keep": {"event", "tier", "why"}, "flag": [ids]}],
     "restore": [{"event", "color", "title"}],      # was flagged, no longer a loser: set colorId to `color` ("" = default)
     "release": [ids]}                              # ledger records to drop: after restoring, or with nothing to restore

`plan` only reads. The agent flags, restores and releases through conflict_flags.py. Exit codes: 0 done, 2 bad input.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import conflict_flags as cf  # noqa: E402

TIERS = {"family": 1, "teaching_speaking": 2, "external": 3, "student": 3, "recruiting": 3,
         "team_one_on_one": 4, "team_project": 4, "other": 5}
CALLIE = "calliemcheek@gmail.com"
FAR = "9999-12-31T23:59:59Z"


def tier(event):
    if CALLIE in str(event.get("organizer") or "").lower():
        return 1
    return TIERS.get(str(event.get("priority") or "other").strip().lower(), 5)


def sort_key(event):
    return (tier(event), event.get("created") or FAR, event.get("start") or FAR, str(event.get("id")))


def resolve(conflict):
    """Return (keep, flag): the event that stays as it is, and the events to flag."""
    events = conflict["events"]
    fixed = [e for e in events if e.get("fixed")]
    flaggable = [e for e in events if not e.get("fixed")]
    if not flaggable:
        return None, []
    if fixed:
        # an event booked over a DNS block or inside out-of-office time: the fixed thing wins, the event is flagged
        # (an already-started one cannot be changed)
        return None, [e for e in flaggable if not e.get("started")]
    if len(flaggable) == 1:
        return None, [flaggable[0]] if not flaggable[0].get("started") else []
    ordered = sorted(flaggable, key=sort_key)
    keep = ordered[0]
    why = "tier %d" % tier(keep)
    return (keep, why), [e for e in ordered[1:] if not e.get("started")]


def rank(conflicts):
    out = []
    for c in conflicts:
        events = c["events"]
        key = cf.conflict_key(c["kind"], ",".join(str(e["id"]) for e in events))
        res, flag = resolve(c)
        keep = None
        if res:
            e, why = res
            keep = {"event": e["id"], "title": e.get("title"), "tier": tier(e), "why": why}
        out.append({"key": key, "kind": c["kind"], "keep": keep, "flag": [e["id"] for e in flag],
                    "events": ",".join(str(e["id"]) for e in events)})
    return out


def plan(conflicts, started=()):
    started = {str(s) for s in started}
    for c in conflicts:
        for e in c["events"]:
            if str(e["id"]) in started:
                e["started"] = True
    ranked = rank(conflicts)
    losers = {eid for r in ranked for eid in r["flag"]}
    restore, release = [], []
    d = cf.ledger_dir()
    records = []
    if os.path.isdir(d):
        for name in sorted(os.listdir(d)):
            if name.endswith(".json"):
                try:
                    with open(os.path.join(d, name), encoding="utf-8") as fh:
                        records.append(json.load(fh))
                except (OSError, ValueError):
                    pass
    for rec in records:
        eid = rec.get("event")
        if not eid or eid in losers:
            continue
        if rec.get("status") == "flagged" and eid not in started:
            orig = rec.get("original_color", "none")
            restore.append({"event": eid, "color": "" if orig in ("none", "") else orig, "title": rec.get("title")})
        release.append(eid)
    return {"conflicts": ranked, "restore": restore, "release": release}


def load(path):
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, list):
        raise ValueError("expected a JSON list of conflicts")
    for c in data:
        if not isinstance(c, dict) or "kind" not in c or not isinstance(c.get("events"), list) or not c["events"]:
            raise ValueError("every conflict needs a kind and a non-empty events list")
        for e in c["events"]:
            if not isinstance(e, dict) or "id" not in e:
                raise ValueError("every event needs an id")
    return data


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("rank", "plan"):
        p = sub.add_parser(name)
        p.add_argument("--in", dest="src", required=True)
        if name == "plan":
            p.add_argument("--started", default="")
    a = ap.parse_args(argv)
    try:
        conflicts = load(a.src)
        result = rank(conflicts) if a.cmd == "rank" else plan(conflicts, [x for x in a.started.split(",") if x])
    except (OSError, ValueError) as exc:
        print("bad input: %s" % exc, file=sys.stderr)
        return 2
    print(json.dumps(result, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
