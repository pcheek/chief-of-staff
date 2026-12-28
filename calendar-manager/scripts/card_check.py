#!/usr/bin/env python3
"""What the guard checks on a card's text before it reaches Paul's page. Pure functions.

These mistakes kept reaching the page although the run skill forbids them, so code catches them:
a `dates` list that leaves out days the card's own `when` names (the page links and expires a
card by `dates`), a card saying Paul approved something with no decision behind it, one card
holding several unrelated things, and a card asking Paul to take a Meet link off an event.
It also refuses a card that asks Paul about a time zone, which Claude works out itself.
A card whose Yes deletes something is held to the same rules as the delete itself.
There are no to-do cards: every card says what Riley does on Yes, and anything that means
writing to someone carries the full message in `draft`, which a Yes saves in Gmail.

Stdlib only.
"""
import datetime as dt
import re

MONTHS = {m: n for n, m in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
DAYS = "mon tue wed thu fri sat sun".split()
DAY = re.compile(
    r"(?:\b(?P<wd>mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,?\s+)?"
    r"\b(?P<mon>jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"
    r"(?:uary|ruary|ch|il|e|y|ust|t(?:ember)?|ober|ember)?\.?\s+"
    r"(?P<day>\d{1,2})(?![\d:])"
    r"(?:\s*(?:-|\u2013|to|through)\s*(?P<end>\d{1,2})(?![\d:]|\s*[ap]\.?m))?"
    r"(?:,?\s+(?P<year>20\d\d))?", re.I)
WHO = r"(?:you|paul)"
VERB = r"(?:approved|decided|okayed|signed off on|said yes to)"
CLAIM = re.compile(
    r"(?P<cond>\b(?:if|once|when|until|unless|whether)\s+)?"
    r"(?:\b%s(?:['\u2019]ve|\s+have|\s+has)?(?:\s+already)?\s+%s\b|\b%s\s+by\s+%s\b)"
    % (WHO, VERB, VERB, WHO), re.I)
QUESTION = re.compile(r"\bQ\d+\b(?!\s+20\d\d)", re.I)  # "Q4 2026" is a quarter
ASIDE = re.compile(r"(?:^|[.;!?]\s+)(?:also,\s+)?separately,", re.I)
# Taking the link off, not the call itself: "Take the Google Meet call from the car" is fine.
MEET_LINK = r"(?:(?:google[ -])?meet[ -](?:video[ -])?(?:link|conferenc\w*)|auto-?meet)"
MEET = re.compile(
    r"\b(?:remov(?:e|es|ed|ing)|delet(?:e|es|ed|ing)|strip(?:s|ped|ping)?|clear(?:s|ed|ing)?"
    r"|drop(?:s|ped|ping)?)\b[^,.;!?]{0,60}\b%(link)s"
    r"|\b(?:remov(?:e|es|ed|ing)|delet(?:e|es|ed|ing)|strip(?:s|ped|ping)?|tak(?:e|es|ing))\b"
    r"[^,.;!?]{0,60}\bgoogle[ -]meet\s+(?:off\b|(?:from|on)\s+(?:the|this|that|its?|travel:))"
    r"|\btak(?:e|es|ing)\b[^,.;!?]{0,60}\b%(link)s\s+(?:off|out)\b"
    r"|\bturn(?:s|ed|ing)?\s+off\b[^,.;!?]{0,60}\b(?:google[ -]meet|%(link)s)"
    % {"link": MEET_LINK}, re.I)
ZONE_ASK = re.compile(
    r"\b(?:confirm|verify|which|what|check|clarify|tell (?:me|riley|us))\b[^.?!;]{0,60}"
    r"\b(?:time[- ]?)?zones?\b", re.I)
# A part or option that hands Paul the writing: "Ask Dana to move it", "Reply to Sam", "Decline it".
HANDOFF = re.compile(
    r"(?:^|[.:;]\s+|\b(?:[Tt]hen|and)\s+|\b(?:Riley|You|you)\s+)"
    r"(?:(?:Ask|ask|Tell|tell|Email|email|Notify|notify|Remind|remind)s?"
    r"\s+(?!(?:you|Paul|from|thread|chain|says?|shows?|is|was|about)\b)\w"
    r"|(?:Reply|reply|Replies|replies|(?:Write|write)s?\s+(?:to|back)|Forward|forward|Forwards|forwards"
    r"|RSVP)\b|(?:Decline|decline)s?\b|(?:Phone|phone|Text|text|Call|call"
    r"|Message|message)s?\s+(?:him|her|them|[A-Z]\w+\s+to)\b)"
    r"|^(?:Confirm|Decide|Settle|Say|Have|Respond|Answer)\b|^Accept\s+(?!the\s+(?:overlap|conflict))"
    r"|\byourself\b")
DRAFT_CLAIM = re.compile(r"\b(?:sav|writ|put|leav|creat)(?:e|es|s)?\s+(?:a|the|this|that)\s+"
                         r"(?:[\w']+\s+){0,2}(?:draft|reply|email|note\s+to)\b", re.I)
ADDRESS = re.compile(r"[^@\s<>,;]+@[^@\s<>,;]+\.[a-z]{2,}\Z", re.I)
BLANK = re.compile(r"\[[^\]\n]{2,60}\]|\{\{?[^}\n]+\}|\bTBD\b|\bXX+\b")
DASHES = re.compile("[\u2013\u2014]|--")
AWAY_TITLE = "Evening Routine (away: delete)"
ONE_NIGHT = re.compile(r"[^_]+_\d{8}(?:T\d{6}Z)?\Z")  # a series' own ID has no such date
ITEM_ID = re.compile(r"\b(?:day-)?20\d\d-\d\d-\d\d-[a-z0-9][\w-]*", re.I)


def date_problems(item):
    """Days named in `when` that `dates` leaves out, and weekdays that don't match."""
    dates = []
    for d in item.get("dates") or []:
        try:
            dates.append(dt.date.fromisoformat(str(d)))
        except ValueError:
            return ["`dates` entry %r is not YYYY-MM-DD" % (d,)]
    problems = []
    for m in DAY.finditer(str(item.get("when") or "")):
        month = MONTHS[m["mon"].lower()]
        for n, day in enumerate((m["day"], m["end"])):
            if not day:
                continue
            same = [d for d in dates if (d.month, d.day) == (month, int(day))
                    and (not m["year"] or d.year == int(m["year"]))]
            if not same:
                problems.append("`when` names %s %s%s but `dates` has no such day" % (
                    m["mon"].title(), day, " " + m["year"] if m["year"] else ""))
            elif n == 0 and m["wd"] and \
                    all(DAYS[d.weekday()] != m["wd"].lower() for d in same):
                problems.append("`when` says %s but %s is a %s (wrong year or weekday)" % (
                    m[0].strip(), same[0], same[0].strftime("%A")))
    return list(dict.fromkeys(problems))


def asked_days(question):
    """The separate days one asking sentence names, when there are two or more. A range
    ("Jan 4 to 7", "Jan 4 to Jan 7") is one stretch, and background sentences don't count."""
    for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", question or ""):
        if not sentence.rstrip(" )\"'").endswith("?"):
            continue
        found, end = [], None
        for m in DAY.finditer(sentence):
            joined = end is not None and re.fullmatch(
                r"\s*(?:-|\u2013|to|through)\s*", sentence[end:m.start()], re.I)
            end = m.end()
            name = "%s %s" % (m["mon"].title(), int(m["day"]))
            if not joined and name not in found:
                found.append(name)
        if len(found) > 1:
            return found
    return []


def card_texts(item):
    for key in ("title", "proposal", "why"):
        yield item.get(key)
    for key in ("parts", "options"):
        for part in item.get(key) or []:
            if isinstance(part, dict):
                yield part.get("text")
                yield from (o.get("text") for o in part.get("options") or []
                            if isinstance(o, dict))


def claim_problems(item, memory):
    """Sentences saying Paul approved something that cite no decision: a rule (G12), a question
    he answered (Q49) or the item he decided. An open question is not a decision."""
    rules = {str(r.get("id")).upper() for r in memory.get("rules") or []}
    answered = {str(q.get("id")).upper() for q in memory.get("questions") or []
                if q.get("status") == "answered"}
    problems = []
    for text in card_texts(item):
        for sentence in re.split(r"(?<=[.!?;])\s+|\n", text if isinstance(text, str) else ""):
            if all(m["cond"] for m in CLAIM.finditer(sentence)):
                continue
            cited = {c.upper() for c in re.findall(r"\b[GQ]\d+\b", sentence)}
            if cited & (rules | answered) or ITEM_ID.search(sentence):
                continue
            problems.append("%r cites no decision of Paul's%s" % (
                sentence.strip()[:140],
                " (%s: not answered)" % ", ".join(sorted(cited)) if cited else ""))
    return problems


def bundle_problems(item):
    """Signs that one card holds several things. Each needs a card of its own."""
    problems = []
    asked = {c.upper() for c in QUESTION.findall(str(item.get("title") or ""))}
    if len(asked) > 1:
        problems.append("the title names %s: one card per question" % ", ".join(sorted(asked)))
    if any(ASIDE.search(text) for text in card_texts(item) if isinstance(text, str)):
        problems.append("\"Separately\" starts a second subject: give it its own card or drop it")
    return problems


def holders(item):
    """Everything Paul can say Yes to: the options where there are any, else the parts, else
    the card itself."""
    top = [p for p in item.get("parts") or [] if isinstance(p, dict)] or [item]
    for h in top:
        options = [o for o in h.get("options") or [] if isinstance(o, dict)]
        yield from options or [h]


def draft_problems(item):
    """Paul's Yes saves a message exactly as the card shows it, so it has to be finished."""
    everything = [item] + [p for p in item.get("parts") or [] if isinstance(p, dict)]
    everything += [o for h in list(everything) for o in h.get("options") or []
                   if isinstance(o, dict)]
    decided = [id(h) for h in holders(item)]
    found = []
    for h in everything:
        d = h.get("draft")
        if d in (None, {}):
            continue
        if item.get("kind") != "calendar":
            found.append("a card with a `draft` is `kind: \"calendar\"`, or his Yes saves nothing")
        if id(h) not in decided:
            found.append("put `draft` on the option or part that sends it, not above it")
        if not isinstance(d, dict):
            found.append("`draft` is {to, subject, body} plus `cc` and `replyToMessageId`")
            continue
        for key in ("to", "cc"):
            named = d.get(key) or []
            if not isinstance(named, list) or (key == "to" and not named) or \
                    not all(isinstance(a, str) and ADDRESS.match(a) for a in named):
                found.append("`draft.%s` is a list of plain email addresses" % key)
        for key in ("subject", "body"):
            text = d.get(key)
            if not isinstance(text, str) or not text.strip():
                found.append("`draft.%s` is empty" % key)
            elif BLANK.search(text):
                found.append("`draft.%s` still has a blank to fill in (%r)" % (
                    key, BLANK.search(text)[0]))
            elif DASHES.search(text):
                found.append("`draft.%s` has a dash: use a period, comma or colon" % key)
    return list(dict.fromkeys(found))


def todo_problems(item):
    """Paul decides; Riley does. A card never hands him the work, under any kind."""
    if item.get("kind") == "you":
        return ["there are no to-do cards: write what Riley does on Yes (a calendar change, or a "
                "message in `draft`) as `kind: \"calendar\"`, or put it in the run report"]
    if item.get("kind") != "calendar":
        return []
    for h in holders(item):
        text = str(h.get("text") or (h.get("proposal") if h is item else "") or "")
        m = HANDOFF.search(text) or DRAFT_CLAIM.search(text)
        if m and not h.get("draft") and not h.get("accept"):
            return ["%r hands Paul the work: say what Riley does on Yes, with the message in `draft` "
                    "(or `accept` for an invite)" % text[:90]]
    return []


def chore_problems(item):
    """Work Paul said never to hand him."""
    if any(MEET.search(text) for text in card_texts(item) if isinstance(text, str)):
        return ["never ask Paul to remove a Google Meet link: put it in the run report"]
    return []


def away_marker(title):
    """True for the one title an agent may delete, once Paul says Yes."""
    return " ".join(str(title or "").split()).casefold() == AWAY_TITLE.casefold()


def one_night(event_id):
    return bool(ONE_NIGHT.match(str(event_id or "")))


def delete_problems(item):
    """A card's `delete` list is what his Yes deletes, and the page doesn't show it. So every
    night in it has to be one he can see on the card, and one the guard would let go."""
    holders = [item] + [p for p in item.get("parts") or [] if isinstance(p, dict)]
    holders += [o for h in list(holders) for o in h.get("options") or [] if isinstance(o, dict)]
    targets = []
    for h in holders:
        named = h.get("delete")
        if named not in (None, []):
            targets += named if isinstance(named, list) else [named]
    if not targets:
        return []
    found = []
    if item.get("kind") != "calendar":
        found.append("a card with `delete` is `kind: \"calendar\"`, or his Yes deletes nothing")
    if not item.get("when"):
        found.append("a card with `delete` names every night in `when`")
    for t in targets:
        start = str(t.get("start") or "") if isinstance(t, dict) else ""
        if not isinstance(t, dict) or not one_night(t.get("eventId")) \
                or not away_marker(t.get("title")) or not re.match(r"\d{4}-\d\d-\d\dT", start):
            found.append("`delete` takes only {eventId, title, start} of single nights titled "
                         "\"%s\"" % AWAY_TITLE)
        elif start[:10] not in (item.get("dates") or []):
            found.append("`delete` holds %s, which is not in `dates`" % start[:10])
    return list(dict.fromkeys(found))


def zone_problems(item):
    """Claude works out time zones; a card never hands one to Paul."""
    texts = [item.get("title"), item.get("proposal"), item.get("question")]
    for p in (item.get("parts") or []) + (item.get("options") or []):
        texts.append(p.get("text") if isinstance(p, dict) else None)
    return ["it asks Paul about a time zone (%r): work it out (references/timezones.md) and "
            "write the time in both zones" % m[0]
            for m in (ZONE_ASK.search(str(t or "")) for t in texts) if m][:1]


def problems(item, memory):
    """Everything wrong with a card about to be written. A write that only updates a card's
    status or result carries none of these fields and always passes. Only a card Paul still has
    to answer needs full `dates` and has to be about one thing; a record of finished work
    doesn't."""
    found = claim_problems(item, memory)
    if item.get("status", "open") == "open":
        if "when" in item and ("dates" in item or "title" in item):
            found = date_problems(item) + found
        found += bundle_problems(item) + chore_problems(item) + delete_problems(item)
        found += zone_problems(item) + todo_problems(item) + draft_problems(item)
    return found
