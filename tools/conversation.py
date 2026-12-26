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


class Turn(BaseModel):
    message: str = Field(max_length=500)
    draft: Draft = Field(default_factory=Draft)


def respond(turn: Turn):
    draft = turn.draft.model_copy()
    msg = turn.message.lower().replace("’", "'").strip(" .?!")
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
    if msg in ("confirm booking", "yes confirm booking", "yes confirm"):
        if not draft.pending or not all((draft.service, draft.day, draft.time, draft.name)):
            return answer("There's nothing to confirm yet.")
        result = book_appointment(draft.name, draft.day, draft.time, draft.service)
        return answer(result["message"], clear=True)
    if re.search(r"\b(hours|opening|timings|price|cost|prices|where|parking|payment|how much|address|cancellation|how long|how late|open|closed|close|discounts?|offers?|group bookings|home service)\b", msg):
        return answer(local_answer(msg)["answer"])
    services = SERVICE.findall(msg)
    days = [match[0] for match in WHEN.finditer(msg)]
    timed = PERIOD_CLOCK.sub(
        lambda m: f"{m[1]} {m[2] or '00'} {'am' if m[3] == 'morning' else 'pm'}", msg)
    times = list(CLOCK.finditer(timed))
    periods = PERIOD.findall(msg)
    choices = CHOICE.findall(msg) if draft.offered else []
    names = [n for n in NAME.findall(msg) if n not in NOT_NAMES]
    if not (services or days or times or draft.service) and not re.search(r"\b(my name is|i'm|i am|this is)\b", msg):
        names = []
    if max(map(len, (services, days, times, names, periods, choices))) > 1 or (times and choices):
        draft.pending = False
        draft.time = ""
        return answer("Please give me one choice at a time.")
    if not any((services, days, times, names, periods, choices)):
        if draft.pending and re.search(r"\b(actually|instead|change|later|earlier|different|wait|wrong|at|make it|\d+)\b", msg):
            draft.pending = False
            draft.time = ""
            return answer("What time should I check instead? Please include AM or PM.")
        if draft.pending:
            return answer("Say confirm booking to book, or cancel to start over.")
        if msg in ("hi", "hello", "hey"):
            return answer("Hi! I'm Ava. How can I help?")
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
    if times:
        draft.time = clock_text(times[0])
        if not periods:
            draft.period = ""
    if (draft.service, draft.day, draft.period) != previous:
        draft.offered = []
    if not draft.service:
        return answer("Which service would you like?")
    if not draft.day:
        return answer(f"What day works for your {draft.service}?")
    available = check_availability(draft.day, draft.service)
    slots = available["available_slots"]
    if not slots:
        draft.day = draft.time = ""
        draft.offered = []
        return answer(available["message"])
    if draft.period:
        slots = [slot for slot in slots if daypart(slot) == draft.period]
        if not slots:
            draft.time = ""
            draft.offered = []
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
        return answer("Who is this for? Say, my name is, followed by your first name.")
    draft.pending = True
    day = date.fromisoformat(draft.day).strftime("%A") + ", " + draft.day
    return answer(f"{draft.service.title()} for {draft.name}, {day} at {draft.time}. "
                  "Say confirm booking, or cancel.")
