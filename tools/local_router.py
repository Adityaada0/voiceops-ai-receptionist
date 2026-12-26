"""Small, deterministic grammar for the salon. Ambiguity must not create bookings."""
import re
from datetime import date, timedelta

from tools.calendar_tool import SCHEDULE, service_key

HOURS = "one two three four five six seven eight nine ten eleven twelve".split()
CLOCK = re.compile(r"\b(\d{1,2}|" + "|".join(HOURS) +
                   r")(?:(?::| )(\d{2}|thirty))?\s*([ap])\.?\s*m\.?(?!\w)")
DAY = re.compile(r"\b(today|tomorrow|\d{4}-\d{2}-\d{2})\b")
SERVICE = re.compile(r"\b(hair colou?r|hair ?cut|hair spa|beard trim|" + "|".join(SCHEDULE) + r")\b")
NAME = re.compile(r"\b(?:my name is|name is|i am|i'm|this is|for)\s+([^\W\d_][\w'-]*)")
IGNORE = set("a an me today tomorrow next the my this haircut hair facial spa manicure pedicure beard".split())


def reply(text):
    return {"tool_calls": [], "content": text}


def call(tool, **args):
    return {"tool_calls": [{"name": tool, "arguments": args}], "content": None}


def clock_text(clock):
    hour, minutes, period = clock.groups()
    if hour in HOURS:
        hour = HOURS.index(hour) + 1
    minutes = "30" if minutes == "thirty" else minutes or "00"
    return f"{int(hour)}:{minutes} {period.upper()}M"


def route(message, history):
    msg = message.lower().strip()
    if re.search(r"\b(call me back|callback|call back)\b", msg):
        phone = re.search(r"(?<!\d)\+?\d[\d -]{6,18}\d(?!\d)", msg)
        if not phone:
            return reply("Please include your phone number in the callback request.")
        names = [n for n in NAME.findall(msg) if n not in IGNORE]
        return call("log_lead", name=names[-1].title() if names else "Caller",
                    phone=phone[0], inquiry=message)
    if "cancellation" in msg or "cancel policy" in msg:
        return call("answer_faq", question=message)
    if re.search(r"\b(cancel|reschedule|change|move|don't|dont|not|never|stop|cancelled)\b", msg):
        return reply("I haven't changed any bookings. Please contact the salon for changes.")
    if re.fullmatch(r"(hi|hello|hey)[!. ]*", msg):
        return reply("Hello! I can check salon hours, prices or appointment times.")
    clock = CLOCK.search(msg)
    # Only inherit a pending availability question from the immediately preceding turn.
    previous = history[-1] if history and isinstance(history[-1], dict) else {}
    offer = re.search(r"Available for ([a-z ]+) on (\d{4}-\d\d-\d\d):",
                      str(previous.get("content", ""))) if previous.get("role") == "assistant" else None
    followup = offer and clock and re.fullmatch(
        r"(?:at |yes |book |book it at )?" + re.escape(clock[0]) +
        r"(?: for [a-z'-]+)?(?: please)?[.! ]*", msg)
    wants = re.search(r"\b(book|reserve|schedule)\b", msg)
    if "group bookings" in msg or "walk-in" in msg:
        return call("answer_faq", question=message)
    if not (followup or wants or re.search(r"\b(appointments?|slots?|available|availability)\b", msg)):
        return call("answer_faq", question=message)
    services = SERVICE.findall(msg)
    days = DAY.findall(msg)
    if len(days) > 1 or len(services) > 1 or len(CLOCK.findall(msg)) > 1:
        return reply("Please choose one service, date and time at a time.")
    if not services and not followup:
        return reply("Which service and date? Try: haircut slots tomorrow.")
    service = service_key(services[0].replace("hair cut", "haircut") if services else offer[1])
    if not days and not followup:
        return reply("Please include today, tomorrow or a date like YYYY-MM-DD with your request.")
    day = days[0] if days else offer[2]
    if day in ("today", "tomorrow"):
        day = (date.today() + timedelta(days=int(day == "tomorrow"))).isoformat()
    if re.search(r"\b(day after tomorrow|yesterday|instead|except|unless)\b", msg):
        return reply("Please repeat the request with just one date in YYYY-MM-DD format.")
    if not clock or not (wants or followup) or re.search(r"\b(check|available|availability|slots?|can i|how|if)\b", msg):
        return call("check_availability", date=day, service=service)
    when = clock_text(clock)
    names = [n for n in NAME.findall(msg) if n not in IGNORE]
    if not names:
        return reply(f"Please repeat the request with a name, like 'Book {service} on {day} at {when} for Priya'.")
    return call("book_appointment", name=names[-1].title(), date=day,
                time=when, service=service, phone="")
