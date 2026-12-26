"""One browser call, one pending appointment. Only explicit confirmation writes."""
import re
from datetime import date, timedelta

from pydantic import BaseModel, Field

from tools.calendar_tool import book_appointment, check_availability, service_key
from tools.local_router import CLOCK, DAY, HOURS, IGNORE, NAME, SERVICE, clock_text
from tools.rag_tool import local_answer
from tools.spoken import spoken

WEEK = "monday tuesday wednesday thursday friday saturday sunday".split()
WHEN = re.compile(DAY.pattern + r"|\b(?:" + "|".join(WEEK) + r")\b")
NOT_NAMES = IGNORE.union(HOURS, WEEK, {"at", "in", "an", "any", "another", "some",
                                     "new", "first", "customers", "newcomers"})


def resolve_day(value):
    today = date.today()
    if value in WEEK:
        # A weekday alone means its next occurrence, including seven days from today.
        return (today + timedelta(days=(WEEK.index(value) - today.weekday()) % 7 or 7)).isoformat()
    if value in ("today", "tomorrow"):
        return (today + timedelta(days=int(value == "tomorrow"))).isoformat()
    return value


class Draft(BaseModel):
    service: str = ""
    day: str = ""
    time: str = ""
    name: str = ""
    pending: bool = False


class Turn(BaseModel):
    message: str = Field(max_length=500)
    draft: Draft = Field(default_factory=Draft)


def respond(turn: Turn):
    draft = turn.draft.model_copy()
    msg = turn.message.lower().strip(" .?!")

    def answer(text, clear=False):
        return {"reply": text, "speech": spoken(text), "draft": Draft() if clear else draft}

    if re.search(r"\b(no|cancel|stop|never|don't|dont|not|forget|start over)\b", msg):
        return answer("I've cleared the request. No appointment was changed.", clear=True)
    if msg in ("confirm booking", "yes confirm booking", "yes confirm"):
        if not draft.pending or not all((draft.service, draft.day, draft.time, draft.name)):
            return answer("There's nothing to confirm yet.")
        result = book_appointment(draft.name, draft.day, draft.time, draft.service)
        return answer(result["message"], clear=True)
    if re.search(r"\b(hours|opening|timings|price|cost|prices|where|parking|payment|how much|address|cancellation)\b", msg):
        return answer(local_answer(msg)["answer"])
    services = SERVICE.findall(msg)
    days = [match[0] for match in WHEN.finditer(msg)]
    times = list(CLOCK.finditer(msg))
    names = [n for n in NAME.findall(msg) if n not in NOT_NAMES]
    if not (services or days or times or draft.service) and not re.search(r"\b(my name is|i'm|i am|this is)\b", msg):
        names = []
    if max(map(len, (services, days, times, names))) > 1 or "day after tomorrow" in msg:
        draft.pending = False
        return answer("Please give me one choice at a time.")
    if not any((services, days, times, names)):
        if draft.pending:
            return answer("Say confirm booking to book, or cancel to start over.")
        if msg in ("hi", "hello", "hey"):
            return answer("Hi! I'm Ava. How can I help?")
        return answer(local_answer(msg)["answer"])

    draft.pending = False
    if services:
        service = service_key(services[0].replace("hair cut", "haircut"))
        if service != draft.service:
            draft.time = ""
        draft.service = service
    if days:
        day = resolve_day(days[0])
        if day != draft.day:
            draft.time = ""
        draft.day = day
    if names:
        draft.name = names[0].title()
    if times:
        draft.time = clock_text(times[0])
    if not draft.service:
        return answer("Which service would you like?")
    if not draft.day:
        return answer(f"What day works for your {draft.service}?")
    available = check_availability(draft.day, draft.service)
    slots = available["available_slots"]
    if not slots:
        draft.day = draft.time = ""
        return answer(available["message"])
    if draft.time not in slots:
        prefix = "That time isn't available. " if draft.time else ""
        draft.time = ""
        return answer(prefix + "I have " + ", ".join(slots) + ". What time works?")
    if not draft.name:
        return answer("Who is this for? Say, my name is, followed by your first name.")
    draft.pending = True
    day = date.fromisoformat(draft.day).strftime("%A, %B %d")
    return answer(f"{draft.service.title()} for {draft.name}, {day} at {draft.time}. "
                  "Say confirm booking, or cancel.")
