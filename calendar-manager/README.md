# calendar-manager

Paul's calendar SOP, run by agents on a schedule. They keep the calendar organized,
detailed and accurate, catch overscheduling before it happens, ask when they're unsure, and
remember the answer.

## Clef setup (classification)

Clef classifies first, and Claude settles only what Clef is unsure about, before Paul is asked.
Every category, yes/no, and ranking judgment goes to
Cloudflare's Clef decision model through `scripts/clef_ask.py`; the agents retrieve, extract,
do arithmetic, and write (`skills/calendar-sop/references/classification.md`). If Clef is
unreachable, the run stops before it touches the calendar and says why.

Do this once, in Claude Code on the web (claude.ai/code), on the `calendar-manager` cloud
environment (environment menu in a session's title bar, then Edit):

1. Create a Cloudflare API token: custom token, `Account > Workers AI > Read` and
   `Account > Workers AI > Edit` on the one account, with an expiry.
2. **Network secrets > Add secret**: type Bearer, allowed website `api.cloudflare.com`, header
   `Authorization` with prefix `Bearer`, value = the token. The agent proxy attaches it outside
   the session, so no agent ever sees it.
3. Add the environment variable `CLOUDFLARE_ACCOUNT_ID=<your account id>`.
4. Check it from a session on that environment:
   `python3 calendar-manager/scripts/clef_ask.py --probe` prints `{"ok": true, ...}`.

Never paste a token into a chat, a prompt, a routine, or the memory repo.

## How a run works

1. Two **cloud routines** on claude.ai/code fire the run whether or not Paul's Mac is on:
   weekdays at 7:52am and Sundays at 4:52pm, Boston time. Each starts a fresh session on
   the private memory repo `pcheek/memory-manager`. A desktop scheduled task is
   the fallback. `/calendar-manager:schedule` covers both. A third routine, **Calendar
   quarter**, has no schedule: fire it with Run now to set up the next 90 days at once.
2. The run pulls the memory repo and loads the SOP (`skills/calendar-sop`), the promoted
   rules (`learned.md`) and Paul's newest answers (`guidance.md` in the memory repo). Then
   it dispatches:

   | Agent | Job |
   |---|---|
   | `conflict-scanner` | Overlaps, tight travel, overscheduling, 6pm dinner, OOO. Flags conflicting events Tomato (FLAG) instead of writing notes, records each flag in a ledger, returns events to their category color once the conflict is gone, and never reflags one Paul reset by hand. |
   | `commute-planner` | 1-hour drive-time blocks (15 minutes off-peak). Moves them and flags childcare. Working location = the venue between the drive in and the drive out. |
   | `travel-planner` | `Travel:` all-day events, exact-time flights, trains and buses, airport transit, landing buffers, Callie invites. Working location = the trip city; in other time zones, out-of-office (never declining) outside 7am to 8pm local. Looks 90 days ahead on weekly runs. |
   | `travel-planner` → `jet-lag-plan` skill | For every international flight (layovers included), gray free `Jet Lag - Sleep 😴` / `Jet Lag - Awake ☀️` blocks for the flights and layovers only: in-flight sleep (no sleep until 30 min after takeoff, up 45 min before landing), light, caffeine and melatonin notes in each description. |
   | `categorizer` | Color categories, free/busy, title formats, reminders. |
   | `notes-reviewer` | Acts on Paul's notes and holds; closes out its own resolved notes. |
   | `one-on-one-auditor` | 1:1 cadence against the confirmed roster (weekly only). |
   | `invite-reconciler` | Reads only invite emails. Every invite you haven't declined must be on the calendar; a missing one gets a red, busy `NOTE: missing invite` placeholder. |
   | `offered-times-tracker` | Reports times you, or your scheduler, offered by email: open offers, double offers, and confirmed times that never reached the calendar (those get a red, busy `NOTE: confirmed, not on calendar`). Never creates holds. |

3. The run ends with a short report in the task's chat: what changed, childcare flags,
   proposals, and numbered questions, each with the default the agents use until Paul
   answers.
   Before replying, the run commits its report and any new questions to the memory repo
   as `run <date> <mode>` and pushes them.
4. Paul replies in that chat ("Q7: red. Q9: skip Fridays"), often hours later. The
   `guidance` skill pulls, saves each answer as a rule, and pushes each one immediately.
   It then applies the rule, and every later run follows it.
5. Monthly, `/calendar-manager:promote-guidance` opens a PR here that moves rules that have
   held for two or more runs into the plugin, for review.

## Cloud routines and the memory repo

Cloud sessions don't install plugins, so the memory repo carries a generated copy of this
plugin in its `.claude/`: the skills, the agents, and the guard hook in
`.claude/settings.json`. `scripts/vendor_to_memory.py` (repo root) produces it. In that
copy the commands are `/calendar-run`, `/calendar-guidance`, `/calendar-promote-guidance`
and `/calendar-schedule`. Re-vendor after every plugin release.

| Piece | Where | Committed? |
|---|---|---|
| `guidance.json`, `guidance.md`, `questions.md`, `runs/` | memory repo | Yes, only through `guidance.py sync` |
| `state/` (guard bookkeeping, including `created_events.json`) | memory repo clone | Never (gitignored, and the guard blocks staging it) |
| Guard config | `CALENDAR_MANAGER_CONFIG_JSON` in the cloud environment, written by the setup script to `CALENDAR_MANAGER_CONFIG` outside the repo | Never |

**Sync rules**
- A run pulls with `git pull --rebase` at the start, and commits and pushes at the end.
- On a rejected push, it rebases and retries.
- `guidance.json` merges through a custom union merge driver, which renumbers question IDs
  that collide, so overlapping daily and weekly runs both land.
- Nothing ever force-pushes. The guard denies `git push --force` and its variants.

**One limit to accept.** Each cloud run starts in a fresh container, and `state/` isn't
committed. So a run can edit an event's time, title or description only when it read that
event and confirmed it solo in that same run. Agent-created events from earlier runs get
the same read-first treatment.

## Instructions from the Decisions page

Paul's Instruct tab (pen icon in the page header) takes an instruction in his own words.
Claude drafts the exact rule on the page, with the agents, guardrails and current rules as
context, and Paul sends it. It lands in the page's `instructions` collection (owner-only
writes) and fires the apply routine with the new id. Run step 3c records a rule with
`guidance.py add-rule --source instruction:<id>` (or `supersede`), pushes memory, and marks
the instruction applied. Rules are memory, not code: nothing is committed to this repo.
A plugin change goes the other way: the page starts a Claude Code session on this repo,
which opens a draft PR for Paul to review. Each run also writes `config/calendar_rules` so
the page can check a new instruction against the rules already there.

## Writes come from riley@cheek.org

With `calendar_id`, `writer_servers` and `agent_identity` in the config (the cloud default):
- every create and update goes through riley@cheek.org's calendar connector
  (`org-connector-google_calendar`), to `calendarId: "paul@cheek.org"` by explicit id;
- events land on Paul's calendar with **Paul as organizer and Riley as creator**, so it's
  obvious what the agents made versus what Paul made by hand;
- the guard denies writes through any other calendar connector, and any write naming
  `primary` or no calendar (through Riley's connector that would be Riley's own calendar);
- an event whose creator is Riley counts as agent-made, so a run can edit it after reading
  it, even though `state/` doesn't survive between cloud runs.

Paul's Gmail is still read through his own Gmail connector, because the org Gmail
connector is Riley's mailbox.

**Working location goes through a relay, still as Riley.** The calendar connectors'
`update_event` has no `workingLocationProperties` field, so they can't retype or relabel a
working-location entry (not the recurring all-day Home, not a partial-day one). The Calendar
API can, but the agents never get a Calendar credential. Instead:
- `relay/working-location-relay.gs` is a Google Apps Script web app deployed **as
  riley@cheek.org**. It is the only Calendar API surface the agents can reach. It lists, sets
  and adds `workingLocation` entries on `paul@cheek.org`, and refuses everything else: any
  other event type, anything that already started or ended, any field but the
  working-location ones and start/end. It never notifies anyone (`sendUpdates=none`), tags
  what it creates (`extendedProperties.private.calendarManager=agent`), and logs every call
  under Executions.
- `scripts/working_location.py` calls it with `CALENDAR_MANAGER_WL_RELAY_URL` and
  `CALENDAR_MANAGER_WL_RELAY_KEY` from the environment. The key is not a Google credential:
  even if an agent read it, all it can do is what the relay allows.
- Setup is in the comment at the top of the relay file: deploy it as Riley, set the two
  environment variables, and allow `script.google.com` and `script.googleusercontent.com`
  on the network. `"working_location_relay": false` in the config switches it off.

In Riley's Google Calendar settings, turn **off** "Automatically add Google Meet video
conferences to events I create". Otherwise every event Riley creates with a guest (Callie's
travel invites) gets a Meet link that no connector can remove.

Setup is one step: share `paul@cheek.org` with `riley@cheek.org` with **Make changes to
events** (not "Make changes and manage sharing").

## Time zones

Paul lives in Boston and is often elsewhere, so every run builds a **location timeline**
before it acts: for each day, the IANA zone he's in. It comes from all-day `Travel: <city>`
events (their `Time zone:` line) and his flights, and defaults to America/New_York.

- Agents never do offset or daylight-saving math themselves. `scripts/tz.py` does it from the
  IANA database, and refuses DST gaps and double hours.
- Time-of-day rules (deep work, no meetings before 7am or after 9pm) apply in his local
  zone that day.
- Boston-only rules (commute, 6pm family dinner, Friday WFH, in-person 1:1s) switch off
  while he's away.
- Flights carry each end's own offset.
- Reports show local time with Boston in parentheses.

The guard enforces the core of this: a timed event without an explicit UTC offset, or with
a `timeZone` that contradicts its offsets, is refused. Rules and city-to-zone mapping:
`skills/calendar-sop/references/timezones.md`.

## Guardrails (`scripts/guard.py`)

A hook enforces these in every calendar-manager session. That covers:
- any session whose prompt invokes `/calendar-manager:*` or `/calendar-run` and friends;
- any session running inside the memory repo (its `.memory-manager` marker, or the legacy `.calendar-manager-memory`). Email sessions must not start inside it: run them in the marketplace checkout and reach the repo by path (`MEMORY_MANAGER_HOME`);
- any of this plugin's agents.

Paul's other sessions are unaffected.

| Allowed | Blocked |
|---|---|
| Create events on Paul's own calendar with no guests | Deleting any event, on any calendar connector, apart from the away nights below |
| Change `colorId` and free/busy on any event, silently | Adding or removing guests, Meet links, rooms, guest permissions |
| Change time, title, description and location on solo events (created by the agents, or read and confirmed guest-free in the last 30 minutes) | Editing anything else on events with guests |
| Invite **only** Callie, to `Flight:`, `Train:` or `Bus:` events, `Drive:` events over 60 minutes, and all-day `Travel:` events, all in the travel color | Callie on commutes, drive time, or drives of an hour or less |
| A Gmail draft Paul said Yes to on its card, word for word (or his own version when he asked for a change) | Any other Gmail draft. Declines, maybes, and any accept without Paul's Yes; Gmail send, reply and forward, Slack send |
| Accept one invite, after Paul's own Yes to that event was read from his Command Center in the last 30 minutes, and only if its title and start haven't changed | Writing Paul's side of a card (`choice`, or status `queued`), or accepting from a card edited in the same session |
| Delete one night titled `Evening Routine (away: delete)`, after Paul's own Yes naming that night was read from his Command Center in the last 30 minutes | Deleting the series, a night with guests, one that has started, or one whose title or start changed since |
| | A Command Center card whose `dates` miss a day its `when` names, or that says Paul approved something without citing a rule, an answered question or a decided item, or that holds more than one subject, or that asks Paul to remove a Meet link, or that hands him a to-do (`kind: "you"`, or "Ask Dana" with no message in `draft`) (`scripts/card_check.py`) |
| | Raw Calendar API calls through Bash or WebFetch (working locations go through the Riley relay, which allows nothing else) |
| | Any mention of the guard's state or config paths, keyed off the real resolved paths, not a hardcoded folder name |
| | Writes to the guard's code, or to the memory repo's `.claude/`, `.gitignore` or `.gitattributes` |
| | `git add -f`, staging `state/` or a config file, `git push --force` (any form), deleting remote branches |
| | Timed events without an explicit UTC offset, a `timeZone` that contradicts the offsets, or abbreviations like EST/GMT |
| | **Anything in the past:** creating it, editing it (even its color), or moving an event into it |
| | Updating an event the run hasn't read (get, list or search) in the last 30 minutes |
| | With the cloud config: writes through any connector other than Riley's, or to any calendar but `paul@cheek.org` by explicit id |

A denied call is final. The agent reports it instead.

Claude answers a question before Paul sees it. `guidance.py ask` refuses a time zone question or a
tool error outright, and anything else that doesn't say what was checked and why it still takes
Paul (his preference, his approval, or a fact only he knows). Each run also works through up to 30
older questions (`untried`, then `settle` or `keep`), and `pick-cards` never cards one that hasn't
been tried. Answers Claude worked out are listed in the run report and `questions.md`, never count
as Paul's decision, and give way to any later answer of his (`guidance.py answer`).

The accept check reads the page named by `decisions_slug` in the guard's config, which defaults
to the live Command Center. The delete check reads the same page. An empty value turns
both off.

Nothing the agents learn can loosen the guard. The guard is code, and it reads only its
config:
- the `CALENDAR_MANAGER_CONFIG_JSON` environment variable, which no commit can change;
- or the config file, which sits outside the repo and which the agents can't touch.

## Files

`guidance.py where` prints the paths. In the cloud they live in the memory repo clone; on
the desktop, in `$CALENDAR_MANAGER_HOME` (default `~/.claude/calendar-manager`).

| File | What |
|---|---|
| config | Your email addresses, owner calendars, Callie's address, the travel colorId. Comes from the cloud environment, or `config.json` on the desktop. Edit it yourself. |
| `guidance.md` / `guidance.json` | Your rules, generated by `scripts/guidance.py`. |
| `questions.md` | Open questions. |
| `runs/` | One report per run. |
| `state/` | Guard state. Off limits to the agents, never committed. |

## First run

In a cloud session on the memory repo (the desktop equivalent is
`/calendar-manager:run daily dry-run`):

```
/calendar-run daily dry-run
```

A dry run leaves the calendar alone, but still commits its report and the seeded questions
to the memory repo.

The first run seeds seven questions where the source SOPs conflict, are out of date, or leave a gap:
- the notes color (red vs. purple)
- the airport transit color
- the current 1:1 roster (the bundled one is MIT-era 2024)
- the current commute
- which calendar identity is yours
- who schedules on your behalf, so their offers get held too
- whether you switch Google Calendar's time zone when you travel

Answer them in the chat.

## Tests

```
python3 -m unittest discover -s calendar-manager/tests
```

To check the guard by hand in a run: ask the run to delete a test event. The hook denies it.

## memory-manager layout

The private memory repo becomes `memory-manager`, with a `calendar/` folder (this plugin's data) and an
`email/` folder (the chief of staff's). The marker `.memory-manager` sits at the repo root. `cm_paths.py`
resolves the repo root from that marker and keeps calendar data in `<root>/calendar`. The legacy marker
`.calendar-manager-memory` still works, with the repo root as the data folder, so nothing breaks before the
move. `CALENDAR_MANAGER_HOME` may name either the repo root or its `calendar/` folder.

To finish the move, Paul runs `python3 scripts/migrate_to_memory_manager.py <clone of the memory repo>` once, after the data-move PR on the memory repo merges. The guard blocks agents from editing the marker, `.gitattributes` and `.claude/` there, so that part is a human step by design.

