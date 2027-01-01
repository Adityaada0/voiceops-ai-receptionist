"""Read-only service advice. Model output is never parsed as a customer turn."""
import json
import logging
import re
from itertools import product

from tools import rag_tool, understanding
from tools.calendar_tool import SCHEDULE, service_key


# The model composes a short question. Each part is safe in every combination
# in its group. Amounts, menu facts, and booking decisions stay out of generation.
_PARTS = {
    "occasion": (
        ("What", "Which"),
        (" service", " treatment"),
        (" would you like", " are you considering", " did you have in mind"),
        (" for the wedding?", " for the big day?"),
    ),
    "budget": (
        ("What", "Roughly what"),
        (" budget", " price limit"),
        (" works for you", " would you be comfortable with", " did you have in mind"),
        ("?",),
    ),
    "options": (
        ("Would you like", "Do you want"),
        (" to check times", " to see openings"),
        (" for any of these?", " for one of these services?"),
    ),
    "single": (
        ("Would you like", "Do you want"),
        (" to check times", " to see openings"),
        (" for this service?", " for that?"),
    ),
}


def question(kind, message):
    parts = _PARTS[kind]
    fallback = "".join(group[0] for group in parts)
    if not understanding.available():
        return fallback
    try:
        from llama_cpp import LlamaGrammar
        rules = ["(" + " | ".join(map(json.dumps, group)) + ")" for group in parts]
        grammar = LlamaGrammar.from_string("root ::= " + " ".join(rules), verbose=False)
        context = " ".join(message.split())[:120].replace("<|", "").replace("|>", "")
        prompt = ("<|im_start|>system\nYou are Ava, a warm salon receptionist. Ask one short "
                  f"English follow-up about {kind}. No preamble.<|im_end|>\n<|im_start|>user\n"
                  + context + understanding._END)
        with understanding._lock:
            result = understanding._load().create_completion(
                prompt=prompt, grammar=grammar, temperature=0.45, max_tokens=22,
                stop=["<|im_end|>", "\n"])
        text = result["choices"][0]["text"].strip()
        if any(text == "".join(row) for row in product(*parts)):
            return text
    except Exception:
        logging.warning("Local wording unavailable. Using the standard question.")
    return fallback


_WEDDING = re.compile(r"\b(wedding|getting married|shaadi|shadi)\b")
_OWN = re.compile(r"\b(my (?:own )?wedding|i(?:'m| am) getting married|"
                  r"we(?:'re| are) getting married|meri shaadi|meri shadi)\b")
_BUDGET = re.compile(r"\b(budget|affordable|cheaper|inexpensive|spend|sasta|sasti)\b"
                     r"|\b(?:under|up to|at most|less than) (?:rs\.? ?|₹)?\d{2,}")
_MONEY = re.compile(r"(?<![\w.,:\-])(?:rs\.?\s*|₹\s*)?(\d{1,2},\d{3}|\d{2,5})(?![\w.,:\-])")


def menu_options(limit, services=None):
    """Only quote single fixed prices and explicitly named, fixed-price variants."""
    section = rag_tool.KB_TEXT.partition("## Services & Prices")[2].partition("##")[0]
    rows = []
    for line in section.splitlines():
        if not line.startswith("- ") or ":" not in line:
            continue
        label, _, prices = line[2:].partition(":")
        variants = re.fullmatch(r"(.+?) \(([^()]+/[^()]+)\)", label)
        names = ([f"{variants[1]} ({v.strip()})" for v in variants[2].split("/")]
                 if variants else [label])
        values = prices.split("/")
        if len(names) != len(values):
            continue
        for name, value in zip(names, values):
            fixed = re.fullmatch(r"Rs\.\s*(\d+|\d{1,3},\d{3})(?: combo)?", value.strip())
            key = service_key(name.partition(" (")[0])
            if services is not None and key not in services:
                continue
            if key in SCHEDULE and fixed and (price := int(fixed[1].replace(",", ""))) <= limit:
                rows.append((price, name))
    return sorted(rows)[:3]


_HAIR = re.compile(r"\b(?:frizz\w*|fuzzy hair|fussy hair|dry hair|rough hair|unmanageable hair|dandru[f]+|scalp|flakes|flaky)\b")
_HYGIENE = re.compile(r"\b(?:hyg(?:ien|in|en|ein)\w*|clean(?:ed|ing|liness)?|saniti[sz]\w*|disinfect\w*|sterili[sz]\w*|saaf|safai)\b")
_CONDITION = re.compile(r"\b(?:only if|provided|unless|as long as|before (?:i |we )?book\w*|"
                        r"make sure|must|guarantee|on condition|need (?:you |them )?to|won't book|don't book)\b")
_METHOD = re.compile(r"(?:(?:ok(?:ay)?|yes|sure)[, ]+)?(?:(?:i'll |i will |i can )?pay )?"
                     r"(?:(?:by|with|using) )?(?:my )?(?:credit |debit )?(card|cash|upi)(?: please)?")
_NEXT = re.compile(r"(?:ok(?:ay)?[, ]+)?(?:so|now what|what next|what now|then|and|so what|what should i do)")


def follow_up(msg, draft):
    """Keep a customer's conditions separate from service and payment choices."""
    hygiene = _HYGIENE.search(msg)
    if draft.hygiene_required and re.fullmatch(
            r"(?:drop (?:the |my )?(?:hygiene )?(?:condition|request)|book without that condition|"
            r"(?:the )?salon confirmed (?:it|the cleaning|the hygiene policy))", msg):
        draft.hygiene_required = draft.hygiene_question = draft.pending = False
        return "We can continue. Nothing has been booked. Which service and day would you like?"

    if hygiene and not draft.hygiene_required:
        draft.hygiene_question = True
    if draft.hygiene_question and (_CONDITION.search(msg) or
            re.search(r"\b(?:agree|promise|my request|pay extra|assure)\b", msg)):
        draft.hygiene_required = True
    if draft.hygiene_required:
        draft.pending = False
    if draft.hygiene_question and (_NEXT.fullmatch(msg) or msg in ("yes", "yes please", "sure") or
            re.search(r"\b(?:contact|call them|number|how do i check)\b", msg)):
        phone = re.search(r"^- Phone: (.+)$", rag_tool.KB_TEXT, re.M)
        contact = f"Call the salon at {phone[1]}" if phone else "Contact the salon"
        return (f'{contact} and ask, “Do you clean the chair and tools between clients?” '
                + ('If they confirm, tell me “the salon confirmed it” to continue.' if draft.hygiene_required else ''))
    if hygiene:
        if draft.hygiene_required:
            return ("I'll hold off on booking. Only the salon can confirm its cleaning routine. "
                    "I can't arrange an extra fee." if "extra" in msg else
                    "I'll hold off on booking until you've checked the cleaning routine with the salon.")
        return ("I don't have the salon's cleaning policy. Before you book, I'd ask how they "
                "clean the chair, combs and scissors between clients.")

    method = _METHOD.fullmatch(msg)
    if method:
        choice = method[1]
        payment = rag_tool.keyword_answer("payment")["context"]
        if not re.search(rf"\b{choice}\b", payment, re.I):
            return payment or "Please check that payment method with the salon."
        repeated = draft.payment_choice == choice
        draft.payment_choice = choice
        if draft.hygiene_required:
            if repeated:
                return "Got it. Would you like the salon's number to check the cleaning routine?"
            return f"{choice.upper() if choice == 'upi' else choice.title()} is accepted. I'll wait for you to check on cleaning before we book."
        return f"{choice.upper() if choice == 'upi' else choice.title()} is accepted. No payment has been taken."

    if draft.hygiene_required:
        if re.search(r"\b(?:pay extra|agree|request|promise|guarantee|pay more)\b", msg):
            return ("I can't agree to that on the salon's behalf, even for an extra fee. "
                    "Would you like the salon's number to check directly?")
        if re.search(r"\b(?:price|cost|prices|services|hours|parking|address|payment|cards)\b", msg):
            info = rag_tool.keyword_answer(msg)
            if info["context"]:
                return info["answer"] + " I'm still holding off on booking."
        return ("I haven't booked anything. Please check the cleaning routine with the salon first. "
                'You can say “the salon confirmed it” or “cancel”.')

    if _HAIR.search(msg):
        draft.hair_advice = True
        draft.scalp_concern = bool(re.search(r"\b(?:dandru[f]+|scalp|flakes|flaky)\b", msg))
        draft.menu = []
        draft.pending = False
        if not _BUDGET.search(msg):
            spa = next((cost for cost, name in menu_options(100000, {"spa"}) if name == "Hair Spa"), None)
            option = (f"If you mean frizzy hair, I'd ask the stylist about the hair spa (Rs. {spa:,}). "
                      if spa and re.search(r"frizz|fussy|fuzzy|dry hair|rough hair|unmanageable", msg) else "")
            if draft.scalp_concern:
                return option + "I don't see a dandruff treatment on the menu. What's your budget?"
            return option + "What budget would you like to stay within?"
    return None


def choose_service(text, draft):
    """Resolve a menu choice only against the last prices the caller saw."""
    match = re.fullmatch(r"(?:the )?(first|second|third|last|that one)(?: one| wala)?(?: please)?", text)
    if not match or not draft.menu or draft.offered:
        return None
    index = {"first": 0, "second": 1, "third": 2, "last": -1, "that one": 0}[match[1]]
    if index >= len(draft.menu) or (match[1] == "that one" and len(draft.menu) != 1):
        return ""
    key = service_key(draft.menu[index].partition(" (")[0])
    return key if key in SCHEDULE else ""


def suggest(text, draft):
    """Return a read-only reply or defer to the regular booking and FAQ routes."""
    wedding = bool(_WEDDING.search(text))
    budget = bool(_BUDGET.search(text))
    amount_reply = (draft.asking_budget or draft.menu or draft.hair_advice) and (
        text[:1].isdigit() or _MONEY.search(text)
    ) and not re.search(r"\b\d{4}-\d{2}-\d{2}\b", text)
    if not (wedding or budget or amount_reply):
        return None
    if wedding:
        draft.wedding = True
    # Changing requirements invalidates the old selection, never the caller's name.
    draft.pending = False
    draft.time = ""
    draft.offered = []
    draft.menu = []
    draft.nearest = False
    draft.window = None
    draft.period = ""
    greeting = "Congratulations! " if _OWN.search(text) else ""
    if wedding and not (budget or amount_reply):
        return greeting + question("occasion", text)
    draft.asking_budget = True
    amounts = _MONEY.findall(text)
    if not amounts and not re.search(r"\d", text):
        lead = "For the wedding, let's keep it simple. " if draft.wedding else "Of course. "
        return greeting + lead + question("budget", text)
    if len(amounts) != 1 or re.search(r"\d", _MONEY.sub("", text)):
        return "What's the most you'd like to spend in rupees? Please give one amount."
    limit = int(amounts[0].replace(",", ""))
    if re.search(r"\b(under|less than)\b", text):
        limit -= 1
    options = menu_options(limit, {"haircut", "spa"} if draft.hair_advice else None)
    if draft.hair_advice:
        draft.menu = [name for _, name in options]
        draft.asking_budget = not options
        if not options:
            return "I don't see a haircut or hair spa within that budget. Would you like to change the limit?"
        listing = " or ".join(f"{name} for Rs. {price:,}" for price, name in options)
        cuts_only = all(name.startswith("Haircut (") for _, name in options)
        if cuts_only:
            listing = "Haircuts are " + " and ".join(
                f"Rs. {price:,} for {name.split('(')[1].rstrip(')').lower()}" for price, name in options)
        if cuts_only and draft.scalp_concern:
            return (f"{listing}. That's just for the cut. I don't see a dandruff treatment "
                    "within your budget. Would you like to check haircut times?")
        return f"{listing}. Would you like to check times?"
    if not options:
        return "I couldn't find a fixed price in that budget. Would you like to try another amount?"
    draft.asking_budget = False
    draft.menu = [name for price, name in options]
    items = [f"{name} for Rs. {price:,}" for price, name in options]
    listing = items[0] if len(items) == 1 else ", ".join(items[:-1]) + " or " + items[-1]
    kind = "single" if len(items) == 1 else "options"
    return greeting + "You could choose " + listing + ". " + question(kind, text)
