"""Local browser dialogue. Conversation state, prices and calendar values stay canonical."""
import re
from datetime import date
from typing import Literal

Language = Literal["en", "hi", "hinglish"]
Mode = Literal["auto", "en", "hi", "hinglish"]
DEV = re.compile(r"[\u0900-\u097f]")
MIXED = re.compile(r"\b(mujhe|saadhe|pehla|dusra|gyarah|chahiye|hai|hain|kar do|mera naam|kab|khulte|kitne|kitna|kya|"
                   r"milega|baje|kal|aaj|shaam|subah|haan|nahi|wala|shukriya|shaadi|namaste|ruko)\b")


def choose(text, mode, previous):
    if mode != "auto":
        return mode, False
    raw = text.lower().strip(" .?!।")
    for key, languages in (("hi", "hindi|हिंदी|हिन्दी"), ("hinglish", "hinglish|हिंग्लिश"),
                           ("en", "english|अंग्रेजी|अंग्रेज़ी|इंग्लिश")):
        if re.fullmatch(rf"(?:(?:please )?(?:speak |switch to |talk in ))?(?:{languages})"
                        r"(?: (?:please|mein|me|में|में बोलो|mein bolo|me bolo|mein baat karo))?", raw):
            return key, True
    if DEV.search(raw):
        return "hi", False
    if MIXED.search(raw):
        return "hinglish", False
    if re.search(r"\b(please|could|would|what|when|where|how|my name|i need|i want|thank you)\b", raw):
        return "en", False
    return previous, False  # Names, numbers and short answers keep the previous language.


SERVICES = {"haircut": "हेयरकट", "hair color": "हेयर कलर", "facial": "फ़ेशियल",
            "spa": "हेयर स्पा", "beard": "दाढ़ी की ट्रिमिंग", "manicure": "मैनीक्योर",
            "pedicure": "पेडीक्योर"}
MONTHS = "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split()
HOURS = "बारह एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह".split()


def spoken_hi(text):
    def day(m):
        try:
            d = date.fromisoformat(m[0])
        except ValueError:
            return m[0]
        return f"{d.day} {MONTHS[d.month-1]} {d.year}"

    def clock(m):
        h, minute = int(m[1]), int(m[2])
        hour = h % 12 + (12 if m[3] == "PM" else 0)
        period = "सुबह" if hour < 12 else "दोपहर" if hour < 17 else "शाम" if hour < 20 else "रात"
        if minute == 30:
            return f"{period} साढ़े {HOURS[h]} बजे"
        return f"{period} {HOURS[h]} बजे" + (f" {minute} मिनट" if minute else "")

    text = re.sub(r"\d{4}-\d\d-\d\d", day, text)
    text = re.sub(r"\b(1[0-2]|0?[1-9]):([0-5]\d) (AM|PM)\b", clock, text)
    text = re.sub(r"APT-(\d+)", lambda m: "ए पी टी " + " ".join(m[1]), text)
    return text.replace("बजे पर", "बजे").replace("UPI", "यू पी आई").replace("।", ".")


# Hindi, Roman Hinglish for the chat, and a pronunciation override when needed.
LINES = {
    "hours": ("सोमवार से शनिवार, {start} से {end} तक। रविवार को बंद है।",
              "Monday se Saturday, {start} se {end} tak. Sunday ko band hai."),
    "parking": ("बेसमेंट में पार्किंग है।", "Basement mein parking hai."),
    "payment": ("आप नकद, कार्ड या UPI से भुगतान कर सकते हैं।", "Cash, card ya UPI se pay kar sakte hain."),
    "hair_price": ("पुरुषों के लिए हेयरकट {men} रुपये और महिलाओं के लिए {women} रुपये है।",
                   "Men ka haircut Rs. {men} aur women ka Rs. {women} hai.",
                   "मेन्स हेयरकट {men} रुपये और विमेन्स हेयरकट {women} रुपये है।"),
    "switch": ("ज़रूर। अब मैं हिंदी में बात करूँगी।", "Bilkul, ab hum Hinglish mein baat karenge.",
               "बिल्कुल, अब हम हिंग्लिश में बात करेंगे।"),
    "hello": ("नमस्ते, मैं एवा हूँ। मैं आपकी कैसे मदद करूँ?", "Hi, main Ava hoon. Kaise help karun?",
              "हाय, मैं एवा हूँ। कैसे हेल्प करूँ?"),
    "service": ("आप कौन सी सेवा चाहते हैं?", "Aapko kaunsi service chahiye?", "आपको कौन सी सर्विस चाहिए?"),
    "day": ("आपको {service} किस दिन करवाना है?", "{service} ke liye kaunsa din theek rahega?",
            "{service} के लिए कौन सा दिन ठीक रहेगा?"),
    "slots": ("{day} को ये समय खाली हैं: {slots}। कौन सा समय ठीक रहेगा?",
              "{day} ko ye slots available hain: {slots}. Kaunsa time theek rahega?",
              "{day} को ये स्लॉट्स अवेलेबल हैं: {slots}. कौन सा टाइम ठीक रहेगा?"),
    "one": ("{day} को {slots} खाली है। इसे चुनने के लिए कहें, वही वाला।",
            "{day} ko {slots} available hai. Select karne ke liye bolo, wahi wala.",
            "{day} को {slots} अवेलेबल है। सेलेक्ट करने के लिए बोलो, वही वाला।"),
    "name": ("{time} खाली है। किस नाम से बुक करूँ?", "{time} available hai. Booking kis naam se karun?",
             "{time} अवेलेबल है। बुकिंग किस नाम से करूँ?"),
    "review": ("{name}, {day} को {time} पर {service}। पक्का करने के लिए कहें, बुकिंग पक्की करो।",
               "{name}, {day} ko {time} par {service}. Book karne ke liye bolo, confirm kar do.",
               "{name}, {day} को {time} पर {service}। बुक करने के लिए बोलो, कन्फर्म कर दो।"),
    "booked": ("{name}, आपका {service} {day} को {time} पर बुक हो गया। बुकिंग नंबर {code}।",
               "{name}, aapka {service} {day} ko {time} par book ho gaya. Booking ID {code}.",
               "{name}, आपका {service} {day} को {time} पर बुक हो गया। बुकिंग आई डी {code}।"),
    "cancel": ("अनुरोध हटा दिया है। किसी बुकिंग में बदलाव नहीं हुआ।",
               "Request clear kar di. Koi booking change nahi hui.",
               "रिक्वेस्ट क्लियर कर दी। कोई बुकिंग चेंज नहीं हुई।"),
    "pause": ("ठीक है, अभी कुछ बुक नहीं हुआ। आगे बढ़ने के लिए लिखें, जारी रखो।",
              "Take your time. Abhi booking nahi hui. Resume type karein.",
              "टेक योर टाइम। अभी बुकिंग नहीं हुई। रिज़्यूम टाइप करें।"),
    "none": ("अभी पक्का करने के लिए कोई बुकिंग नहीं है।", "Abhi koi booking ready nahi hai."),
    "closed": ("रविवार को सैलून बंद है। कोई और दिन बताइए।", "Sunday ko salon band hai. Koi aur din bataiye."),
    "unavailable": ("यह समय खाली नहीं है। दूसरा समय या दिन बताइए।", "Ye slot available nahi hai. Dusra time ya din bataiye."),
    "retry": ("कृपया एक बार में एक ही विकल्प बताइए।", "Please ek baar mein ek option bataiye."),
    "welcome": ("खुशी हुई। और कुछ पूछना है?", "You're welcome! Aur kuch poochna hai?"),
    "unknown": ("मुझे इसकी जानकारी नहीं है। कृपया सैलून से पूछें।", "Mujhe ye nahi pata. Please salon se poochiye."),
    "wedding": ("शादी के लिए आप कौन सी सेवा चाहते हैं?", "Wedding ke liye kaunsi service chahiye?"),
    "budget": ("आप कितना खर्च करना चाहेंगे?", "Aapka budget kitna hai?", "आपका बजट कितना है?"),
    "options": ("ये अलग-अलग विकल्प हैं: {items}। कौन सा पसंद है?",
                "Ye individual options hain: {items}. Kaunsa pasand hai?",
                "ये इंडिविजुअल ऑप्शन्स हैं: {items}। कौन सा पसंद है?"),
    "no_price": ("इस बजट में कोई तय कीमत वाला विकल्प नहीं मिला। दूसरा बजट बताइए।",
                 "Is budget mein fixed price option nahi mila. Dusra budget bataiye."),
}


def render(language, key, draft, **values):
    hi, mixed, *audio = LINES[key]
    fields = dict(name=draft.name, day=draft.day, time=draft.time, slots=", ".join(draft.offered),
                  service=draft.service)
    fields.update(values)
    native = {**fields, "service": SERVICES.get(draft.service, draft.service)}
    if "items" in native:
        native["items"] = values["native_items"]
    speech = (audio[0] if audio and language == "hinglish" else hi).format(**native)
    display = mixed.format(**fields) if language == "hinglish" else hi.format(**native)
    return display, spoken_hi(speech)


def local_fact(lang, text, draft):
    """Translate only known facts. Keep the original answer for unfamiliar business data."""
    keys = {
        "You can park in the basement.": "parking",
        "You can pay by Cash, Card or UPI.": "payment",
        "I don't know that yet. Please ask the salon directly.": "unknown",
    }
    if text in keys:
        return render(lang, keys[text], draft)
    hours = re.fullmatch(r"Timings: (\d+:\d+ [AP]M) to (\d+:\d+ [AP]M), "
                         r"Monday to Saturday\. Closed on Sunday\.", text)
    if hours:
        return render(lang, "hours", draft, start=hours[1], end=hours[2])
    price = re.fullmatch(r"Haircut \(Men/Women\): Rs\. ([\d,]+) / Rs\. ([\d,]+)", text)
    if price:
        return render(lang, "hair_price", draft, men=price[1], women=price[2])
    if text.startswith("I couldn't find a fixed price"):
        return render(lang, "no_price", draft)
    if "You could choose " in text and draft.menu:
        prices = re.findall(r"Rs\. ([\d,]+)", text)
        if len(prices) == len(draft.menu):
            names = {"Beard Trim": "दाढ़ी की ट्रिमिंग", "Haircut (Men)": "पुरुषों का हेयरकट",
                     "Haircut (Women)": "महिलाओं का हेयरकट", "Hair Spa": "हेयर स्पा",
                     "Manicure & Pedicure": "मैनीक्योर और पेडीक्योर"}
            choices = list(zip(draft.menu, prices))
            items = ", ".join(f"{name} Rs. {p}" for name, p in choices)
            native = ", ".join(f"{names.get(name, name)} {p} रुपये" for name, p in choices)
            return render(lang, "options", draft, items=items, native_items=native)
    return None
