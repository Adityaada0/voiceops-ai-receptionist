"""One browser call, one pending appointment. Only explicit confirmation writes."""
import re
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, Field

from tools.calendar_tool import book_appointment, check_availability, parse_clock, service_key
from tools.local_router import CLOCK, DAY, HOURS, IGNORE, NAME, SERVICE, clock_text, route
from tools.crm_tool import log_lead
from tools.rag_tool import local_answer
from tools.spoken import spoken
from tools import understanding
from tools.booking_language import NEAREST, WINDOW, bounds, minutes, normalize, offered_time

WEEK = "monday tuesday wednesday thursday friday saturday sunday".split()
WHEN = re.compile(r"\b(?:day after tomorrow|tonight)\b|" + DAY.pattern + r"|\b(?:" + "|".join(WEEK) + r")\b")
PERIOD = re.compile(r"\b(morning|afternoon|evening|tonight|any time|anytime)\b")
PERIOD_CLOCK = re.compile(
    r"\b(\d{1,2}|" + "|".join(HOURS) + r")(?:(?::| )(\d{2}|thirty))?"
    r"(?: o'clock)? (?:in the |this )?(morning|afternoon|evening|tonight)\b"
)
CHOICE = re.compile(r"\b(first|second|third|fourth|fifth|last|earliest|latest|that one)\b")
POSITIONS = {"first": 0, "second": 1, "third": 2, "fourth": 3, "fifth": 4,
             "earliest": 0, "latest": -1, "last": -1, "that one": 0}
NOT_NAMES = IGNORE.union(HOURS, WEEK, {"at", "in", "an", "any", "another", "some",
                                     "new", "customers", "newcomers", "day", "tonight",
                                     "morning", "evening", "afternoon", "looking", "thinking",
                                     "trying", "booking", "interested", "free", "available"}, POSITIONS)


def daypart(slot):
    hour = parse_clock(slot).hour
    return "morning" if hour < 12 else "afternoon" if hour < 17 else "evening"


def resolve_day(value):
    today = date.today()
    if value in WEEK:
        # A weekday alone means its next occurrence, including seven days from today.
        return (today + timedelta(days=(WEEK.index(value) - today.weekday()) % 7 or 7)).isoformat()
    offsets = {"today": 0, "tonight": 0, "tomorrow": 1, "day after tomorrow": 2}
    if value in offsets:
        return (today + timedelta(days=offsets[value])).isoformat()
    return value


class Draft(BaseModel):
    service: str = ""
    day: str = ""
    time: str = ""
    name: str = ""
    pending: bool = False
    period: Literal["", "morning", "afternoon", "evening"] = ""
    offered: list[str] = Field(default_factory=list, max_length=12)
    window: tuple[int, int] | None = None
    nearest: bool = False


class Turn(BaseModel):
    message: str = Field(max_length=500)
    draft: Draft = Field(default_factory=Draft)


def respond(turn: Turn):
    draft = turn.draft.model_copy()
    msg = normalize(turn.message)
    msg = re.sub(r"^no[, ]+(?=(?:actually|make it|change|switch|i meant|let's)\b)", "", msg)

    def answer(text, clear=False):
        return {"reply": text, "speech": spoken(text), "draft": Draft() if clear else draft}

    if re.search(r"\b(no|cancel|stop|never|don't|dont|not|forget|start over)\b", msg):
        return answer("I've cleared the request. No appointment was changed.", clear=True)
    if re.search(r"\b(call me back|callback|call back)\b", msg):
        decision = route(msg, [])
        if decision["tool_calls"]:
            tool = decision["tool_calls"][0]
            if tool["name"] == "log_lead":
                return answer(log_lead(**tool["arguments"])["message"])
        return answer(decision["content"] or "Please include a phone number.")
    if draft.pending and msg in ("conform", "conform booking"):
        return answer("Did you mean confirm? Say 'confirm booking' to save it, or 'cancel'.")
    if re.fullmatch(r"(?:yes[, ]+)?confirm(?: booking)?(?: kar do)?", msg):
        if not draft.pending or not all((draft.service, draft.day, draft.time, draft.name)):
            return answer("There's nothing to confirm yet.")
        result = book_appointment(draft.name, draft.day, draft.time, draft.service)
        return answer(result["message"], clear=True)
    if re.fullmatch(r"(?:and )?(?:every?thing is good|all good|that's all|thanks|thank you|great|perfect)", msg):
        return answer("You're welcome! Say confirm booking when you're ready." if draft.pending
                      else "You're welcome! Let me know if you need anything else.")
    nearest = bool(NEAREST.search(msg)) or (msg == "earliest" and not draft.offered)
    if not nearest and re.search(r"\b(hours|opening|timings|price|cost|prices|where|parking|payment|how much|address|cancellation|how long|how late|open|closed|close|discounts?|offers?|group bookings|home service)\b", msg):
        return answer(local_answer(msg)["answer"])
    services = SERVICE.findall(msg)
    days = [match[0] for match in WHEN.finditer(msg)]
    timed = PERIOD_CLOCK.sub(
        lambda m: f"{m[1]} {m[2] or '00'} {'am' if m[3] == 'morning' else 'pm'}", msg)
    windows = list(WINDOW.finditer(msg))
    times = list(CLOCK.finditer(WINDOW.sub(" ", timed)))
    if (not windows and re.search(r"\bbetween\b", msg)) or (nearest and times):
        draft.time = ""
        draft.pending = False
        return answer("What time range should I check? Please include AM or PM at both ends.")
    selected = offered_time(msg, draft.offered)
    periods = PERIOD.findall(msg)
    choices = CHOICE.findall(msg) if draft.offered and not nearest else []
    names = [n for n in NAME.findall(msg) if n not in NOT_NAMES and not NEAREST.search(n)]
    hindi_name = re.search(r"my name is ([\u0900-\u0963]+)", msg)
    if hindi_name:
        names = [hindi_name[1]]
    if not (services or days or times or draft.service) and not re.search(r"\b(my name is|i'm|i am|this is)\b", msg):
        names = []
    if ((draft.time or (draft.offered and turn.message.strip().istitle())) and not draft.name
            and not any((services, days, times, periods, choices, nearest, selected))
            and re.fullmatch(r"[a-z][a-z'-]{1,39}|[\u0900-\u0963]{2,40}", msg) and msg not in NOT_NAMES
            and msg not in "ok okay yes hi hey hello wait sure please book confirm conform hmm maybe later earlier change what why when how anything something alright fine".split()):
        names = [msg]
    if (max(map(len, (services, days, times, names, periods, choices, windows))) > 1
            or sum(map(bool, (times, choices, windows))) > 1):
        draft.pending = False
        draft.time = ""
        return answer("Please give me one choice at a time.")
    # Only interpret preferences. Dates, names, exact times and confirmation
    # must come from the caller. Never route generated text back into respond.
    intent = None
    if ((draft.service or services) and not any((times, names, periods, choices, nearest, windows, selected))
            and not re.search(r"\b(?:confirm|conform|or|another day|different day)\b", msg)):
        if re.fullmatch(r"(?:thoda|thodi) (?:aur )?pehle(?: ho sakta hai| milega)?", msg):
            intent = "earlier"
        elif re.fullmatch(r"(?:thoda|thodi) (?:aur )?(?:late|baad mein)(?: ho sakta hai| milega)?", msg):
            intent = "later"
        else:
            intent = understanding.scheduling(msg)
    if intent == "soonest":
        nearest = True
    elif intent in ("morning", "afternoon", "evening"):
        periods = [intent]
    elif intent == "repeat" and draft.day and not (days or services):
        if draft.pending:
            return answer(f"{draft.service.title()} for {draft.name} on {draft.day} at {draft.time}. "
                          "Say confirm booking, or cancel.")
        if draft.time:
            return answer(f"You chose {draft.time} on {draft.day}. What first name should I use?")
        if draft.offered:
            return answer(f"On {draft.day}, I offered " + ", ".join(draft.offered) + ". Which works?")
    elif intent in ("earlier", "later") and not (days or services):
        anchor = draft.time or (draft.offered[0] if len(draft.offered) == 1 else "")
        draft.pending = False
        draft.time = ""
        if not draft.day or not parse_clock(anchor):
            return answer("Which time would you prefer? Please include AM or PM.")
        cutoff = minutes(anchor)
        draft.window = (0, cutoff - 1) if intent == "earlier" else (cutoff + 1, 1439)
        draft.period = ""
        draft.offered = []
    else:
        intent = None
    if not any((services, days, times, names, periods, choices, nearest, windows, selected, intent)):
        if draft.pending and re.search(r"\b(actually|instead|change|later|earlier|different|wait|wrong|at|make it|another|move|push|late|early|pehle|baad|\d+)\b", msg):
            draft.pending = False
            draft.time = ""
            return answer("What time should I check instead? Please include AM or PM.")
        if draft.pending:
            return answer("Say confirm booking to book, or cancel to start over.")
        if msg in ("hi", "hello", "hey"):
            return answer("Hi! I'm Ava. How can I help?")
        if draft.offered and not draft.time:
            return answer("Which time works for you? I have " + ", ".join(draft.offered) + ".")
        if draft.service and not draft.day:
            return answer(f"What day works for your {draft.service}? I can also check the nearest slot.")
        return answer(local_answer(msg)["answer"])

    draft.pending = False
    previous = (draft.service, draft.day, draft.period)
    if services:
        service = service_key(services[0].replace("hair cut", "haircut"))
        if draft.service and service != draft.service:
            draft.time = ""
        draft.service = service
    if days:
        day = resolve_day(days[0])
        if draft.day and day != draft.day:
            draft.time = ""
        draft.day = day
    if names:
        draft.name = names[0].title()
    if periods:
        draft.period = {"tonight": "evening", "anytime": "", "any time": ""}.get(periods[0], periods[0])
        draft.time = ""
    if windows:
        draft.time = ""
        draft.offered = []
        draft.window = bounds(windows[0])
        if not draft.window:
            return answer("What time range should I check? Please include AM or PM at both ends.")
        if not periods:
            draft.period = ""
    elif periods or times or selected:
        draft.window = None
    if times or selected:
        draft.time = selected or clock_text(times[0])
        if not periods:
            draft.period = ""
    if (draft.service, draft.day, draft.period) != previous:
        draft.offered = []
    if nearest:
        draft.nearest = not days
        draft.time = ""
        draft.offered = []
    elif days:
        draft.nearest = False
    if not draft.service:
        return answer("Which service would you like?")

    def matching(slots):
        return [s for s in slots if (not draft.period or daypart(s) == draft.period)
                and (not draft.window or draft.window[0] <= minutes(s) <= draft.window[1])]

    if draft.nearest:
        draft.nearest = False
        draft.day = ""
        today = date.today()
        for offset in range(30):
            day = (today + timedelta(days=offset)).isoformat()
            slots = matching(check_availability(day, draft.service)["available_slots"])
            if slots:
                draft.day = day
                draft.offered = slots[:1]
                return answer(f"My next {draft.service} opening is {day} at {slots[0]}. "
                              "Say 'that one' or ask for another day.")
        return answer("I couldn't find a matching opening in the next 30 days. Try another time range.")
    if not draft.day:
        return answer(f"What day works for your {draft.service}?")
    available = check_availability(draft.day, draft.service)
    slots = available["available_slots"]
    if not slots:
        draft.day = draft.time = ""
        draft.offered = []
        return answer(available["message"])
    if draft.period or draft.window:
        slots = matching(slots)
        if not slots:
            draft.time = ""
            draft.offered = []
            if draft.window:
                return answer("No openings in that range. Try another day or say any time.")
            return answer(f"I have no {draft.period} slots for {draft.service} on {draft.day}. "
                          "Try another day or say any time.")
    if choices:
        index = POSITIONS[choices[0]]
        if (not draft.offered or index >= len(draft.offered)
                or (choices[0] == "that one" and len(draft.offered) != 1)):
            draft.time = ""
            draft.offered = slots
            return answer("Which time do you mean? I have " + ", ".join(slots) + ".")
        # Resolve against the last list the caller heard, then recheck availability.
        draft.time = draft.offered[index]
    if draft.time not in slots:
        prefix = "That time isn't available. " if draft.time else ""
        draft.time = ""
        draft.offered = slots
        if len(slots) == 1:
            return answer(prefix + f"I have {slots[0]} on {draft.day}. Say 'that one' to choose it.")
        return answer(prefix + f"On {draft.day}, I have " + ", ".join(slots) + ". What time works?")
    if not draft.name:
        return answer(f"{draft.time} works. What first name should I use?")
    draft.pending = True
    day = date.fromisoformat(draft.day).strftime("%A") + ", " + draft.day
    return answer(f"{draft.service.title()} for {draft.name}, {day} at {draft.time}. "
                  "Say confirm booking, or cancel.")
