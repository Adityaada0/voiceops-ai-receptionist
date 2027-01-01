"""Answer menu questions from the current price list without changing a booking."""
import re

from tools import rag_tool


def catalog():
    section = rag_tool.KB_TEXT.partition("## Services & Prices")[2].partition("##")[0]
    for label, price in re.findall(r"^- ([^:\n]+): (.+)$", section, re.M):
        name = label.partition(" (")[0]
        amounts = re.findall(r"Rs\.\s*([\d,]+)", price)
        values = [v.replace(",", "") for v in amounts]
        text = f"{label} costs {price}."
        if len(amounts) == 2:
            low, high = amounts
            if " - " in price:
                text = f"{name} prices range from Rs. {low} to Rs. {high}."
            elif "(Men/Women)" in label and "/" in price:
                text = f"{name} prices are Rs. {low} for men and Rs. {high} for women."
        elif len(amounts) == 1 and price.endswith(" onwards"):
            text = f"{name} starts at Rs. {amounts[0]}."
        elif price.endswith(" combo"):
            text = f"The {name} combo costs Rs. {amounts[0]}." if amounts else text
        yield name.lower(), values, text


def explain(msg, previous, service):
    rows = list(catalog())
    if not rows:
        return None
    if re.search(r"\b(?:book|schedule|cancel|confirm|budget|under|cheaper|pay|payment|upi|card|parking|membership|discount)\b", msg):
        return None
    if (re.search(r"\bservices?\b", msg) and
            re.search(r"\b(?:provide|offer|available|list|kind|kinda|types?|which|what)\b", msg)
            and not re.search(r"\b(?:home|discount|bridal|hair|facial)\b", msg)
            or re.fullmatch(r"(?:your )?(?:services|menu|price list|prices)(?: please)?", msg)
            or re.fullmatch(r"what (?:all )?do (?:you|u) (?:offer|provide)", msg)):
        return "menu", "Here's our menu. " + " ".join(row[2] for row in rows) + " Which service interests you?"
    amounts = set(re.findall(r"\b\d{3,5}\b", re.sub(r"(?<=\d),(?=\d)", "", msg)))
    named = [row for row in rows if re.search(r"\b" + re.escape(row[0]) + r"s?\b", msg)]
    matches = [row for row in rows if amounts and amounts.issubset(row[1])]
    clarify = re.search(r"\b(?:what (?:are|r) (?:you|u) (?:saying|talking about)|what do (?:you|u) mean|"
                        r"explain|clarify|confused|asked about|which one|range|separate prices|didn't understand)\b", msg)
    price = re.search(r"\b(?:price[s]?|costs?|how much|rates?|charges?|rs|rupees)\b", msg)
    if not (price or len(amounts) >= 2 or (clarify and (previous or named))):
        return None
    if len(named) == 1:
        row = named[0]
    elif not named and len(matches) == 1 and (previous or len(amounts) >= 2):
        row = matches[0]
    elif not named and (clarify or price):
        row = next((r for r in rows if r[0] == (previous or service)), None)
        if not row:
            if previous == "menu":
                return previous, "Which service or price would you like me to explain?"
            return None
    else:
        return None
    name, values, text = row
    if clarify or len(amounts) >= 2:
        if "prices range from" in text:
            if previous == name and clarify and not amounts:
                text = (f"Sorry, let me explain. Rs. {values[0]} is the lowest listed price "
                        f"for a {name} and Rs. {values[1]} is the highest. "
                        "You pay one price for the option you choose.")
            else:
                text = (f"It's a range. A {name} costs Rs. {values[0]} to Rs. {values[1]}, "
                        "depending on the option you choose. You pay one price.")
        elif len(values) == 2 and "for men" in text:
            text = "Those are two separate prices. " + text
    return name, text
