#!/usr/bin/env python3
"""Ledger of the conflict flags conflict-scanner puts on Paul's calendar.

conflict-scanner colors conflicting events Tomato (11), Paul's FLAG color. This ledger
remembers each flag so that:

  * a flag Paul resets by hand (he's managing that conflict outside Google Calendar) is
    never put back while the same conflict stands, and
  * when a conflict goes away, the agent knows which events it flagged and can return them
    to their proper color.

One small JSON file per event in <memory folder>/conflict-flags/<eventId>.json, so two runs
touching different events never collide when the memory repo syncs.

    conflict_flags.py decide  --event ID --kind KIND --events ID1,ID2 --current-color C
    conflict_flags.py flag    --event ID --kind KIND --events ID1,ID2 --original-color C
                              [--title T] [--start ISO]
    conflict_flags.py release --event ID
    conflict_flags.py list    [--ids]

decide prints {"action": ...}:
    flag             no flag for this conflict yet: set colorId 11, then run `flag`
    already_flagged  flagged earlier and still Tomato: nothing to do
    skip             Paul changed the flag's color by hand, now or before: leave the event
                     alone while this conflict stands (the record becomes paul_managed)

A conflict is identified by its kind plus the sorted ids of every event in it. A
different conflict on the same event (another meeting overlaps it, or a new kind) is new
and gets flagged even if Paul managed the old one.

Colors are Google colorIds as strings; "none" means the calendar default.
Stdlib only.
"""
import argparse
import datetime as dt
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cm_paths  # noqa: E402

FLAG_COLOR = "11"
DIR_NAME = "conflict-flags"


def ledger_dir():
    return os.path.join(cm_paths.resolve_home(), DIR_NAME)


def safe(event_id):
    return re.sub(r"[^A-Za-z0-9_.@-]", "_", str(event_id))[:200]


def path_for(event_id):
    return os.path.join(ledger_dir(), safe(event_id) + ".json")


def color(value):
    v = str(value if value is not None else "").strip().lower()
    return "none" if v in ("", "none", "null", "0", "default") else v


def conflict_key(kind, events):
    ids = sorted({e.strip() for e in str(events).split(",") if e.strip()})
    return "%s:%s" % (kind.strip().lower(), ",".join(ids))


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def load(event_id):
    try:
        with open(path_for(event_id), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def save(rec):
    os.makedirs(ledger_dir(), exist_ok=True)
    path = path_for(rec["event"])
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(rec, fh, indent=1, sort_keys=True)
        fh.write("\n")
    os.replace(tmp, path)


def out(obj):
    print(json.dumps(obj, sort_keys=True))


def cmd_decide(a):
    key = conflict_key(a.kind, a.events)
    rec = load(a.event)
    current = color(a.current_color)
    if not rec or rec.get("conflict") != key:
        return out({"action": "flag", "conflict": key})
    if rec.get("status") == "paul_managed":
        return out({"action": "skip", "conflict": key, "reason": "Paul reset this flag"})
    if current == FLAG_COLOR:
        return out({"action": "already_flagged", "conflict": key})
    rec.update(status="paul_managed", paul_color=current, paul_reset_seen=now())
    save(rec)
    return out({"action": "skip", "conflict": key, "reason": "Paul reset this flag"})


def cmd_flag(a):
    key = conflict_key(a.kind, a.events)
    prev = load(a.event)
    if prev and prev.get("conflict") == key and prev.get("status") == "paul_managed":
        sys.exit("refusing: Paul reset the flag on %s for this conflict" % a.event)
    original = color(a.original_color)
    if original == FLAG_COLOR and prev:
        original = prev.get("original_color", "none")
    rec = {"event": a.event, "conflict": key, "status": "flagged",
           "original_color": original, "flagged_at": now()}
    if a.title:
        rec["title"] = a.title
    if a.start:
        rec["start"] = a.start
    save(rec)
    out({"recorded": a.event, "conflict": key})


def cmd_release(a):
    rec = load(a.event)
    if rec is None:
        return out({"released": None})
    os.remove(path_for(a.event))
    out({"released": rec})


def cmd_list(a):
    d = ledger_dir()
    recs = []
    if os.path.isdir(d):
        for name in sorted(os.listdir(d)):
            if name.endswith(".json"):
                try:
                    with open(os.path.join(d, name), encoding="utf-8") as fh:
                        recs.append(json.load(fh))
                except (OSError, ValueError):
                    pass
    if a.ids:
        print("\n".join(r["event"] for r in recs if "event" in r))
    else:
        print(json.dumps(recs, indent=1, sort_keys=True))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("decide")
    d.add_argument("--event", required=True)
    d.add_argument("--kind", required=True)
    d.add_argument("--events", required=True)
    d.add_argument("--current-color", default="none")
    f = sub.add_parser("flag")
    f.add_argument("--event", required=True)
    f.add_argument("--kind", required=True)
    f.add_argument("--events", required=True)
    f.add_argument("--original-color", default="none")
    f.add_argument("--title")
    f.add_argument("--start")
    r = sub.add_parser("release")
    r.add_argument("--event", required=True)
    li = sub.add_parser("list")
    li.add_argument("--ids", action="store_true")
    a = p.parse_args(argv)
    {"decide": cmd_decide, "flag": cmd_flag, "release": cmd_release, "list": cmd_list}[a.cmd](a)


if __name__ == "__main__":
    main()
