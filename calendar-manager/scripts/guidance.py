#!/usr/bin/env python3
"""calendar-manager memory: open questions for Paul and the rules his answers become.

Every run reads guidance.md before acting, so an answer given once is applied from
then on. Data lives in the memory folder (see cm_paths.py): in the cloud, a clone of the
private memory repo that every run pulls from and pushes to; on the desktop,
~/.claude/calendar-manager.

    guidance.json   source of truth: rules + questions
    guidance.md     rendered active rules, read by every agent
    questions.md    rendered open questions
    runs/           one report per run
    conflict-flags/ conflict_flags.py ledger: one file per event conflict-scanner flagged
    state/          guard bookkeeping (gitignored, never committed)
    config          guard config, outside the repo; agents never touch it

    guidance.py where                        print the memory folder, state and config paths
    guidance.py sync pull                    git pull --rebase the memory repo
    guidance.py sync push --message M        commit guidance + runs and push; on a rejected
                                             push, rebase and retry (never force)
    guidance.py init                         create the folder and seed questions
    guidance.py ask --agent A --question Q [--default D] [--context C] [--event ID]
    guidance.py open [--json]                open questions
    guidance.py pick-cards --items items.jsonl [more pages] [--first Q4,Q5] [--json]
                                             which open questions get a card this run (capped)
    guidance.py answer QID --answer TEXT [--rule TEXT] [--scope S]
    guidance.py add-rule --rule TEXT [--scope S] [--source TEXT]
    guidance.py supersede GID --rule TEXT [--source TEXT]
                                             replace a rule with a corrected one
    guidance.py rules [--json]               active rules
    guidance.py tick                         end of run: count a run against every active rule
    guidance.py candidates [--min-runs 2]    rules ready to promote into the plugin SOP
    guidance.py promoted GID [GID ...]       mark rules promoted after the PR merges

Stdlib only.
"""
import argparse
import contextlib
import copy
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time

try:
    import fcntl
except ImportError:  # pragma: no cover (Windows)
    fcntl = None

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import card_check  # noqa: E402
import cm_paths  # noqa: E402

SCRIPT = os.path.realpath(os.path.abspath(__file__))
_P = cm_paths.paths()
ROOT, HOME, STATE, CONFIG = _P["root"], _P["home"], _P["state"], _P["config"]
REL = os.path.relpath(HOME, ROOT)  # "." in the legacy layout, "calendar" in memory-manager
DATA = os.path.join(HOME, "guidance.json")
SYNCED = ["guidance.json", "guidance.md", "questions.md", "runs", "conflict-flags"]
# Question cards: at most this many new ones per run, and this many open at once. Without a
# cap, one card per open question would put the whole backlog on Paul's page in one run.
MAX_NEW_CARDS = 15
MAX_OPEN_CARDS = 25
MAX_SETTLED_SHOWN = 80
NETWORK_ERRORS = re.compile(r"could not resolve|connection|timed out|unable to access|"
                            r"\b(429|500|502|503|504)\b|early eof|remote end hung up", re.I)
REJECTED = re.compile(r"rejected|non-fast-forward|fetch first|failed to push", re.I)

DEFAULT_CONFIG = {
    "owner_emails": ["paul@cheek.org", "pcheek@mit.edu"],
    "owner_calendars": ["primary"],
    "callie_email": "calliemcheek@gmail.com",
    "travel_color_ids": ["1"],
    "home_timezone": "America/New_York",
}

# Old seed wording -> index of its current wording in SEED_QUESTIONS, so rewording a seed
# never re-asks it.
SEED_ALIASES = {
    "which email is the calendar these runs manage paul cheek org or pcheek mit edu if it "
    "differs from config json owner emails edit claude calendar manager config json yourself "
    "the agents are not allowed to": 3,
}
V01_IDENTITY = next(iter(SEED_ALIASES))

# Seeds Paul has settled outside a run. They're marked seeded and never asked.
RETIRED_SEEDS = [
    "Notes and holds: the 2024 calendar doc says purple, the Apr 2025 SOP says red "
    "(Tomato). Which color marks a note that needs your review?",  # Legend: Needs Review = 11
]

# Gaps and contradictions in the source SOPs. Each run asks until Paul answers.
SEED_QUESTIONS = [
    ("travel-planner",
     "Airport transit: the SOP's flight steps say purple, its color legend says lavender for "
     "travel. Which color for driving to the airport?",
     "Lavender (colorId 1), the travel color. Gray for downtime at the airport."),
    ("one-on-one-auditor",
     "The 1:1 roster in the calendar doc is the MIT Trust Center team from 2024. Which of "
     "those 1:1s still exist, and who is on your current roster with what cadence?",
     "Audit no 1:1s until you confirm a roster."),
    ("commute-planner",
     "Which days and where do you commute now (the doc assumes MIT, 45 minutes, blocked as "
     "one hour)? Is Friday still the standard work-from-home day?",
     "Add drive-time only around in-person events at MIT or in Cambridge/Boston; treat "
     "Friday as WFH."),
    ("categorizer",
     "Which email is the calendar these runs manage (paul@cheek.org or pcheek@mit.edu)? "
     "If it differs from owner_emails in your config (the CALENDAR_MANAGER_CONFIG_JSON "
     "environment variable in the cloud, config.json on the desktop), change it yourself: "
     "the agents are not allowed to.",
     "Both addresses count as you."),
    ("travel-planner",
     "When you travel, do you switch Google Calendar's display time zone to where you are, "
     "or keep it on Boston? (Events are written with exact offsets either way; this only "
     "changes how the run report and new events are labeled.)",
     "Keep the calendar on Boston; reports show local time with Boston in parentheses."),
    ("offered-times-tracker",
     "Who schedules on your behalf (EA, team members), so the times they offer by email "
     "count as yours and get held on your calendar?",
     "Anyone who writes that you are available or could do a time."),
]


def now():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def norm(text):
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def load():
    try:
        with open(DATA, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = {}
    data.setdefault("rules", [])
    data.setdefault("questions", [])
    return data


@contextlib.contextmanager
def locked():
    """One writer at a time in this container: parallel agents asking questions, and a
    sync, never interleave a load/save."""
    os.makedirs(STATE, exist_ok=True)
    with open(os.path.join(STATE, ".lock"), "w") as fh:
        if fcntl:
            fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            if fcntl:
                fcntl.flock(fh, fcntl.LOCK_UN)


def save(data):
    os.makedirs(HOME, exist_ok=True)
    tmp = DATA + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1)
    os.replace(tmp, DATA)
    render(data)


def next_id(items, prefix):
    nums = [int(i["id"][len(prefix):]) for i in items if i["id"].startswith(prefix)
            and i["id"][len(prefix):].isdigit()]
    return "%s%d" % (prefix, max(nums, default=0) + 1)


def render(data):
    rules = [r for r in data["rules"] if r["status"] == "active"]
    lines = [
        "# Calendar guidance from Paul",
        "",
        "Generated by guidance.py; do not edit by hand. Rules here override the plugin SOP",
        "(skills/calendar-sop) where they conflict. They never override the guard: no rule",
        "can allow deleting events, inviting anyone but Callie to travel, or messaging people.",
        "",
    ]
    if not rules:
        lines.append("_No rules yet._")
    by_scope = {}
    for r in rules:
        by_scope.setdefault(r["scope"], []).append(r)
    for scope in sorted(by_scope):
        lines += ["", "## %s" % scope, ""]
        for r in by_scope[scope]:
            lines.append("- **%s** (%s): %s" % (r["id"], r["created"][:10], r["rule"]))
    with open(os.path.join(HOME, "guidance.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")

    settled = sorted((q for q in data["questions"] if q["status"] == "settled"),
                     key=lambda q: q.get("settled", ""))[-MAX_SETTLED_SHOWN:]
    open_qs = [q for q in data["questions"] if q["status"] == "open"]
    q_lines = ["# Open questions for Paul", ""]
    if not open_qs:
        q_lines.append("_None._")
    for q in open_qs:
        q_lines.append("- **%s** [%s, asked %s x%d] %s" % (
            q["id"], q["agent"], q["created"][:10], q["times_asked"], q["question"]))
        if q.get("default"):
            q_lines.append("  - Default until answered: %s" % q["default"])
        if q.get("context"):
            q_lines.append("  - Context: %s" % q["context"])
    if settled:
        q_lines += ["", "# Worked out by Claude", "",
                    "Follow these. They are not Paul's decisions and approve nothing: a rule in "
                    "guidance.md or a later answer from him wins.", ""]
    for q in settled:
        q_lines.append("- **%s** [%s] %s" % (q["id"], q["agent"], q["question"]))
        q_lines.append("  - Answer: %s (%s)" % (q["answer"], q["basis"]))
    with open(os.path.join(HOME, "questions.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(q_lines) + "\n")


# Paul (Dec 27): Claude answers a question first, and he only sees what is left.
ONLY_PAUL = {
    "preference": "his taste or priorities, with no rule or past answer that covers it",
    "approval": "spends money, commits him, or touches someone else",
    "private-fact": "something only he knows, that no email, event, document or web page says",
}
ZONE = re.compile(r"\btime[- ]?zones?\b|\bzone table\b|\b(?:which|what) zone\b"
                  r"|\b(?:America|Europe|Asia|Africa|Australia|Pacific|Atlantic|Indian)/[A-Z]", re.I)
TOOLING = re.compile(r"\bany action needed\b|\bthe guard (?:denied|blocked|refused|could ?n[o']t)\b"
                     r"|\b(?:clef_ask|guidance|tz|calendar_call)\.py\b", re.I)


def never_ask(question):
    """Why this question never goes to Paul, whoever asks it, or None."""
    if ZONE.search(question):
        return ("Paul never gets a time zone question. Work it out with references/timezones.md, "
                "\"Working out a zone\", and show both zones where you write the time. If "
                "something else is left to ask, ask that without the zone")
    if TOOLING.search(question):
        return ("a blocked command or a tool error is not a question for Paul. Fix it (read the "
                "event again on its own, simpler command) or report it in `error`")
    return None


def untried(q):
    """Open, and nobody has recorded why it takes Paul to answer it."""
    return q["status"] == "open" and not (q.get("only_paul") and q.get("checked"))


def add_question(data, agent, question, default="", context="", event=""):
    key = norm(question)
    for q in data["questions"]:
        if q["status"] == "open" and norm(q["question"]) == key:
            q["times_asked"] += 1
            q["last_asked"] = now()
            if event and event not in q["events"]:
                q["events"].append(event)
            return q, False
    q = {
        "id": next_id(data["questions"], "Q"), "agent": agent, "question": question,
        "default": default, "context": context, "events": [event] if event else [],
        "status": "open", "created": now(), "last_asked": now(), "times_asked": 1,
    }
    data["questions"].append(q)
    return q, True


def add_rule(data, rule, scope, source):
    r = {
        "id": next_id(data["rules"], "G"), "rule": rule, "scope": scope or "all",
        "source": source, "status": "active", "created": now(), "runs_seen": 0,
    }
    data["rules"].append(r)
    return r


def find(items, item_id):
    for it in items:
        if it["id"].lower() == item_id.lower():
            return it
    sys.exit("no such id: %s" % item_id)


def is_repo():
    try:
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=HOME, text=True,
                             capture_output=True)
    except OSError:
        return False
    return top.returncode == 0 and os.path.realpath(top.stdout.strip()) == ROOT


def ignored(rel):
    return subprocess.run(["git", "check-ignore", "-q", rel], cwd=HOME).returncode == 0


def check_config():
    if os.environ.get("CALENDAR_MANAGER_CONFIG_JSON"):
        print("config: CALENDAR_MANAGER_CONFIG_JSON (environment)")
    elif os.path.exists(CONFIG):
        print("config: %s" % CONFIG)
    elif os.environ.get("CALENDAR_MANAGER_CONFIG"):
        print("WARNING: %s is missing. The environment's setup script should write it; the "
              "guard is using its built-in defaults." % CONFIG)
    elif is_repo() and not ignored("config.json"):
        print("WARNING: no config, and config.json is not gitignored here, so none was "
              "written. The guard is using its built-in defaults.")
    else:
        with open(CONFIG, "w", encoding="utf-8") as fh:
            json.dump(DEFAULT_CONFIG, fh, indent=2)
        print("wrote %s" % CONFIG)
    if is_repo():
        for rel in ("state/x", "config.json"):
            if not ignored(rel):
                print("WARNING: %s is not gitignored in %s. Add state/ and config.json to "
                      ".gitignore." % (rel.split("/")[0], HOME))


def cmd_where(args, data):
    # The guard keeps the config file itself off limits, so print the routing agents need:
    # which calendar to write to and through whose connector. None of it is secret.
    cfg = cm_paths.load_config(CONFIG, {})
    routing = {k: cfg.get(k) for k in ("calendar_id", "agent_identity", "writer_servers",
                                       "home_timezone") if cfg.get(k)}
    print(json.dumps({"home": HOME, "state": STATE, "config": CONFIG,
                      "config_from_env": bool(os.environ.get("CALENDAR_MANAGER_CONFIG_JSON")),
                      "routing": routing,
                      "guidance": os.path.join(HOME, "guidance.md"),
                      "questions": os.path.join(HOME, "questions.md"),
                      "runs": os.path.join(HOME, "runs"), "git_repo": is_repo()}, indent=1))


def cmd_init(args, data):
    os.makedirs(os.path.join(HOME, "runs"), exist_ok=True)
    keep = os.path.join(HOME, "runs", ".gitkeep")
    if not os.path.exists(keep):
        open(keep, "w").close()
    check_config()
    # Seed per question, so a seed added in a later version still reaches old installs,
    # and one Paul already answered is never asked again.
    seeded = data.setdefault("seeded_keys", [])
    if data.get("seeded") and not seeded:  # v0.1 seeded all of its questions at once
        # v0.1 asked: notes color (now retired), airport, roster, commute, old identity wording
        seeded.extend([norm(q) for _, q, _ in SEED_QUESTIONS[:3]] + [V01_IDENTITY])
    for old, idx in SEED_ALIASES.items():
        new = norm(SEED_QUESTIONS[idx][1])
        if old in seeded and new not in seeded:
            seeded.append(new)
    for retired in RETIRED_SEEDS:
        if norm(retired) not in seeded:
            seeded.append(norm(retired))
    for agent, question, default in SEED_QUESTIONS:
        key = norm(question)
        if key not in seeded:
            add_question(data, agent, question, default)
            seeded.append(key)
    data["seeded"] = data.get("seeded") or now()
    save(data)
    print("ready: %s" % HOME)


def cmd_ask(args, data):
    why = never_ask(args.question)
    if why:
        sys.exit("not asked: %s." % why)
    same = [q for q in data["questions"] if norm(q["question"]) == norm(args.question)]
    done = next((q for q in same if q["status"] == "settled"), None)
    if done:
        print("%s already worked out: %s (%s)" % (done["id"], done["answer"], done["basis"]))
        return
    already = any(q["status"] == "open" for q in same)
    tried = bool((args.checked or "").strip() and args.only_paul)
    if not tried and not already:
        sys.exit("not asked: answer it yourself first (SOP, \"Answer it yourself first\"). If it "
                 "still takes Paul, send it again with --checked \"<what you looked at and what "
                 "it said>\" and --only-paul <%s>." % "|".join(ONLY_PAUL))
    days = card_check.asked_days(args.question)
    if len(days) > 1 and not args.one_answer and not already:
        sys.exit("not asked: this asks about separate days (%s). Paul may answer each one "
                 "differently, so ask one question per day or event, each with its own default. "
                 "Only when a single answer settles all of them, send it again with --one-answer."
                 % ", ".join(days))
    q, new = add_question(data, args.agent, args.question, args.default or "",
                          args.context or "", args.event or "")
    if tried:
        q.update(checked=args.checked.strip(), only_paul=args.only_paul)
    save(data)
    print("%s %s" % (q["id"], "new" if new else "already open (asked %dx)" % q["times_asked"]))


def cmd_open(args, data):
    qs = [q for q in data["questions"] if q["status"] == "open"]
    if args.json:
        print(json.dumps(qs, indent=1))
        return
    for q in qs:
        print("%s [%s] %s\n    default: %s" % (q["id"], q["agent"], q["question"],
                                               q.get("default") or "-"))


def cmd_untried(args, data):
    """The questions Claude should try to answer next: the ones already on a card in front of
    Paul, then what this run's items wait on, then the newest."""
    cards = {}
    for item in read_items(args.items):
        ids = question_ids(item.get("title"))
        if item["status"] == "open" and item.get("kind") == "question" and len(ids) == 1:
            cards[ids[0]] = item["id"]
    todo = {q["id"].upper(): q for q in data["questions"] if untried(q)}
    newest = sorted(todo, key=lambda i: int(i[1:]), reverse=True)
    order = [i for i in dict.fromkeys(list(cards) + qid_list(args.first, data["questions"])
                                      + newest) if i in todo]
    print(json.dumps({"questions": [dict(todo[i], card=cards.get(i)) for i in order[:args.limit]],
                      "left": max(0, len(order) - args.limit)}, indent=1))


def cmd_settle(args, data):
    """Record Claude's own answer. It never becomes a rule and never counts as Paul's word."""
    q = find(data["questions"], args.qid)
    if q["status"] == "answered":
        sys.exit("%s is already answered by Paul: %s" % (q["id"], q["answer"]))
    if not args.answer.strip() or not args.basis.strip():
        sys.exit("say the answer and what it rests on")
    q.update(status="settled", answer=args.answer.strip(), basis=args.basis.strip(),
             settled=now())
    save(data)
    print("%s worked out" % q["id"])


def cmd_keep(args, data):
    """Claude tried, and it takes Paul: now it may get a card."""
    q = find(data["questions"], args.qid)
    if q["status"] != "open":
        sys.exit("%s is %s, not open" % (q["id"], q["status"]))
    why = never_ask(q["question"])
    if why:
        sys.exit("not for Paul: %s." % why)
    if not args.checked.strip():
        sys.exit("say what you looked at and what it said")
    q.update(checked=args.checked.strip(), only_paul=args.only_paul)
    save(data)
    print("%s is for Paul (%s)" % (q["id"], args.only_paul))


def qid_list(text, questions):
    """Question IDs from a typed list. "49", "q49" and "Q49" are the same question; anything
    that names no question stops the command. A run once passed bare numbers, which were
    ignored without a word, and the questions it wanted first got no cards."""
    known = {q["id"].upper() for q in questions}
    typed = [t for t in re.split(r"[\s,]+", text or "") if t]
    ids = [re.sub(r"^Q?0*(?=\d)", "Q", t.upper()) for t in typed]
    unknown = [t for t, i in zip(typed, ids) if i not in known]
    if unknown:
        sys.exit("no such question: %s (IDs look like Q49)" % ", ".join(unknown))
    return ids


def question_ids(text):
    """Every question ID named in the text, in order, with "Q232 to Q235" spelled out."""
    out = []
    for m in re.finditer(r"\bQ(\d+)(?:\s*(?:to|through|-|\u2013)\s*Q(\d+))?\b", text or ""):
        first, last = int(m[1]), int(m[2] or m[1])
        out += ["Q%d" % n for n in (range(first, last + 1) if 0 <= last - first < 50
                                    else (first, last))]
    return list(dict.fromkeys(out))


def read_items(paths):
    """The page's items from saved db_list pages: JSON lines, a JSON array, or
    {"documents": [...]}, each item with or without its "data" wrapper."""
    items = {}
    for path in paths:
        with open(path, encoding="utf-8") as fh:
            text = fh.read().strip()
        try:
            try:
                docs = json.loads(text) if text else []
            except json.JSONDecodeError:
                docs = [json.loads(line) for line in text.splitlines() if line.strip()]
            if isinstance(docs, dict):
                docs = docs["documents"] if "documents" in docs else [docs]
            for doc in docs:
                item = dict(doc["data"] if isinstance(doc.get("data"), dict) else doc)
                if "status" not in item:
                    raise ValueError("an item has no status")
                items[doc["id"]] = dict(item, id=doc["id"])
        except (ValueError, KeyError, AttributeError, TypeError) as e:
            sys.exit("%s is not a saved copy of the page's items (%s)" % (path, e))
    return list(items.values())


def sort_items(items):
    """(questions with their own open card, those whose own card is closed, open bundles,
    questions named by closed bundles, latest bundle first).

    A question's own card is a question item about that question alone. An item still open
    that names two or more questions is a bundle, and being named in one never counts as
    having a card: a run once took it that way and left every bundle in place.
    """
    live, done, bundles, shut = set(), set(), [], []
    for item in items:
        title = question_ids(item.get("title"))
        named = question_ids(" ".join(
            [item.get("title") or "", item.get("proposal") or ""]
            + [p.get("text") or "" for p in item.get("parts") or []]))
        is_open = item["status"] in ("open", "queued", "running")
        own = title if len(title) == 1 else named
        if item.get("kind") == "question" and len(own) == 1:
            (live if is_open else done).update(own)
        elif item["status"] == "open" and len(named) > 1:
            bundles.append(dict(item, questions=named))
        elif not is_open and len(named) > 1:
            shut.append(dict(item, questions=named))
    bundles.sort(key=lambda i: (min(i.get("dates") or ["9999"]), i["id"]))
    shut.sort(key=lambda i: (max(i.get("dates") or [""]), i["id"]), reverse=True)
    return live, done - live, bundles, [q for i in shut for q in i["questions"]]


def pick_cards(questions, items=(), first=()):
    """The open questions that get a new card this run, how many wait, and the bundles.

    `first` (what this run's own items wait on) goes ahead, in the order given, then the
    questions held in open bundles, soonest bundle first, then those a closed bundle left open
    (closing it took away the only card they had), then the newest questions. A question that
    already has a card of its own, open or closed, is never picked again. A bundle is `ready`
    to close once none of its questions is still waiting for a card. A question Claude hasn't
    tried to answer yet waits, whatever its place in line.
    """
    live, done, bundles, orphans = sort_items(items)
    by_id = {q["id"].upper(): q for q in questions if q["status"] == "open"}
    tried = {i for i, q in by_id.items() if not untried(q)}
    newest = sorted(by_id, key=lambda i: int(i[1:]), reverse=True)
    order = list(first) + [q for b in bundles for q in b["questions"]] + orphans + newest
    queue = [i for i in dict.fromkeys(order) if i in by_id and i not in live | done]
    room = max(0, min(MAX_NEW_CARDS, MAX_OPEN_CARDS - len(live)))
    picked = [i for i in queue if i in tried][:room]
    left = [i for i in queue if i not in picked]
    out = []
    for b in bundles:
        waiting = [q for q in b["questions"] if q in left]
        out.append({"id": b["id"], "kind": b.get("kind"), "title": b.get("title"),
                    "questions": b["questions"], "waiting": waiting, "ready": not waiting})
    return [by_id[i] for i in picked], len(left), out


def cmd_pick_cards(args, data):
    picked, waiting, bundles = pick_cards(data["questions"], read_items(args.items),
                                          qid_list(args.first, data["questions"]))
    if args.json:
        print(json.dumps({"cards": picked, "waiting": waiting, "bundles": bundles}, indent=1))
        return
    for q in picked:
        print("%s [%s] %s\n    default: %s" % (q["id"], q["agent"], q["question"],
                                               q.get("default") or "-"))
    for b in bundles:
        print("bundle %s (%s): %s" % (b["id"], ", ".join(b["questions"]), "ready to close"
              if b["ready"] else "keep open, waiting on " + ", ".join(b["waiting"])))
    print("%d new cards, %d questions waiting" % (len(picked), waiting))


CONFLICT = re.compile(r"conflict", re.I)


def day_label(day):
    d = dt.date.fromisoformat(day)
    return "%s %d" % (d.strftime("%a %b"), d.day)


def is_conflict(item):
    return item.get("kind") != "question" and any(
        CONFLICT.search(str(item.get(k) or "")) for k in ("category", "title"))


def day_cards(items):
    """One conflict card per day. Returns {"merge": [...], "split": [...]}.

    merge: a day with two or more open conflict cards becomes one card that holds each of them
    as its own decision. `write` is that card, ready to save, and `close` the cards it replaces.
    When the day already has its card, the others join it and its own parts keep their IDs.
    split: open conflict cards that cover several days, for the run to break up by day.
    """
    days, split = {}, []
    for item in items:
        if item["status"] != "open" or not is_conflict(item):
            continue
        dates = sorted(set(item.get("dates") or []))
        if len(dates) == 1:
            days.setdefault(dates[0], []).append(item)
        elif dates:
            split.append({"id": item["id"], "title": item.get("title"), "dates": dates})
    taken, merge = {i["id"] for i in items}, []
    for day, group in sorted(days.items()):
        if len(group) < 2:
            continue
        group.sort(key=lambda i: (not i["id"].startswith("day-"), i["id"]))
        base = group[0] if group[0]["id"].startswith("day-") else None
        parts = list(base.get("parts") or []) if base else []
        for item in group[1:] if base else group:
            own = [p for p in item.get("parts") or [] if isinstance(p, dict)]
            if len(own) > 1:
                parts += [dict(p, id="%s-%s" % (item["id"], p.get("id") or n))
                          for n, p in enumerate(own, 1)]
                continue
            part = {"id": item["id"], "date": day,
                    "text": "%s: %s" % ((item.get("title") or "").strip().rstrip("."),
                                        (item.get("proposal") or "").strip())}
            part.update({k: item[k] for k in ("options", "accept", "ops", "draft") if item.get(k)})
            parts.append(part)
        new_id, n = "day-%s-conflicts" % day, 2
        while not base and new_id in taken:
            new_id, n = "day-%s-conflicts-%d" % (day, n), n + 1
        doc = dict(base) if base else {
            "category": "conflict", "agent": "conflict-scanner", "status": "open",
            "choice": None, "when": day_label(day), "dates": [day],
            "order": min(i.get("order") or 0 for i in group),
            "confidence": min(i.get("confidence") or 0 for i in group)}
        doc.pop("id", None)
        whys = [(i.get("why") or "").strip() for i in group]
        doc.update({
            # Riley reads every answer on a day card, so it is never a to-do that Done closes
            "kind": "calendar", "title": "%s: %d conflicts" % (day_label(day), len(parts)),
            "proposal": "Decide each conflict on this day.", "parts": parts,
            "why": " ".join(dict.fromkeys(w for w in whys if w)),
            "eventIds": list(dict.fromkeys(e for i in group for e in i.get("eventIds") or []))})
        merge.append({"date": day, "id": base["id"] if base else new_id, "write": doc,
                      "close": [i["id"] for i in group if i is not base]})
    return {"merge": merge, "split": split}


def cmd_day_cards(args, data):
    print(json.dumps(day_cards(read_items(args.items)), indent=1))


def cmd_answer(args, data):
    q = find(data["questions"], args.qid)
    q.update(status="answered", answer=args.answer, answered=now())
    rule = add_rule(data, args.rule or args.answer, args.scope or q["agent"],
                    "Paul, answering %s: %s" % (q["id"], q["question"]))
    q["rule"] = rule["id"]
    save(data)
    print("%s answered -> rule %s" % (q["id"], rule["id"]))


def cmd_add_rule(args, data):
    r = add_rule(data, args.rule, args.scope, args.source or "Paul")
    save(data)
    print(r["id"])


def cmd_supersede(args, data):
    old = find(data["rules"], args.gid)
    source = "%s, correcting %s" % (args.source or "Paul", old["id"])
    new = add_rule(data, args.rule, args.scope or old["scope"], source)
    old.update(status="superseded", superseded_by=new["id"])
    save(data)
    print("%s superseded by %s" % (old["id"], new["id"]))


def cmd_rules(args, data):
    rules = [r for r in data["rules"] if r["status"] == "active"]
    if args.json:
        print(json.dumps(rules, indent=1))
        return
    for r in rules:
        print("%s [%s] %s" % (r["id"], r["scope"], r["rule"]))


def cmd_tick(args, data):
    for r in data["rules"]:
        if r["status"] == "active":
            r["runs_seen"] += 1
    save(data)
    print("ticked %d rules" % sum(r["status"] == "active" for r in data["rules"]))


def cmd_candidates(args, data):
    out = [r for r in data["rules"] if r["status"] == "active" and not r.get("promoted")
           and r["runs_seen"] >= args.min_runs]
    print(json.dumps(out, indent=1))


def cmd_promoted(args, data):
    for gid in args.gids:
        find(data["rules"], gid)["promoted"] = now()
    save(data)
    print("marked %d promoted" % len(args.gids))


# ---------------------------------------------------------------- merging concurrent runs

def _identity(coll, item):
    if coll == "questions":
        return norm(item.get("question", ""))
    return (item.get("rule"), item.get("created"))


def _combine(coll, a, b, base):
    """Fold b (our replayed change) into a (upstream) for the same item."""
    if coll == "questions":
        rank = ["open", "settled", "answered"]  # Paul's answer beats Claude's
        if rank.index(b.get("status", "open")) > rank.index(a.get("status", "open")):
            for k in ("status", "answer", "answered", "rule", "basis", "settled"):
                if k in b:
                    a[k] = b[k]
        for k in ("checked", "only_paul"):
            if b.get(k):
                a[k] = b[k]
        grown = b.get("times_asked", 0) - (base or {}).get("times_asked", 0)
        a["times_asked"] = a.get("times_asked", 0) + max(0, grown)
        a["last_asked"] = max(a.get("last_asked", ""), b.get("last_asked", ""))
        a["events"] = list(dict.fromkeys((a.get("events") or []) + (b.get("events") or [])))
    else:
        if b.get("status") == "superseded" and a.get("status") != "superseded":
            a["status"], a["superseded_by"] = "superseded", b.get("superseded_by")
        a["runs_seen"] = a.get("runs_seen", 0) + max(
            0, b.get("runs_seen", 0) - (base or {}).get("runs_seen", 0))
        if b.get("promoted") and not a.get("promoted"):
            a["promoted"] = b["promoted"]


def merge_data(o, a, b):
    """Three-way merge of guidance.json. a is the upstream side, b the change being
    replayed. Items are never deleted, so the merge is a union: changes to the same item
    are folded together, and a new item whose id the other side already used is
    renumbered."""
    out = copy.deepcopy(a)
    out.setdefault("rules", [])
    out.setdefault("questions", [])
    remap = {"questions": {}, "rules": {}}
    for coll, prefix in (("rules", "G"), ("questions", "Q")):
        base_by = {x["id"]: x for x in o.get(coll, [])}
        out_by = {x["id"]: x for x in out[coll]}
        for item in b.get(coll, []):
            base = base_by.get(item["id"])
            if base == item:
                continue
            cur = out_by.get(item["id"])
            if cur is not None and _identity(coll, cur) == _identity(coll, item):
                _combine(coll, cur, item, base)
                continue
            if coll == "questions":
                dup = next((q for q in out[coll] if q.get("status") == "open"
                            and _identity(coll, q) == _identity(coll, item)), None)
                if dup is not None:
                    _combine(coll, dup, item, None)
                    remap[coll][item["id"]] = dup["id"]
                    continue
            item = copy.deepcopy(item)
            if item["id"] in out_by:
                new_id = next_id(out[coll], prefix)
                remap[coll][item["id"]] = new_id
                item["id"] = new_id
            out[coll].append(item)
            out_by[item["id"]] = item
    for q in out["questions"]:
        if q.get("rule") in remap["rules"]:
            q["rule"] = remap["rules"][q["rule"]]
    for r in out["rules"]:
        if r.get("superseded_by") in remap["rules"]:
            r["superseded_by"] = remap["rules"][r["superseded_by"]]
        for old, new in remap["questions"].items():
            r["source"] = re.sub(r"\b%s\b" % re.escape(old), new, r.get("source", ""))
    keys = list(dict.fromkeys(a.get("seeded_keys", []) + b.get("seeded_keys", [])))
    if keys:
        out["seeded_keys"] = keys
    seeded = [s for s in (a.get("seeded"), b.get("seeded")) if s]
    if seeded:
        out["seeded"] = min(seeded)
    return out


def cmd_merge_driver(args, data):
    """git merge driver for guidance.json: python3 guidance.py merge-driver %O %A %B"""
    try:
        parts = []
        for path in (args.base, args.ours, args.theirs):
            with open(path, encoding="utf-8") as fh:
                text = fh.read().strip()
            parts.append(json.loads(text) if text else {})
    except (OSError, ValueError):
        sys.exit(1)  # leave it as a conflict; sync aborts the rebase
    merged = merge_data(*parts)
    with open(args.ours, "w", encoding="utf-8") as fh:
        json.dump(merged, fh, indent=1)


# ---------------------------------------------------------------- git sync

def git(*args, check=False):
    return subprocess.run(["git", *args], cwd=ROOT, text=True, capture_output=True)


def with_network_retry(fn):
    """Retry fn on network errors: 2s, 4s, 8s, 16s."""
    for delay in (2, 4, 8, 16, None):
        res = fn()
        if res.returncode == 0 or not NETWORK_ERRORS.search(res.stderr or ""):
            return res
        if delay is None:
            return res
        print("network error, retrying in %ds: %s" % (delay, res.stderr.strip()[:200]))
        time.sleep(delay)


def branch():
    """The memory repo's shared branch: $CALENDAR_MANAGER_MEMORY_BRANCH, else main.
    Never the checked-out branch: a cloud session starts on its own claude/<name> branch,
    and memory pushed there is invisible to every later run."""
    return os.environ.get("CALENDAR_MANAGER_MEMORY_BRANCH") or "main"


def _attr(name):
    return name if REL == "." else REL + "/" + name


ATTRIBUTES = ("%s merge=calendar-guidance\n"
              "%s merge=calendar-render\n"
              "%s merge=calendar-render\n") % (_attr("guidance.json"), _attr("guidance.md"),
                                               _attr("questions.md"))


def configure_git():
    """Merge drivers live in this clone's git config, and their file mapping in
    .git/info/attributes, so a fresh cloud clone merges correctly even if the repo's
    own .gitattributes is missing or edited."""
    gitdir = git("rev-parse", "--git-dir").stdout.strip()
    info = os.path.join(ROOT, gitdir, "info")
    os.makedirs(info, exist_ok=True)
    attrs = os.path.join(info, "attributes")
    try:
        with open(attrs, encoding="utf-8") as fh:
            current = fh.read()
    except OSError:
        current = ""
    if ATTRIBUTES not in current:
        with open(attrs, "a", encoding="utf-8") as fh:
            fh.write(("\n" if current and not current.endswith("\n") else "") + ATTRIBUTES)
    driver = "python3 '%s' merge-driver %%O %%A %%B" % SCRIPT
    git("config", "merge.calendar-guidance.name", "calendar-manager guidance.json union merge")
    git("config", "merge.calendar-guidance.driver", driver)
    git("config", "merge.calendar-render.name", "keep upstream; guidance.py re-renders")
    git("config", "merge.calendar-render.driver", "true")
    if not git("config", "user.email").stdout.strip():
        git("config", "user.email", "calendar-manager@users.noreply.github.com")
    if not git("config", "user.name").stdout.strip():
        git("config", "user.name", "calendar-manager")


def remote_has_branch(br):
    res = with_network_retry(lambda: git("ls-remote", "--heads", "origin", br))
    return res.returncode == 0 and bool(res.stdout.strip())


def rebase_in_progress():
    gitdir = git("rev-parse", "--git-dir").stdout.strip()
    return any(os.path.exists(os.path.join(ROOT, gitdir, d))
               for d in ("rebase-merge", "rebase-apply"))


def pull():
    if not is_repo():
        print("not a git repo (%s): nothing to pull" % HOME)
        return True
    configure_git()
    br = branch()
    if not remote_has_branch(br):
        print("origin/%s does not exist yet: nothing to pull" % br)
        return True
    res = with_network_retry(lambda: git("pull", "--rebase", "--autostash", "origin", br))
    if res.returncode != 0:
        if rebase_in_progress():
            git("rebase", "--abort")
        print("pull failed, left local commits as they were:\n%s" % res.stderr.strip())
        return False
    print("pulled origin/%s" % br)
    return True


def commit_synced(message):
    paths = [_attr(p) for p in SYNCED if os.path.exists(os.path.join(HOME, p))]
    if paths:
        git("add", "--", *paths)
    if git("diff", "--cached", "--quiet").returncode != 0:
        res = git("commit", "-m", message)
        if res.returncode != 0:
            sys.exit("commit failed: %s" % res.stderr.strip())
        return True
    return False


def push(message, attempts=6):
    if not is_repo():
        print("not a git repo (%s): nothing to push" % HOME)
        return True
    configure_git()
    br = branch()
    render(load())
    commit_synced(message)
    if git("rev-parse", "--verify", "-q", "HEAD").returncode != 0:
        print("nothing committed yet: nothing to push")
        return True
    for attempt in range(1, attempts + 1):
        res = with_network_retry(lambda: git("push", "origin", "HEAD:%s" % br))
        if res.returncode == 0:
            print("pushed to origin/%s" % br)
            return True
        if not REJECTED.search(res.stderr or ""):
            print("push failed:\n%s" % res.stderr.strip())
            return False
        # Another run pushed first. Rebase onto it (the merge driver folds guidance.json
        # together), re-render, and try again. Never force.
        print("push rejected (attempt %d), rebasing onto origin/%s" % (attempt, br))
        if not pull():
            return False
        render(load())
        commit_synced("%s (re-rendered after rebase)" % message)
        time.sleep(min(2 * attempt, 10))
    print("push still rejected after %d attempts; the commit is kept locally and the next "
          "sync pushes it" % attempts)
    return False


def cmd_sync(args, data):
    ok = pull() if args.action == "pull" else push(args.message or "sync")
    sys.exit(0 if ok else 3)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    sub.add_parser("where")
    p = sub.add_parser("sync")
    p.add_argument("action", choices=["pull", "push"])
    p.add_argument("--message", "-m")
    p = sub.add_parser("merge-driver")
    p.add_argument("base")
    p.add_argument("ours")
    p.add_argument("theirs")
    p = sub.add_parser("ask")
    p.add_argument("--agent", required=True)
    p.add_argument("--question", required=True)
    p.add_argument("--one-answer", action="store_true",
                   help="one answer settles every day the question names")
    p.add_argument("--default")
    p.add_argument("--context")
    p.add_argument("--event")
    p.add_argument("--checked", help="what you looked at to answer it yourself, and what it said")
    p.add_argument("--only-paul", choices=list(ONLY_PAUL), help="why it still takes Paul")
    p = sub.add_parser("untried")
    p.add_argument("--items", nargs="+", required=True, help="the page's items, as for pick-cards")
    p.add_argument("--first", help="question IDs this run's items wait on, soonest first")
    p.add_argument("--limit", type=int, default=30)
    p = sub.add_parser("settle")
    p.add_argument("qid")
    p.add_argument("--answer", required=True)
    p.add_argument("--basis", required=True, help="the source it rests on")
    p = sub.add_parser("keep")
    p.add_argument("qid")
    p.add_argument("--checked", required=True)
    p.add_argument("--only-paul", required=True, choices=list(ONLY_PAUL))
    p = sub.add_parser("open")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("pick-cards")
    p.add_argument("--items", nargs="+", required=True,
                   help="saved copy of the page's whole items collection, every page of it")
    p.add_argument("--first", help="question IDs this run's items wait on, soonest first")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("day-cards")
    p.add_argument("--items", nargs="+", required=True, help="the page's items, as for pick-cards")
    p = sub.add_parser("answer")
    p.add_argument("qid")
    p.add_argument("--answer", required=True)
    p.add_argument("--rule")
    p.add_argument("--scope")
    p = sub.add_parser("add-rule")
    p.add_argument("--rule", required=True)
    p.add_argument("--scope", default="all")
    p.add_argument("--source")
    p = sub.add_parser("supersede")
    p.add_argument("gid")
    p.add_argument("--rule", required=True)
    p.add_argument("--scope")
    p.add_argument("--source")
    p = sub.add_parser("rules")
    p.add_argument("--json", action="store_true")
    sub.add_parser("tick")
    p = sub.add_parser("candidates")
    p.add_argument("--min-runs", type=int, default=2)
    p = sub.add_parser("promoted")
    p.add_argument("gids", nargs="+")
    args = ap.parse_args()
    if args.cmd == "merge-driver":  # runs inside a locked sync; must not lock again
        return cmd_merge_driver(args, None)
    with locked():
        data = load()
        {
            "init": cmd_init, "ask": cmd_ask, "open": cmd_open, "answer": cmd_answer,
            "add-rule": cmd_add_rule, "supersede": cmd_supersede, "rules": cmd_rules,
            "tick": cmd_tick, "candidates": cmd_candidates, "promoted": cmd_promoted,
            "where": cmd_where, "sync": cmd_sync, "pick-cards": cmd_pick_cards,
            "day-cards": cmd_day_cards, "untried": cmd_untried, "settle": cmd_settle,
            "keep": cmd_keep,
        }[args.cmd](args, data)


if __name__ == "__main__":
    main()
