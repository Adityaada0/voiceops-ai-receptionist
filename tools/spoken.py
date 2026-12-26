"""Speech-only formatting. Keep exact times in text replies and calendar records."""
import re

_SMALL = ("zero one two three four five six seven eight nine ten eleven twelve "
          "thirteen fourteen fifteen sixteen seventeen eighteen nineteen").split()
_TENS = ["", "", "twenty", "thirty", "forty", "fifty"]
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
        if minute < 20:
            words.append(_SMALL[minute])
        else:
            words.append(_TENS[minute // 10])
            if minute % 10:
                words.append(_SMALL[minute % 10])
    words.append(match["period"].lower() + ".m")
    return " ".join(words)


def spoken(text):
    text = _CLOCK.sub(_say_time, text)
    # No AM/PM in the source means we must not invent a time of day.
    return re.sub(r"(?<![\w:])(0?[1-9]|1[0-2]):00\b(?!:)",
                  lambda m: _SMALL[int(m[1])] + " o'clock", text)
