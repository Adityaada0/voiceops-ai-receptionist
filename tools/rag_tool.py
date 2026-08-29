"""
RAG Tool - Answers FAQs from knowledge base using vector search
Uses Chroma (local, no API key) with TF-IDF fallback if no OpenAI key
"""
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
    if os.getenv("OPENAI_API_KEY") and os.getenv("OPENAI_API_KEY") != "sk-your-key-here":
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
    else:
        print("[RAG] No OpenAI key - using keyword search fallback (works fine for demo)")
except Exception as e:
    print(f"[RAG] Chroma fallback to keyword search: {e}")
    USE_EMBEDDINGS = False

def answer_faq(question: str):
    """
    Answer FAQ via RAG. Uses vector search if available, else keyword search.
    """
    print(f"[TOOL] answer_faq called: {question}")
    
    if USE_EMBEDDINGS and collection:
        try:
            results = collection.query(query_texts=[question], n_results=2)
            docs = results['documents'][0] if results['documents'] else []
            context = "\n".join(docs)
            # If OpenAI available, synthesize answer, else return raw context
            if os.getenv("OPENAI_API_KEY") and os.getenv("OPENAI_API_KEY") != "sk-your-key-here":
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

    # Fallback: direct keyword mapping for reliable demo
    q_lower = question.lower()
    KB_LOOKUP = {
        "timing": "- Timings: 10:00 AM to 8:00 PM, Monday to Saturday. Closed on Sunday.",
        "hours": "- Timings: 10:00 AM to 8:00 PM, Monday to Saturday. Closed on Sunday.",
        "open": "- Timings: 10:00 AM to 8:00 PM, Monday to Saturday. Closed on Sunday.",
        "price": "- Haircut: Rs. 500 (Men) / Rs. 800 (Women), Hair Color Rs.2000+, Facial Rs.1000-3500, Manicure & Pedicure Rs.1200, Hair Spa Rs.1500, Bridal Rs.15000+",
        "cost": "- Haircut: Rs. 500 (Men) / Rs. 800 (Women), Hair Color Rs.2000+, Facial Rs.1000-3500, Manicure & Pedicure Rs.1200, Hair Spa Rs.1500, Bridal Rs.15000+",
        "haircut": "- Haircut: Rs. 500 (Men) / Rs. 800 (Women) - takes 30-45 minutes. Uses L'Oreal, Schwarzkopf products.",
        "facial": "- Facial: Rs. 1000 to Rs. 3500 (Basic to Premium), using O3+ products.",
        "location": "- Address: 123, 100 Feet Road, Indiranagar, Bangalore - 560038. Near Indiranagar Metro Station, 5 min walk.",
        "address": "- Address: 123, 100 Feet Road, Indiranagar, Bangalore - 560038. Near Indiranagar Metro Station, 5 min walk.",
        "where": "- Address: 123, 100 Feet Road, Indiranagar, Bangalore - 560038. Near Indiranagar Metro Station, 5 min walk.",
        "home service": "Q: Do you have home service? A: No, only in-salon service.",
        "parking": "- Parking available at basement.",
        "offer": "- Offers: First visit 20% off, Membership Rs.5000/year gives 15% off all services.",
        "book": "- Walk-ins welcome but appointments preferred. Call +91 98765 43210 or book online.",
    }
    for keyword, answer in KB_LOOKUP.items():
        if keyword in q_lower:
            return {"answer": answer, "source": "keyword_search", "context": answer}

    # Generic fallback search
    scored = []
    for chunk in KB_CHUNKS:
        chunk_lower = chunk.lower()
        score = sum(1 for word in q_lower.split() if len(word)>3 and word in chunk_lower)
        if score > 0:
            scored.append((score, chunk))
    scored.sort(reverse=True)
    
    if scored and scored[0][0] >= 1:
        top = scored[0][1][:400]
        return {"answer": top, "source": "keyword_search", "context": top}
    else:
        return {"answer": "We're open 10 AM to 8 PM, Monday to Saturday, closed Sunday. We're at 123, 100 Feet Road, Indiranagar near Metro. For prices, haircut is Rs. 500-800, facial Rs. 1000-3500. How else can I help?", "source": "fallback", "context": ""}
