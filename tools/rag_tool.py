"""Answer questions from the salon Markdown file, with optional cloud-assisted retrieval."""
import os
import re

KNOWLEDGE_BASE_PATH = os.path.join(os.path.dirname(__file__), "..", "knowledge_base", "business_faq.md")

# Load KB
def load_kb():
    if os.path.exists(KNOWLEDGE_BASE_PATH):
        with open(KNOWLEDGE_BASE_PATH, "r", encoding="utf-8") as f:
            return f.read()
    return ""

KB_TEXT = load_kb()
# Split into meaningful chunks (each section/paragraph)
KB_CHUNKS = [c.strip() for c in KB_TEXT.split("\n") if len(c.strip()) > 15]
# Also add combined sections for better matching
KB_CHUNKS += [KB_TEXT[i:i+400] for i in range(0, len(KB_TEXT), 400) if len(KB_TEXT[i:i+400]) > 50]

# Try to use embeddings if OPENAI_API_KEY exists, else fallback to keyword search
USE_EMBEDDINGS = False
collection = None

try:
    if os.getenv("VOICEOPS_MODE", "local").strip().lower() == "auto" and os.getenv("OPENAI_API_KEY") and os.getenv("OPENAI_API_KEY") != "sk-your-key-here":
        import chromadb
        client = chromadb.Client()
        collection = client.get_or_create_collection("glow_salon_kb")
        # Add chunks if empty
        if collection.count() == 0:
            collection.add(
                documents=KB_CHUNKS,
                ids=[f"chunk_{i}" for i in range(len(KB_CHUNKS))]
            )
        USE_EMBEDDINGS = True
        print(f"[RAG] Chroma initialized with {len(KB_CHUNKS)} chunks")
except Exception as e:
    print(f"[RAG] Chroma fallback to keyword search: {e}")
    USE_EMBEDDINGS = False

def answer_faq(question: str):
    """
    Answer FAQ via RAG. Uses vector search if available, else keyword search.
    """

    
    if USE_EMBEDDINGS and collection and os.getenv("VOICEOPS_MODE", "local").strip().lower() == "auto":
        try:
            results = collection.query(query_texts=[question], n_results=2)
            docs = results['documents'][0] if results['documents'] else []
            context = "\n".join(docs)
            # If OpenAI available, synthesize answer, else return raw context
            if os.getenv("VOICEOPS_MODE", "local").strip().lower() == "auto" and os.getenv("OPENAI_API_KEY") and os.getenv("OPENAI_API_KEY") != "sk-your-key-here":
                from openai import OpenAI
                client = OpenAI()
                resp = client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {"role": "system", "content": f"Answer briefly using this context: {context}"},
                        {"role": "user", "content": question}
                    ],
                    max_tokens=100
                )
                answer = resp.choices[0].message.content
                return {"answer": answer, "source": "vector_rag", "context": context}
            else:
                return {"answer": context[:300], "source": "vector_raw", "context": context}
        except Exception as e:
            print(f"[RAG] vector error, fallback: {e}")

    return local_answer(question)


def local_answer(question):
    """Resolve aliases to lines from the same editable knowledge base."""
    aliases = {
        "timings": ("hours", "open", "close", "timing", "sunday"),
        "address": ("where", "location", "located", "address"),
        "cancellation": ("cancel", "cancellation"),
        "payment": ("pay", "cash", "upi", "card"),
        "first visit": ("offer", "discount"),
    }
    words = set(re.findall(r"[a-z]+", question.lower()))
    if "colour" in words:
        words.add("color")
    if "walk-ins" in question.lower() or "walk-in" in question.lower():
        words.add("walk-ins")
    lines = KB_TEXT.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("Q:") and i+1 < len(lines):
            keywords = set(re.findall(r"[a-z]+", line.lower())) - set(
                "q do you have how to take does a for".split())
            if keywords and keywords <= words:
                return answer(lines[i+1].removeprefix("A: "))
    for line in lines:
        if not line.startswith("- "):
            continue
        label = line[2:].split(":")[0].split("(")[0].strip().lower()
        if words.intersection(aliases.get(label, ())) or words.intersection(
                set(label.split()) - {"hair", "at", "available", "but", "preferred", "&"}):
            return answer(line[2:])
    if words.intersection({"price", "prices", "cost", "services", "menu"}):
        prices = KB_TEXT.partition("## Services & Prices")[2].partition("##")[0]
        if prices.strip():
            return answer(". ".join(row.removeprefix("- ") for row in prices.strip().splitlines()))
    return {"answer": "I don't know that yet. Please ask the salon directly.",
            "context": "", "source": "fallback"}


def answer(text):
    return {"answer": text, "context": text, "source": "local_faq"}
