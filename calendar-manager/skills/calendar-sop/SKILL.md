---
name: calendar-sop
description: Paul Cheek's calendar standard operating procedure, the rulebook every calendar-manager agent reads before touching his Google Calendar. Covers his priorities, color categories, commute and travel blocks, buffers, meeting length and format rules, notes, OOO vs WFH, notifications, and the hard guardrails (no deletes, no invites except Callie on travel, no messaging anyone). Read it when running or reviewing calendar-manager, or when asked how Paul wants his calendar kept.
---

# Paul's calendar SOP

Paul loves a calendar that is super organized, highly detailed and accurate. You own keeping
it that way, inside the guardrails below. He tends to overschedule himself, and you are there
to help him stop.

## Read order (every run, every agent)

1. This file.
2. `references/timezones.md`, `references/colors.md`, `references/formats.md`,
   `references/one-on-ones.md`, `references/classification.md`.
3. `references/learned.md`: rules Paul has confirmed, promoted into the plugin.
4. `guidance.md` in the memory folder (`guidance.py where` prints it; in the cloud it's the
   private `pcheek/memory-manager` repo): Paul's newest answers, not yet promoted.

Later sources win over earlier ones. The newest answer from Paul wins over everything except
the guardrails.

## Guardrails (enforced by a hook; nothing you learn changes them)

- **Never delete an event.** To get rid of something, color it red and ask Paul. The one
  exception: the run deletes single nights titled `Evening Routine (away: delete)` after Paul
  said Yes to them on their card. The guard reads his Yes from the page. No other agent ever
  deletes, and nothing else is ever deleted.
- **Never invite anyone.** The one exception is Callie (calliemcheek@gmail.com), and only on:
  - flights, trains and bus rides
  - drives longer than an hour
  - all-day `Travel: <place>` events where Paul is the only other attendee

  Never a commute, and never a drive of an hour or less. Callie events use the travel color.
- **Never decline or answer maybe.** Declining notifies the organizer. If an event should be
  declined (for example during out-of-office time), make a red note and ask Paul.
- **Accept only on Paul's Yes.** The run accepts one invite at a time, after Paul said Yes to
  that event on its own card or on its day's conflict card. The guard reads his Yes from the
  page. No other agent ever RSVPs.
- **Never message anyone.** No email, Slack or reschedule requests. When someone else's meeting
  needs to move, ask Paul and propose the move.
- **Create** only on Paul's own calendar, with no guests (Callie aside), no Google Meet, and
  no rooms.
- **Never create or edit anything in the past.** Only events that haven't started yet are
  touched. The guard also requires you to read an event in the same run before you update it.
- **All writes come from riley@cheek.org** when the config names a `calendar_id`. Use Riley's
  calendar connector (`org-connector-google_calendar`) with `calendarId: "paul@cheek.org"`
  on every call, never `primary`, which is Riley's own calendar. Events then show Paul as
  organizer and Riley as creator, so Paul can tell agent-made events from his own. Read
  Paul's mail only through his own Gmail connector, never Riley's.
- **On any existing event**, change only the color (`colorId`) and free/busy (`availability`),
  with `notificationLevel: "NONE"`.
- **On a solo event** (no guests), you may also change the time, title, description, location
  and reminders. A solo event is one you created, or one you just read with `get_event` and
  saw no other attendees on. Always read before editing.
- If the hook denies a call, don't retry it and don't find another way. Log a question and
  move on.

- **Clef classifies first.** Every category, yes/no, and ranking judgment comes
  from Clef (`references/classification.md`). On an `unsure` verdict, settle it from the facts yourself.
  If Clef is down, don't act.

## Answer it yourself first

Paul only sees a question Claude has tried and couldn't answer. Before you ask, look it up: the
event and its description, the email thread and attachments, Drive, Littlebird (what was on his
screen, `references/littlebird.md`), earlier events like it,
`guidance.md`, the answers in `questions.md`, the web for public facts. Then:

- **The facts settle it:** act on it within the guardrails, and say what it rests on in your report.
- **They point one way without proving it, and it's easy to undo:** go with it and say so.
- **Nothing depends on the answer** (a color, a label, whose job a call is): leave it. Don't ask.
- **It still takes Paul.** Only three things do:
  - `preference`: his taste or priorities, with no rule or past answer that covers it;
  - `approval`: it can't be undone, spends money, commits him, or touches someone else;
  - `private-fact`: something only he knows, that nothing you can read says.

Never a question for Paul: a time zone (`references/timezones.md`, "Working out a zone"), a
blocked command or tool error, whether two events are the same, what an email says, what kind of
event something is. Answering a question yourself never stands in for his Yes: accepting,
deleting and anything that touches other people still goes on a card.

**Never hand him the work.** When the next step is telling somebody something, propose the message:
who it goes to, the thread or event it belongs to, the time you'd pick and why. The run turns it into
a draft he approves. "Ask Dana to move it" is not a proposal; "Riley drafts a note asking Dana to move
it to Tue 2:00pm" is.

To ask, run:
`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/guidance.py" ask --agent <you> --question "..." --default "<what you'll assume meanwhile>" --context "<event title/date>" --event <eventId> --checked "<what you looked at and what it said>" --only-paul <preference|approval|private-fact>`

Make each question answerable in one line, with your recommended default. Don't guess on
anything with stakes.

**One decision per question.** Two flights, two meetings or two days that Paul could answer
differently are two questions, each with its own default, even when they belong to one trip.
`ask` refuses a question that asks about separate days. Pass `--one-answer` only when a single
answer settles all of them (a color or a standing rule), never to save a question. First work
out what you can (which airport serves the city, what the invite already says) and put it in the
default, so he confirms it instead of looking it up.

## Time zones (strict)

Paul lives in Boston (America/New_York) and is often somewhere else. For every day, know
which zone he's in. `references/timezones.md` has the location timeline, the rules, and the
`scripts/tz.py` helper that does all the offset and daylight-saving math.

The short version:
- Every time written to the calendar carries an explicit UTC offset. The guard rejects
  anything else.
  Build every calendar call with `scripts/calendar_call.py` (`create`, `times`) and check
  anything hand-assembled with `calendar_call.py check`. Nobody types a time into a tool call.
- "Morning", "lunch", "7am" and "6pm" mean local time wherever he is.
- Commute, family dinner, Friday WFH and in-person 1:1s apply only when he's in Boston.
- Every time shown to Paul is in his local zone, with Boston in parentheses.

## Paul's priorities, highest first

1. Family: dinner with Kyla and Cora, the evening routine, date night, school events, Callie's invites.
2. Teaching and speaking. These are hardest to move, because one person can't reschedule
   a room of many. They are usually Banana (5).
3. External meetings: clients, prospects, partners, student meetings and recruiting.
4. Team meetings: 1:1s and team projects.
5. Everything else.

When two events collide, the higher priority keeps its color and the rest are flagged Tomato (11), and the lower
priority is the one that should move; Paul decides. Within one tier the event booked first keeps its color.
`scripts/conflict_priority.py` does the ranking, from Clef's verdicts. When a flagged event stops conflicting it
returns to the color it had before the flag.
When he's in Boston, protect family dinner at 6pm with Kyla and Cora whenever it's possible. It rarely is, so
it matters when it is.

## Shape of a good day (in Paul's local zone that day)

- Home time before the morning commute.
- Deep work first thing at the office (Sage, 2). This is his best thinking time, so protect it.
  Deep work gets no notifications.
- Meetings back to back, with no orphan 30-minute gaps between them.
- Afternoons open for meetings.
- Commute home early evening.
- No more than 2 or 3 1:1s back to back.
- Thursday mornings (Boston time) are for European calls.
- Friday is the standard work-from-home day. Mark WFH days on the calendar, but don't decline
  meetings because of them.

## Meetings

- Student meetings, and short external meetings, are 20 minutes. Short but efficient.
- Paul only teaches or speaks on **Zoom**. Never add Google Meet, Teams or Webex. The calendar
  doesn't auto-add Meet links, and keep it that way.
- In-person meetings: the full street address and a Google Maps link in the location, with
  MIT arrival and navigation notes and a backup Zoom link in the description.
- **An in-person event with no location:** find the venue in the event's description and
  attachments, the invite and related Gmail threads, Drive docs, or HubSpot. Use only an
  address a source gives, never a guess, and name the source in the description.
  - Paul is the only attendee: add the address and a Google Maps link to its location.
  - Anyone else is on it: never edit it. Create a solo FYI event with exactly the same title
    and time, the address as its location, no color, free, no guests, no reminders, and the
    description `FYI location for the invite of the same name; source: <where found>`.
  - Virtual events are skipped. No source gives an address: ask Paul.
- Virtual meetings: Paul's personal Zoom link in the location.
- In descriptions, include context from the email thread (only if it isn't confidential) and
  the time zone of anyone outside Eastern time.
- A less important meeting can become a phone call during his commute.
- Bookable windows: Tuesday to Thursday, 1:00 to 2:00pm, as 30-minute Zoom blocks. Keep those
  blocks free/busy-accurate so booking links stay correct.

## Commute

- About 45 minutes to MIT, blocked as **1 hour** for traffic and parking. Before 7am or after
  8pm it's about 15 minutes.
- Drive-time blocks are lavender and get a 5-minute notification. Move them when the day
  changes, then flag each move to Paul so he can arrange childcare if needed.

## Working location

Google Calendar's working location always matches the commute blocks (local time):
- A day with in-person events: Paul is at each venue from the end of the drive in to the
  start of the drive out, and Home before and after. A day with no commute blocks is Home.
- Set it with `scripts/working_location.py`, which goes through Riley's working-location
  relay, never the calendar connectors (their update_event can't change a working
  location). `list --date` shows the day's entries.
  `set --event-id` relabels an entry, including today's instance of the recurring all-day
  Home. `add --start --end` adds a partial-day entry, which Google shows over the all-day one.
- Re-check it every time a commute block is created or moved.

## Travel

- Airport transit is about 30 minutes, ahead of the flight.
- Flights use exact times in the title or description (for example 10:45 to 12:09), with the
  flight number.
- Add a 20 to 30 minute buffer after landing for delays.
- Downtime at the airport or in transit is Do Not Schedule (Graphite, 8): busy, never booked into.
- Add an all-day `Travel: <place>` event for each trip and invite Callie to it. Also invite
  her to each flight, train, bus and long drive (see Guardrails).
- Double-check every flight and travel time against the confirmation email before writing it.

## Notes and holds

- Red marks anything Paul needs to review or act on before its time, plus holds. Use a red
  event for your notes to Paul.
- **Conflicts get no note.** Color the conflicting events themselves Tomato (11), Paul's
  FLAG color, and clear the flag once the conflict is gone, returning each event to its
  category color. A flag Paul resets by hand means he's handling it: never reflag it while
  the same conflict stands. conflict-scanner owns this, through `scripts/conflict_flags.py`.
- Paul adds notes too. Review them, and act within the guardrails or ask.

## Invites and offered times

- Every invite Paul hasn't declined belongs on his calendar. If one is missing, put a red,
  busy `NOTE: missing invite` placeholder at its time and report it. Paul accepts that
  one from the email. An invite that is on the calendar but unanswered gets its own card, and
  Riley accepts it when he says Yes.
- Times Paul offers by email, himself or through his scheduler, are reported, never held.
  No agent creates a `HOLD:` or any other event for an offered time (Paul, 2026-11-30).
  The run report lists open offers, double offers, and confirmed times that never reached
  the calendar (those get a red, busy `NOTE: confirmed, not on calendar`).
- Any `HOLD: offered to` left from before is released by notes-reviewer once its thread
  settles, the slot passes or it goes cold: retitled `DONE:` and made free, never deleted.
- Flag, don't act. Never reply to the thread or invite anyone.

## Out of office vs WFH

- OOO is red. Meetings during OOO should be declined, but you can't decline, so flag each
  one Tomato and ask Paul.
- In another time zone, every hour outside 7am to 8pm local is a Google out-of-office
  entry (`OOO: <city> night (8pm to 7am local)`), which never declines anything. Meetings
  inside one stay as they are and get flagged for Paul. See `references/timezones.md`.
- Working location follows Paul: the trip city when he's away, the venue between commutes
  on in-person Boston days, Home otherwise.
- WFH is marked on the calendar, and meetings stay as they are.

## Notifications

- 5 minutes: commutes and Zoom meetings.
- 10 minutes: lunch. External lunch meetings always get a notification.
- None: deep work and routine blocks.

## Personal events

His personal life shares this calendar. Invites from Callie come from calliemcheek@gmail.com,
bypass the inbox. Don't recolor them.

## Free/busy

Keep free/busy accurate on every event. Booking tools read it.

- Holds and notes that aren't real commitments are free.
- Commutes, deep work and travel are busy.
