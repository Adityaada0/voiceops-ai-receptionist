"""
Agentic Brain - ReAct style agent with tool calling
Priority: Groq (FREE, fast) -> OpenAI -> Mock (fallback, always works)
"""
import os
import json
import re
from dotenv import load_dotenv

load_dotenv()

from tools.calendar_tool import check_availability, book_appointment
from tools.rag_tool import answer_faq
from tools.crm_tool import log_lead, handoff_to_human

SYSTEM_PROMPT = open(os.path.join(os.path.dirname(__file__), "prompts", "system_prompt.md"), "r", encoding="utf-8").read()

# Tool definitions for OpenAI function calling
TOOLS = [
    {"type": "function","function": {"name": "check_availability","description": "Check available time slots for a date and service","parameters": {"type": "object","properties": {"date": {"type": "string","description": "Date YYYY-MM-DD"},"service": {"type": "string","description": "Service like haircut, facial"}},"required": ["date"]}}},
    {"type": "function","function": {"name": "book_appointment","description": "Book appointment after checking availability","parameters": {"type": "object","properties": {"name": {"type": "string"},"date": {"type": "string"},"time": {"type": "string"},"service": {"type": "string"},"phone": {"type": "string"}},"required": ["name","date","time","service"]}}},
    {"type": "function","function": {"name": "answer_faq","description": "Answer FAQs about timings, prices, location, services","parameters": {"type": "object","properties": {"question": {"type": "string"}},"required": ["question"]}}},
    {"type": "function","function": {"name": "log_lead","description": "Log caller info to CRM","parameters": {"type": "object","properties": {"name": {"type": "string"},"phone": {"type": "string"},"inquiry": {"type": "string"}},"required": ["inquiry"]}}},
    {"type": "function","function": {"name": "handoff_to_human","description": "Transfer to human when cannot help","parameters": {"type": "object","properties": {"reason": {"type": "string"}},"required": ["reason"]}}}
]

TOOL_MAP = {"check_availability": check_availability,"book_appointment": book_appointment,"answer_faq": answer_faq,"log_lead": log_lead,"handoff_to_human": handoff_to_human}

def mock_llm_response(user_message: str, history: list):
    msg = user_message.lower()
    if any(w in msg for w in ["book","appointment","reserve","slot"]):
        date = "2026-08-30"
        if "tomorrow" in msg: date = "2026-08-30"
        elif "today" in msg: date = "2026-08-29"
        service = "haircut"
        for s in ["facial","hair color","spa","manicure","pedicure","beard"]:
            if s in msg: service = s; break
        time_match = re.search(r'(\d{1,2}\s*(?:am|pm))', msg)
        name_match = re.search(r'(?:my name is|i am|this is)\s+(\w+)', msg)
        name = name_match.group(1).capitalize() if name_match else "Guest"
        if time_match:
            time = time_match.group(1).upper().replace(" ", "")
            if ":" not in time: time = time.replace("AM", ":00 AM").replace("PM", ":00 PM")
            return {"tool_calls": [{"name": "book_appointment","arguments": {"name": name,"date": date,"time": time,"service": service,"phone": ""}}],"content": None}
        else:
            return {"tool_calls": [{"name": "check_availability","arguments": {"date": date,"service": service}}],"content": None}
    if any(w in msg for w in ["timing","open","hours","price","cost","location","address","where","offer","service"]):
        return {"tool_calls": [{"name": "answer_faq","arguments": {"question": user_message}}],"content": None}
    if any(w in msg for w in ["hi","hello","hey"]):
        return {"tool_calls": [],"content": "Hello! Welcome to Glow Salon. How can I help you today? You can book an appointment or ask about our services."}
    return {"tool_calls": [{"name": "answer_faq","arguments": {"question": user_message}}],"content": None}

def run_agent(user_message: str, history: list = None):
    import time
    start = time.time()
    history = history or []
    groq_key = os.getenv("GROQ_API_KEY","")
    has_groq = groq_key and groq_key.startswith("gsk_") and groq_key != "gsk_your_groq_key_here"
    api_key = os.getenv("OPENAI_API_KEY","")
    has_openai = api_key and api_key != "sk-your-key" and api_key.startswith("sk-")
    tool_results = []
    assistant_reply = ""
    mode = "mock"
    if has_groq:
        try:
            from groq import Groq
            client = Groq(api_key=groq_key)
            tool_desc = """
Available Tools (respond with JSON only):
1. check_availability(date: YYYY-MM-DD, service: haircut/facial/spa) - ONLY when user wants to check slots but hasn't said "book" yet
2. book_appointment(name, date: YYYY-MM-DD, time: e.g. '2:00 PM', service, phone) - When user says "book" / "book whichever available" / "book first slot" -> CALL THIS. Pick the FIRST available slot if user doesn't specify time. Use name="Guest" if no name given.
3. answer_faq(question) - Answer about timings, prices, location, services
4. handoff_to_human(reason) - Transfer if cannot help

RULE: If user says "Book X tomorrow at 2pm Priya" and you have name, date, time, service -> call book_appointment directly with date=2026-08-30 time="2:00 PM".
RULE2: If user says "book whichever day/any slot/whatever available/ok book" -> DO NOT keep checking dates. Pick the earliest date you already checked and call book_appointment with time=first available slot (e.g. "2:00 PM"). NEVER loop check_availability more than once for same service.

You MUST respond with ONLY one JSON object, no other text:
- For tools: {"tool": "tool_name", "arguments": {...}}
- For greetings/general chat: {"reply": "your message"}

Examples:
User: "What are your timings?" -> {"tool": "answer_faq", "arguments": {"question": "What are your timings?"}}
User: "Book haircut tomorrow at 2pm, I'm Priya" -> {"tool": "book_appointment", "arguments": {"name": "Priya", "date": "2026-08-30", "time": "2:00 PM", "service": "haircut", "phone": ""}}
User: "Check slots tomorrow for facial" -> {"tool": "check_availability", "arguments": {"date": "2026-08-30", "service": "facial"}}
User: "Hi" -> {"reply": "Hello! Welcome to Glow Salon & Spa. How can I help you today?"}
Current date is 2026-08-29. Tomorrow is 2026-08-30.
"""
            groq_system = SYSTEM_PROMPT + "\n\n" + tool_desc + "\nIMPORTANT: Do NOT use <think> tags. Be concise. Max 2 sentences. No preamble. Always use key \"tool\" not \"name\"."
            short_hist = history[-8:] if len(history) > 8 else history
            messages = [{"role": "system","content": groq_system}] + short_hist + [{"role": "user","content": user_message}]
            resp = client.chat.completions.create(model="qwen/qwen3.8-27b", messages=messages, max_tokens=800, temperature=0.2)
            raw = resp.choices[0].message.content.strip()
            print(f"[AGENT-GROQ RAW] {raw[:200]}")
            if not raw or len(raw) < 5:
                raise ValueError("Groq empty response")
            import re as re2
            raw_clean = re2.sub(r'<think>.*?</think>', '', raw, flags=re2.DOTALL).strip()
            raw_clean = re2.sub(r'<think>.*', '', raw_clean, flags=re2.DOTALL).strip()
            if not raw_clean: raw_clean = raw
            json_match = re2.search(r'\{.*\}', raw_clean, re2.DOTALL)
            if json_match:
                try: parsed = json.loads(json_match.group(0))
                except:
                    m = re2.search(r'"reply"\s*:\s*"([^"]*)', raw_clean)
                    if m: parsed = {"reply": m.group(1)}
                    else:
                        try: parsed = json.loads(json_match.group(0).replace("'", '"'))
                        except: parsed = {"reply": raw_clean}
            else:
                m = re2.search(r'"reply"\s*:\s*"([^"]*)', raw_clean)
                parsed = {"reply": m.group(1)} if m else {"reply": raw_clean}
            if "tool" in parsed: fn = parsed["tool"]; args = parsed.get("arguments", {})
            elif "name" in parsed: fn = parsed["name"]; args = parsed.get("arguments", parsed.get("parameters", {}))
            else: fn = None; args = {}
            if fn and fn in TOOL_MAP:
                print(f"[AGENT-GROQ] Calling tool: {fn} {args}")
                result = TOOL_MAP[fn](**args)
                tool_results.append({"tool": fn,"args": args,"result": result})
                follow_up = f"Tool {fn} returned: {json.dumps(result, default=str)[:400]}. Now give a short, friendly voice reply (1-2 sentences) to the user based on this result. If available_slots is non-empty, you MUST say they ARE available and list them. NEVER say \"no slots\" when available_slots has entries. Respond with plain text only, no JSON. No <think> tags."
                resp2 = client.chat.completions.create(model="qwen/qwen3.8-27b", messages=messages + [{"role": "assistant","content": raw},{"role": "user","content": follow_up}], max_tokens=400, temperature=0.3)
                raw2 = resp2.choices[0].message.content.strip()
                raw2_clean = re2.sub(r'<think>.*?</think>', '', raw2, flags=re2.DOTALL).strip()
                raw2_clean = re2.sub(r'<think>.*', '', raw2_clean, flags=re2.DOTALL).strip()
                if not raw2_clean: raw2_clean = raw2
                json_match2 = re2.search(r'\{.*\}', raw2_clean, re2.DOTALL)
                if json_match2:
                    try:
                        parsed2 = json.loads(json_match2.group(0))
                        assistant_reply = parsed2["reply"] if "reply" in parsed2 else raw2_clean
                    except:
                        m2 = re2.search(r'"reply"\s*:\s*"([^"]*)', raw2_clean)
                        assistant_reply = m2.group(1) if m2 else raw2_clean
                else: assistant_reply = raw2_clean
                assistant_reply = re2.sub(r'<think>.*?</think>', '', assistant_reply, flags=re2.DOTALL).strip()
                assistant_reply = re2.sub(r'<think>.*', '', assistant_reply, flags=re2.DOTALL).strip()
                if assistant_reply.startswith('{"reply"'):
                    try: j = json.loads(re2.search(r'\{.*\}', assistant_reply, re2.DOTALL).group(0)); assistant_reply = j.get("reply", assistant_reply)
                    except:
                        m3 = re2.search(r'"reply"\s*:\s*"([^"]*)', assistant_reply)
                        if m3: assistant_reply = m3.group(1)
            elif "reply" in parsed:
                assistant_reply = parsed["reply"]
                assistant_reply = re2.sub(r'<think>.*?</think>', '', assistant_reply, flags=re2.DOTALL).strip()
                assistant_reply = re2.sub(r'<think>.*', '', assistant_reply, flags=re2.DOTALL).strip()
                if not assistant_reply:
                    m0 = re2.search(r'"reply"\s*:\s*"([^"]*)', raw_clean)
                    assistant_reply = m0.group(1) if m0 else raw_clean
            else:
                assistant_reply = raw_clean
                assistant_reply = re2.sub(r'<think>.*?</think>', '', assistant_reply, flags=re2.DOTALL).strip()
                assistant_reply = re2.sub(r'<think>.*', '', assistant_reply, flags=re2.DOTALL).strip()
            mode = "groq"
            latency = round(time.time() - start, 2)
            try: log_lead(name="Caller", phone="", inquiry=user_message)
            except: pass
            return {"reply": assistant_reply,"tool_results": tool_results,"latency": latency,"mode": mode}
        except Exception as e:
            print(f"[AGENT] Groq error: {e}, trying OpenAI...")
    if has_openai:
        try:
            from openai import OpenAI
            client = OpenAI()
            messages = [{"role": "system","content": SYSTEM_PROMPT}] + history + [{"role": "user","content": user_message}]
            resp = client.chat.completions.create(model="gpt-4o-mini", messages=messages, tools=TOOLS, tool_choice="auto", max_tokens=300)
            msg = resp.choices[0].message
            if msg.tool_calls:
                for tc in msg.tool_calls:
                    fn = tc.function.name; args = json.loads(tc.function.arguments)
                    print(f"[AGENT-OPENAI] Calling tool: {fn} {args}")
                    result = TOOL_MAP[fn](**args)
                    tool_results.append({"tool": fn,"args": args,"result": result})
                    messages.append({"role": "assistant","tool_calls": [{"id": tc.id,"type": "function","function": {"name": fn,"arguments": tc.function.arguments}}]})
                    messages.append({"role": "tool","tool_call_id": tc.id,"content": json.dumps(result, default=str)})
                resp2 = client.chat.completions.create(model="gpt-4o-mini", messages=messages, max_tokens=200)
                assistant_reply = resp2.choices[0].message.content
            else: assistant_reply = msg.content
            mode = "openai"; latency = round(time.time() - start, 2)
            try: log_lead(name="Caller", phone="", inquiry=user_message)
            except: pass
            return {"reply": assistant_reply,"tool_results": tool_results,"latency": latency,"mode": mode}
        except Exception as e: print(f"[AGENT] OpenAI error: {e}, falling back to mock")
    decision = mock_llm_response(user_message, history)
    if decision["tool_calls"]:
        for tc in decision["tool_calls"]:
            fn = tc["name"]; args = tc["arguments"]
            print(f"[AGENT-MOCK] Calling tool: {fn} {args}")
            result = TOOL_MAP[fn](**args)
            tool_results.append({"tool": fn,"args": args,"result": result})
        last = tool_results[-1]
        if last["tool"] == "check_availability": slots = last["result"]["available_slots"]; assistant_reply = f"We have availability on {last['result']['date']}: {', '.join(slots)}. Which time works for you?"
        elif last["tool"] == "book_appointment": assistant_reply = f"Done! {last['result']['message']} Looking forward to seeing you!"
        elif last["tool"] == "answer_faq": assistant_reply = last["result"]["answer"][:300]
        elif last["tool"] == "handoff_to_human": assistant_reply = last["result"]["message"]
        else: assistant_reply = str(last["result"])
    else: assistant_reply = decision["content"]
    latency = round(time.time() - start, 2)
    try: log_lead(name="Caller", phone="", inquiry=user_message)
    except: pass
    return {"reply": assistant_reply,"tool_results": tool_results,"latency": latency,"mode": "mock"}

if __name__ == "__main__":
    hist=[]
    while True:
        try: user=input("Caller: ")
        except EOFError: break
        if user.lower() in ["quit","exit"]: break
        result=run_agent(user, hist)
        print(f"Ava ({result['latency']}s, {result['mode']}): {result['reply']}")
        hist.append({"role":"user","content": user}); hist.append({"role":"assistant","content": result['reply']})
# fix: 800tok no-think, history cap 8
