"""Optional local intent classification. Never produce free-form answers or actions."""
import atexit
from functools import lru_cache
from importlib.util import find_spec
import logging
import os
from pathlib import Path
from threading import Lock


MODEL = Path(__file__).resolve().parents[1] / "models" / "qwen2.5-0.5b-instruct-q4_k_m.gguf"
_lock = Lock()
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


def classify(text):
    if not available() or not text.strip() or len(text) > 180:
        return None
    question = " ".join(text.split()).replace("<|", "").replace("|>", "")
    try:
        with _lock:
            result = _load().create_completion(
                prompt=_PROMPT + question + _END, temperature=0, max_tokens=5,
                stop=["<|im_end|>", "\n"],
            )
        label = result["choices"][0]["text"].strip()
        return _TOPICS.get(label.lower().rstrip("."))
    except Exception:
        logging.warning("Local intent model unavailable. Continuing with salon rules.")
        return None
