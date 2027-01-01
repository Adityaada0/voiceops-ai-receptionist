"""Speech-only formatting. Keep exact times in text replies and calendar records."""
import re
from datetime import date

_SMALL = ("zero one two three four five six seven eight nine ten eleven twelve "
          "thirteen fourteen fifteen sixteen seventeen eighteen nineteen").split()
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_MONTHS = ("January February March April May June July August September October "
           "November December").split()
_ORDINALS = ("first second third fourth fifth sixth seventh eighth ninth tenth "
             "eleventh twelfth thirteenth fourteenth fifteenth sixteenth "
             "seventeenth eighteenth nineteenth twentieth").split()
_DATE = re.compile(r"(?<![\w-])\d{4}-\d{2}-\d{2}(?![\w-])")


def _number(n):
    if n < 20:
        return _SMALL[n]
    tens, units = divmod(n, 10)
    return _TENS[tens] + (" " + _SMALL[units] if units else "")


def _year(year):
    century, rest = divmod(year, 100)
    if not 1000 <= year < 3000:
        return " ".join(_SMALL[int(digit)] for digit in str(year).zfill(4))
    if 2000 <= year < 2010:
        return "two thousand" + (" " + _SMALL[rest] if rest else "")
    if not rest:
        return _number(century) + " hundred"
    return _number(century) + (" oh " if rest < 10 else " ") + _number(rest)


def _say_date(match):
    try:
        value = date.fromisoformat(match[0])
    except ValueError:
        return match[0]
    day = value.day
    if day <= 20:
        ordinal = _ORDINALS[day - 1]
    elif day == 30:
        ordinal = "thirtieth"
    else:
        ordinal = _TENS[day // 10] + "-" + _ORDINALS[day % 10 - 1]
    return f"{_MONTHS[value.month - 1]} {ordinal}, {_year(value.year)}"
_CLOCK = re.compile(
    r"(?<![\w:])(?P<hour>0?[1-9]|1[0-2])(?::(?P<minute>[0-5]\d))?"
    r"\s*(?P<period>[ap])\.?\s*m\b", re.I
)


def _say_time(match):
    words = [_SMALL[int(match["hour"])]]
    minute = int(match["minute"] or 0)
    if minute:
        if minute < 10:
            words.append("oh")
        words.append(_number(minute))
    words.append(match["period"].lower() + ".m")
    return " ".join(words)


def spoken(text):
    text = re.sub(r"Haircut \(Men/Women\): Rs\. ([\d,]+) / Rs\. ([\d,]+)",
                  r"Haircuts cost Rs. \1 for men and Rs. \2 for women", text, flags=re.I)
    text = re.sub(r"(?:Rs\.?\s*|₹)(\d[\d,]*)\s*[-–—]\s*(?:Rs\.?\s*|₹)?(\d[\d,]*)",
                  r"Rs. \1 to Rs. \2", text, flags=re.I)
    text = re.sub(r"\b(men|man)\s*/\s*(women|woman)\b", r"\1 and \2", text, flags=re.I)
    text = re.sub(r"\s*/year\b", " per year", text)
    text = text.replace(" & ", " and ")
    text = re.sub(r"\bRs\.\s*(\d+(?:,\d{3})*)", lambda m: m[1].replace(",", "") + " rupees", text)
    text = _DATE.sub(_say_date, text)
    text = _CLOCK.sub(_say_time, text)
    # No AM/PM in the source means we must not invent a time of day.
    return re.sub(r"(?<![\w:])(0?[1-9]|1[0-2]):00\b(?!:)",
                  lambda m: _SMALL[int(m[1])] + " o'clock", text)
