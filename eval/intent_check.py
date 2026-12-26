"""Manual CPU check for the optional GGUF. Run with python -m eval.intent_check."""
from statistics import median
import sys
from time import perf_counter

from tools.understanding import available
from tools.rag_tool import keyword_answer, local_answer


CASES = [
    ("How late can I come in?", "hours"),
    ("When do you shut for the night?", "hours"),
    ("How can I get to your shop?", "address"),
    ("Do I need to bring money or can I tap my debit card?", "payment"),
    ("Can I leave my car somewhere nearby?", "parking"),
    ("Could you come to my apartment?", "home service"),
    ("Is there a deal for new customers?", "first visit"),
    ("Can I just show up without reserving?", "walk-ins"),
    ("I need my hair trimmed", "haircut"),
    ("Can you dye my hair?", "hair color"),
    ("I want my beard tidied up", "beard trim"),
    ("Do you do skin treatments?", "facial"),
    ("Can six of us come together?", "group bookings"),
    ("Who won the cricket match?", None),
    ("What is the weather today?", None),
    ("Thanks very much", None),
]


NEW_CASES = [
    ("At what time do you finish work?", "hours"),
    ("Where is the entrance to the salon?", "address"),
    ("Will you accept a debit card?", "payment"),
    ("Is there room for my bike?", "parking"),
    ("Would a stylist travel to my flat?", "home service"),
    ("Any discounts for newcomers?", "first visit"),
    ("Is it okay to drop by unannounced?", "walk-ins"),
    ("I'd like to shorten my hair a little", "haircut"),
    ("Do you do hair colouring?", "hair color"),
    ("Can I get my beard shaped?", "beard trim"),
    ("I need skin care", "facial"),
    ("May I bring three friends with me?", "group bookings"),
    ("What is the capital of France?", None),
    ("Can you order me a pizza?", None),
    ("Do you sell laptops?", None),
    ("Tell me a joke", None),
]


def main():
    if not available():
        raise SystemExit("Install the optional model before this check.")
    times = []
    hits = baseline = 0
    cases = NEW_CASES if "--new" in sys.argv else CASES
    for question, expected in cases:
        start = perf_counter()
        answer = local_answer(question)
        actual = answer["context"]
        target = keyword_answer(expected)["context"] if expected else ""
        baseline += keyword_answer(question)["context"] == target
        times.append(perf_counter() - start)
        hits += actual == target
        print(f"{times[-1]:.2f}s expected {expected} got {actual[:16]} via {answer['source']}: {question}", flush=True)
    print(f"Keywords {baseline}/{len(cases)}, combined {hits}/{len(cases)} correct. Warm median {median(times[1:]):.2f}s")


if __name__ == "__main__":
    main()
