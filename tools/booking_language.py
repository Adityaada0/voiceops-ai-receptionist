"""Normalize common mixed-language booking phrases before intent matching."""
import re

from tools.calendar_tool import parse_clock
from tools.local_router import CLOCK, HOURS, clock_text

PHRASES = {
    "hello": "नमस्ते|नमस्कार|namaste",
    "parking": "पार्किंग", "payment": "पेमेंट|भुगतान|यूपीआई",
    "cancel": "रद्द करो|कैंसिल|रहने दो", "ruko": "रुको", "resume": "जारी रखो",
    "budget": "बजट", "shaadi": "शादी",
    "afternoon": "dopahar|दोपहर|lunch ke baad|after lunch",
    "morning": "subah|subha|सुबह|सुबहा|lunch se pehle|before lunch",
    "evening": "shaam|sham|शाम|after work|office ke baad",
    "nearest": "sabse jaldi|sabse pehle|सबसे जल्दी|सबसे पहले",
    "haircut": "हेयरकट|हेयर कट|बाल कटवाने|बाल कटवाना|बाल कटाने|बाल कटाना|baal katwane",
    "facial": "फेशियल", "spa": "स्पा", "hair color": "हेयर कलर",
    "today": "aaj|आज", "tomorrow": "kal|कल", "day after tomorrow": "parso|parson|परसों",
    "monday": "somvar|somwar|सोमवार|मंडे", "tuesday": "mangalwar|मंगलवार",
    "wednesday": "budhwar|बुधवार", "thursday": "guruwar|गुरुवार",
    "friday": "shukrawar|शुक्रवार", "saturday": "shanivar|शनिवार", "sunday": "ravivar|रविवार",
    "first": "pehla|pahla|पहला",
    "second": "dusra|doosra|दूसरा", "third": "teesra|तीसरा",
    "that one": "wahi wala|wo wala|वही वाला",
    "my name is": "mera naam|mera nam|मेरा नाम",
    "nahi": "nahi|nahin|नहीं|कैंसल", "confirm": "कन्फर्म|कंफर्म",
    "yes": "haan|han|हाँ|हां", "booking": "बुकिंग",
    "kar do": "कर दो|करदो|kardo", "thanks": "shukriya|धन्यवाद|शुक्रिया|theek hai|ठीक है",
    "price": "kitne ka|kitna lagega|कितने का|कितना लगेगा|कितने पैसे|कितना खर्च|दाम|कीमत",
    "opening hours": "kab khulte ho|कब खुलते हो|कब खुलता है",
    "baje": "बजे", "se": "से", "saadhe": "साढ़े|साढे|sadhe",
}
NUMBERS = dict(zip("ek do teen chaar paanch chhe saat aath nau das gyarah barah".split(), range(1, 13)))
NUMBERS.update(zip("एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह".split(), range(1, 13)))
NUMBERS.update(zip(HOURS, range(1, 13)))
NUMBER = r"(?:\d{1,2}|" + "|".join(NUMBERS) + r")"
ENDPOINT = rf"({NUMBER})(?:(?::| )(\d\d|thirty))?\s*([ap]m)?(?:\s*baje)?"
WINDOW = re.compile(rf"(?<![\w:-])(?:between\s+{ENDPOINT}\s*and\s*{ENDPOINT}|"
                    rf"{ENDPOINT}\s*(?:to|se|[-–])\s*{ENDPOINT})(?![\w:-])")
NEAREST = re.compile(r"\b(nearest|closest|soonest|jaldi se jaldi|next (?:available|slot|opening|free)|"
                     r"earliest (?:slot|date|available|appointment)|first available|asap|as soon as possible)\b")


def normalize(text):
    text = text.lower().replace("’", "'").strip(" .?!।")
    text = re.sub(r"\b([ap])\.?\s*m\.?(?!\w)", r"\1m", text)
    if text in ("बुकिंग पक्की करो", "बुकिंग पक्की कर दो", "booking pakki karo"):
        return "confirm booking"
    for replacement, words in PHRASES.items():
        text = re.sub(rf"(?<!\w)(?:{words})(?!\w)", replacement, text)
    text = re.sub(rf"\bsaadhe ({NUMBER})\b", r"\1:30", text)
    return " ".join(text.split())


def replace_rejected_time(text, selected):
    """Only discard a negated time when it matches the current selection."""
    if not selected:
        return text
    match = (re.fullmatch(rf"not (?P<old>{ENDPOINT})[, ]+make it (?P<new>.+)", text)
             or re.fullmatch(rf"(?P<old>{ENDPOINT}) nahi[, ]+(?P<new>.+) kar do", text))
    if not match or not CLOCK.fullmatch(match["new"]):
        return text
    old = CLOCK.fullmatch(match["old"])
    rejected = clock_text(old) if old else offered_time(match["old"], [selected])
    return match["new"] if rejected == selected else text


def minutes(slot):
    t = parse_clock(slot)
    return t.hour * 60 + t.minute


def bounds(match):
    def candidates(hour, minute, suffix):
        h = int(NUMBERS.get(hour, hour))
        m = 30 if minute == "thirty" else int(minute or 0)
        if not 1 <= h <= 12 or m > 59:
            return []
        return [60 * (h % 12 + offset) + m for period, offset in (("am", 0), ("pm", 12))
                if suffix == period or (not suffix and 7 <= h % 12 + offset <= 21)]

    parts = match.groups()[:6] if match[1] else match.groups()[6:]
    pairs = [(a, b) for a in candidates(*parts[:3]) for b in candidates(*parts[3:]) if a < b]
    return min(pairs, key=lambda pair: pair[1] - pair[0], default=None)


def offered_time(text, offered):
    match = re.fullmatch(rf"(?:at )?({NUMBER})(?::(\d\d))?(?: baje)?(?: wala| please| वाला)?", text)
    if not match:
        return None
    hour = int(NUMBERS.get(match[1], match[1]))
    matches = [s for s in offered if parse_clock(s) and 1 <= hour <= 12
               and parse_clock(s).hour % 12 == hour % 12
               and parse_clock(s).minute == int(match[2] or 0)]
    return matches[0] if len(matches) == 1 else None
