"""Optional local intent classification. Never produce free-form answers or actions."""
import atexit
from functools import lru_cache
from importlib.util import find_spec
import logging
import os
import re
from pathlib import Path
from threading import Lock


SMALL_MODEL = Path(__file__).resolve().parents[1] / "models" / "qwen2.5-0.5b-instruct-q4_k_m.gguf"
LARGE_MODEL = SMALL_MODEL.with_name("qwen2.5-1.5b-instruct-q4_k_m.gguf")
MODEL = LARGE_MODEL if LARGE_MODEL.is_file() else SMALL_MODEL
_lock = Lock()
_BOOKING = """<|im_start|>system
Classify a salon customer's scheduling request in English or Hinglish. Return one label only.
When can you squeeze me in? => soonest
jo sabse pehle mil jaye => soonest
I can come whenever you have space => soonest
Before lunch please => morning
I need to be done by noon => morning
After lunch works better => afternoon
lunch ke baad => afternoon
I get off work late => evening
office ke baad aana hai => evening
Can we push it back a bit? => later
That is too early => later
thoda late milega => later
Can you move it up? => earlier
That is too late => earlier
thoda pehle ho sakta hai => earlier
What were those times again? => repeat
dobara batao => repeat
Do you take cards? => other
Yes please => other
Tell me a joke => other
<|im_end|>
<|im_start|>user
"""
_PROMPT = """<|im_start|>system
You categorize salon customer messages. Output only a single topic name. Use the following examples:
Are you still working this evening? => hours
How do I find the salon? => location
Do you accept cash? => payment
Is there space for my vehicle? => parking
Can your stylist visit my house? => home
Any special deals? => discounts
Do I need to reserve in advance? => walkins
I want a trim for my hair => haircut
I want to colour my hair => dye
My beard needs shaping => beard
I need a skin care service => facial
Can I bring my friends? => group
Tell me the news => other
Hello there => other
<|im_end|>
<|im_start|>user
"""
_TOPICS = {
    "hours": "hours", "location": "address", "payment": "payment",
    "parking": "parking", "home": "home service", "discounts": "first visit",
    "walkins": "walk-ins", "haircut": "haircut", "hair trim": "haircut",
    "dye": "hair color", "beard": "beard trim", "beard tidying": "beard trim",
    "facial": "facial", "skin care service": "facial", "group": "group bookings",
}
_END = """<|im_end|>
<|im_start|>assistant
"""


def available():
    return (os.getenv("VOICEOPS_LLM", "on").lower() != "off"
            and MODEL.is_file() and find_spec("llama_cpp") is not None)


@lru_cache(maxsize=1)
def _load():
    from llama_cpp import Llama
    model = Llama(model_path=str(MODEL), n_ctx=1024, n_batch=256,
                  n_threads=2, n_threads_batch=2, n_gpu_layers=0, verbose=False)
    # Release native resources before Python clears the llama_cpp module.
    atexit.register(model.close)
    return model


def _label(text, prompt, allowed=None):
    if not available() or not text.strip() or len(text) > 180:
        return None
    question = " ".join(text.split()).replace("<|", "").replace("|>", "")
    try:
        options = {}
        if allowed:
            from llama_cpp import LlamaGrammar
            # Only internal labels are interpolated, never customer text.
            choices = " | ".join(f'"{item}"' for item in sorted(allowed | {"other"}))
            options["grammar"] = LlamaGrammar.from_string("root ::= " + choices, verbose=False)
        with _lock:
            result = _load().create_completion(
                prompt=prompt + question + _END, temperature=0, max_tokens=5,
                stop=["<|im_end|>", "\n"], **options,
            )
        label = result["choices"][0]["text"].strip()
        return label.lower().rstrip(".")
    except Exception:
        logging.warning("Local intent model unavailable. Continuing with salon rules.")
        return None


def classify(text):
    return _TOPICS.get(_label(text, _PROMPT))


# Even a valid model label needs supporting language from this turn.
_CUES = {
    "soonest": r"soon|quickly|soonish|fit me in|squeeze|whenever|free|khaali|khali|jaldi|available",
    "morning": r"before lunch|lunch se pehle|breakfast|noon|early|before work|before office",
    "afternoon": r"lunch|noon|midday",
    "evening": r"work|office|dinner|school|night|sunset",
    "earlier": r"earlier|too late|bahut late|der|pehle|move it up|sooner|bring it forward",
    "later": r"later|too early|thoda late|thodi der baad|push|back|delay",
    "repeat": r"again|repeat|remind|options|dobara|phir|missed|catch|once more",
}


_FOLLOWUP = """<|im_start|>system
Interpret a salon customer's follow-up in English or Hinglish.
Return only the best matching label, or other if unsure.
I need to ask my spouse => pause
Give me time to decide => pause
What forms of money do you accept => payment
Is there room for my scooter => parking
How can I reach the shop => address
Can you travel to my apartment => home
I need more time to get there => later
Could we bring this forward => earlier
Please remind me of my choices => repeat
Can you reserve it => other
"""
_FOLLOWUP_CUES = {
    "pause": r"decide|think|unsure|ask|run (?:it|this) by|double check|pooch|soch",
    "payment": r"settle|bill|money|wallet|debit|credit",
    "parking": r"vehicle|bike|car|scooter|motorcycle|gaadi",
    "address": r"directions?|reach|located|landmark|metro|find (?:you|the salon)",
    "home": r"apartment|house|doorstep|travel to|home visit",
}


def scheduling(text, *, selected=False, active=False):
    """Interpret one turn. Only expose the booking stage, never stored personal data."""
    possible = {label for label, cue in _CUES.items()
                if re.search(r"\b(?:" + cue + r")\b", text, re.I)}
    if active:
        extra = {label for label, cue in _FOLLOWUP_CUES.items()
                 if re.search(r"\b(?:" + cue + r")\b", text, re.I)}
        if selected and re.search(r"\b(?:more|extra) time to (?:get|reach|arrive|travel)\b", text):
            extra.add("later")
        if extra:
            stage = "time selected" if selected else "looking for a time"
            choices = ", ".join(sorted(extra))
            prompt = (_FOLLOWUP + f"Current stage: {stage}. Choose from {choices}, other.\n"
                      "<|im_end|>\n<|im_start|>user\n")
            label = _label(text, prompt, extra)
            if label in extra:
                return label
            # A failed interpretation must never leave a disputed slot confirmable.
            if "pause" in extra:
                return "pause"
            if "later" in extra:
                return "clarify"
            return None
    if not possible:
        return None
    stage = "time selected" if selected else "looking for a time"
    label = _label(text, _BOOKING + f"Booking context: {stage}.\n", possible)
    if label in possible:
        return label
    return None
