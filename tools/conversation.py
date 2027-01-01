"""One browser call, one pending appointment. Only explicit confirmation writes."""
import re
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, Field

from tools.calendar_tool import book_appointment, check_availability, parse_clock, service_key
from tools.local_router import CLOCK, DAY, HOURS, IGNORE, NAME, SERVICE, clock_text, route
from tools.crm_tool import log_lead
from tools.rag_tool import keyword_answer, local_answer, practical_topic
from tools.spoken import spoken
from tools import advice, dialogue, languages, prices, understanding
from tools.booking_language import NEAREST, WINDOW, bounds, minutes, normalize, offered_time, replace_rejected_time

WEEK = "monday tuesday wednesday thursday friday saturday sunday".split()
WHEN = re.compile(r"\b(?:day after tomorrow|tonight)\b|" + DAY.pattern + r"|\b(?:" + "|".join(WEEK) + r")\b")
PERIOD = re.compile(r"\b(morning|afternoon|evening|tonight|any time|anytime)\b")
PERIOD_CLOCK = re.compile(
    r"\b(\d{1,2}|" + "|".join(HOURS) + r")(?:(?::| )(\d{2}|thirty))?"
    r"(?: o'clock)? (?:in the |this )?(morning|afternoon|evening|tonight)\b"
)
CHOICE = re.compile(r"\b(first|second|third|fourth|fifth|last|earliest|latest|that one)\b")
PAUSE = re.compile(
    r"^(?:please )?(?:hold on|hang on|one moment|give me (?:a |one )?(?:minute|second)|"
    r"let me (?:check|think|ask)|not yet|abhi nahi|ruko|ruk jao|ek minute|pause)\b"
    r"|^(?:wait|wait please|just a second)$"
)
RESUME = re.compile(r"(?:resume|continue|go back|let's continue|i'm ready|aage badho|chalo)(?: please)?")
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
    hair_advice: bool = False
    scalp_concern: bool = False
    hygiene_question: bool = False
    hygiene_required: bool = False
    payment_choice: Literal["", "card", "cash", "upi"] = ""
    price_topic: str = Field(default="", max_length=100)
    reply_language: languages.Language = "en"
    service: str = ""
    day: str = ""
    time: str = ""
    name: str = ""
    pending: bool = False
    paused: bool = False
    wedding: bool = False
    asking_budget: bool = False
    menu: list[str] = Field(default_factory=list, max_length=3)
    period: Literal["", "morning", "afternoon", "evening"] = ""
    offered: list[str] = Field(default_factory=list, max_length=12)
    window: tuple[int, int] | None = None
    nearest: bool = False


class Turn(BaseModel):
    history: list = Field(default_factory=list, max_length=8)
    language: languages.Mode = "en"
    message: str = Field(max_length=500)
    draft: Draft = Field(default_factory=Draft)


def respond(turn: Turn):
    draft = turn.draft.model_copy()
    lang, switch = languages.choose(turn.message, turn.language, draft.reply_language)
    draft.reply_language = lang
    msg = replace_rejected_time(normalize(turn.message), draft.time)
    msg = re.sub(r"^no[, ]+(?=(?:actually|make it|change|switch|i meant|let's)\b)", "", msg)

    def answer(text, clear=False, key=None, **values):
        localized = None
        if lang != "en":
            localized = (languages.render(lang, key, draft, **values) if key
                         else languages.local_fact(lang, text, draft))
        reply, speech = localized or (text, spoken(text))
        return {"reply": reply, "speech": speech, "language": lang if localized else "en",
                "draft": Draft(reply_language=lang) if clear else draft}

    if switch:
        return answer("Of course. I'll speak English.", key="switch")

    if re.fullmatch(r"(?:please )?(?:cancel(?: booking)?|start over|forget it|stop|never mind)", msg):
        return answer("I've cleared the request. No appointment was changed.", clear=True, key="cancel")
    guidance = advice.follow_up(msg, draft)
    if guidance:
        return answer(guidance)

    if dialogue.repair_needed(msg):
        return answer(dialogue.clarify(turn.history, draft, msg))
    if re.search(r"\b(?:i'm|i am|i feel) (?:torn|unsure|uncertain|undecided|not sure)\b|"
                 r"\b(?:don't know|dont know|can't decide|no idea) (?:what|which|how|if|whether)\b", msg):
        return answer(dialogue.unresolved(turn.history, draft, msg))

    if not (CLOCK.search(msg) or WHEN.search(msg) or draft.asking_budget):
        quote = prices.explain(msg, draft.price_topic, draft.service)
        if quote:
            draft.price_topic, text = quote
            if lang != "en" and draft.price_topic == "haircut":
                return answer(keyword_answer("haircut")["answer"])
            return answer(text)
    draft.price_topic = ""

    def pause():
        draft.paused = True
        draft.pending = False
        return answer("Take your time. Nothing is booked yet. Type 'resume' or restart the call and say 'resume'.", key="pause")

    if draft.service and PAUSE.search(msg) and not re.search(r"\b(cancel|start over|forget)\b", msg):
        return pause()
    if re.search(r"\b(no|nahi|cancel|stop|never|don't|dont|not|forget|start over)\b", msg):
        return answer("I've cleared the request. No appointment was changed.", clear=True, key="cancel")
    resuming = draft.paused and bool(RESUME.fullmatch(msg))
    if resuming:
        # Fall through to the same calendar check used for a new selection.
        draft.paused = draft.pending = False
        msg = ""
    elif draft.paused:
        draft.pending = False
        topic = practical_topic(msg)
        info = keyword_answer(topic or msg)
        if info["source"] != "fallback" and not (CLOCK.search(msg) or WHEN.search(msg)):
            return answer(info["answer"] + " Type 'resume' to continue.")
        return answer("Your request is paused. Type 'resume' to review it or 'cancel' to clear it.", key="pause")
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
            return answer("There's nothing to confirm yet.", key="none")
        result = book_appointment(draft.name, draft.day, draft.time, draft.service)
        return answer(result["message"], clear=True, key="booked" if result["success"] else "unavailable",
                      code=result.get("appointment_id", ""))
    if re.fullmatch(r"(?:and )?(?:every?thing is good|all good|that's all|thanks|thank you|great|perfect)", msg):
        return answer("You're welcome! Say confirm booking when you're ready." if draft.pending
                      else "You're welcome! Let me know if you need anything else.",
                      key="review" if draft.pending else "welcome")
    if not (resuming or CLOCK.search(msg) or re.search(r"\b(book|reserve|schedule)\b", msg)):
        suggestion = advice.suggest(msg, draft)
        if suggestion:
            if draft.asking_budget and not suggestion.startswith("I couldn't find"):
                return answer(suggestion, key="budget")
            if draft.wedding and not draft.menu and not draft.asking_budget:
                return answer(suggestion, key="wedding")
            return answer(suggestion)
    menu_choice = advice.choose_service(msg, draft)
    if menu_choice == "":
        return answer("Which service did you mean? Please say its name.", key="service")
    if menu_choice:
        msg = menu_choice
    elif draft.menu and msg in ("yes", "yes please", "sure", "ok", "okay"):
        if draft.hair_advice and all(item.startswith("Haircut (") for item in draft.menu):
            msg = "haircut"
        elif len(draft.menu) > 1:
            return answer("Which service would you like me to check?", key="service")
        else:
            msg = advice.choose_service("that one", draft)
    nearest = bool(NEAREST.search(msg)) or (msg == "earliest" and not draft.offered)
    topic = practical_topic(msg)
    if topic and not (nearest or CLOCK.search(msg) or WHEN.search(msg) or NAME.search(msg)):
        return answer(local_answer(topic)["answer"])
    if not nearest and re.search(r"\b(hours|opening|timings|price|cost|prices|where|parking|payment|how much|address|cancellation|how long|how late|open|closed|close|discounts?|offers?|group bookings|home service)\b", msg):
        info = local_answer(msg)
        if not info["context"]:
            return answer(dialogue.unresolved(turn.history, draft, msg))
        return answer(info["answer"])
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
        return answer("Please give me one choice at a time.", key="retry")
    # Only interpret preferences. Dates, names, exact times and confirmation
    # must come from the caller. Never route generated text back into respond.
    intent = None
    if (not resuming and (draft.service or services) and not any((times, names, periods, choices, nearest, windows, selected))
            and not re.search(r"\b(?:confirm|conform|or|another day|different day)\b", msg)):
        if draft.time and re.search(r"\b(?:too late|bahut late|bahut der|sooner|(?:thoda|thodi) (?:aur )?pehle)\b", msg):
            intent = "earlier"
        elif draft.time and re.search(r"\b(?:too early|bahut jaldi)\b", msg):
            intent = "later"
        elif re.fullmatch(r"(?:thoda|thodi) (?:aur )?pehle(?: ho sakta hai| milega)?", msg):
            intent = "earlier"
        elif re.fullmatch(r"(?:thoda|thodi) (?:aur )?(?:late|baad mein)(?: ho sakta hai| milega)?", msg):
            intent = "later"
        else:
            intent = understanding.scheduling(msg, selected=bool(draft.time), active=bool(draft.service))
    if intent == "pause":
        return pause()
    if intent == "clarify":
        draft.time = ""
        draft.pending = False
        return answer("Would a later time work better? Please tell me a time with AM or PM.")
    if intent in ("parking", "payment", "address", "home"):
        topic = "home service" if intent == "home" else intent
        return answer(keyword_answer(topic)["answer"])
    if intent == "soonest":
        nearest = True
    elif intent in ("morning", "afternoon", "evening"):
        periods = [intent]
    elif intent == "repeat" and draft.day and not (days or services):
        if draft.pending:
            return answer(f"{draft.service.title()} for {draft.name} on {draft.day} at {draft.time}. "
                          "Say confirm booking, or cancel.", key="review")
        if draft.time:
            return answer(f"You chose {draft.time} on {draft.day}. What first name should I use?", key="name")
        if draft.offered:
            return answer(f"On {draft.day}, I offered " + ", ".join(draft.offered) + ". Which works?", key="slots")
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
    if not any((resuming, services, days, times, names, periods, choices, nearest, windows, selected, intent)):
        if msg in ("hi", "hello", "hey"):
            return answer("Hi! I'm Ava. How can I help?", key="hello")
        if not draft.service and not draft.pending:
            info = keyword_answer(msg)
            if info["source"] != "fallback":
                return answer(info["answer"])
            return answer(dialogue.unresolved(turn.history, draft, msg))
        if draft.pending and re.search(r"\b(actually|instead|change|later|earlier|different|wait|wrong|at|make it|another|move|push|late|early|pehle|baad|\d+)\b", msg):
            draft.pending = False
            draft.time = ""
            return answer("What time should I check instead? Please include AM or PM.")
        if draft.pending:
            return answer("Say confirm booking to book, or cancel to start over.", key="review")
        if len(msg.split()) > 2:
            return answer(dialogue.unresolved(turn.history, draft, msg))
        if draft.offered and not draft.time:
            return answer("Which time works for you? I have " + ", ".join(draft.offered) + ".", key="slots")
        if draft.service and not draft.day:
            return answer(f"What day works for your {draft.service}? I can also check the nearest slot.", key="day")
        return answer(local_answer(msg)["answer"])

    draft.pending = False
    draft.menu = []
    draft.asking_budget = False
    previous = (draft.service, draft.day, draft.period)
    if services:
        service = service_key(services[0].replace("hair cut", "haircut"))
        draft.hair_advice = draft.scalp_concern = draft.hygiene_question = False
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
        return answer("Which service would you like?", key="service")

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
                              "Say 'that one' or ask for another day.", key="one")
        return answer("I couldn't find a matching opening in the next 30 days. Try another time range.")
    if not draft.day:
        return answer(f"What day works for your {draft.service}?", key="day")
    available = check_availability(draft.day, draft.service)
    slots = available["available_slots"]
    if not slots:
        draft.day = draft.time = ""
        draft.offered = []
        return answer(available["message"], key="closed" if "Sundays" in available["message"] else "unavailable")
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
            return answer("Which time do you mean? I have " + ", ".join(slots) + ".", key="slots")
        # Resolve against the last list the caller heard, then recheck availability.
        draft.time = draft.offered[index]
    if draft.time not in slots:
        prefix = "That time isn't available. " if draft.time else ""
        draft.time = ""
        draft.offered = slots
        if len(slots) == 1:
            return answer(prefix + f"I have {slots[0]} on {draft.day}. Say 'that one' to choose it.", key="one")
        return answer(prefix + f"On {draft.day}, I have " + ", ".join(slots) + ". What time works?", key="slots")
    if not draft.name:
        return answer(f"{draft.time} works. What first name should I use?", key="name")
    draft.pending = True
    day = date.fromisoformat(draft.day).strftime("%A") + ", " + draft.day
    return answer(f"{draft.service.title()} for {draft.name}, {day} at {draft.time}. "
                  "Say confirm booking, or cancel.", key="review")
