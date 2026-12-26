"""Optional local intent classification. Never produce free-form answers or actions."""
import atexit
from functools import lru_cache
from importlib.util import find_spec
import logging
import os
import re
from pathlib import Path
from threading import Lock


MODEL = Path(__file__).resolve().parents[1] / "models" / "qwen2.5-0.5b-instruct-q4_k_m.gguf"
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
    model = Llama(model_path=str(MODEL), n_ctx=512, n_batch=256,
                  n_threads=2, n_threads_batch=2, n_gpu_layers=0, verbose=False)
    # Release native resources before Python clears the llama_cpp module.
    atexit.register(model.close)
    return model


def _label(text, prompt):
    if not available() or not text.strip() or len(text) > 180:
        return None
    question = " ".join(text.split()).replace("<|", "").replace("|>", "")
    try:
        with _lock:
            result = _load().create_completion(
                prompt=prompt + question + _END, temperature=0, max_tokens=5,
                stop=["<|im_end|>", "\n"],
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


def scheduling(text):
    possible = {label for label, cue in _CUES.items()
                if re.search(r"\b(?:" + cue + r")\b", text, re.I)}
    if not possible:
        return None
    label = _label(text, _BOOKING)
    if label in possible:
        return label
    return None
