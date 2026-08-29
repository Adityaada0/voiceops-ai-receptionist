# VoiceOps — Run Guide (2 minutes)

## 1) Cold Start (no keys, works for any cloner)
```bash
cd "D:/Hermes Space/voice-receptionist"
pip install -r requirements.txt
PYTHONPATH="." python -m uvicorn app:app --port 8000
# Open http://localhost:8000 → Try: "Book haircut tomorrow 2pm my name is Priya" (mode: mock)
```

## 2) With Groq FREE + Natural Voice (recommended demo)
```bash
cp .env.example .env
# Edit .env:
GROQ_API_KEY=gsk_...   # https://console.groq.com/keys  (14,400 req/day FREE)
MOCK_MODE=false
# One-time: Accept Orpheus terms → https://console.groq.com/playground?model=canopylabs%2Forpheus-v1-english → Accept
PYTHONPATH="." python -m uvicorn app:app --port 8000
# Open http://localhost:8000 (Chrome)
# Click 🎙️ Start Voice Call → say "Hi" → hear Orpheus autumn voice
# Verify: curl -X POST http://localhost:8000/tts -H "Content-Type: application/json" -d '{"text":"Hello"}' -i  # X-TTS: orpheus
```

**Chrome tips:** Allow mic (🔒 → Allow), speak within 2 sec of 🔴 Listening, use headphones to avoid echo. Typing works identically (same Groq brain).

## 3) Test Without Browser
```bash
PYTHONPATH="." python eval/test_calls.py        # 8/8, 1.1s avg, groq+mock
PYTHONPATH="." python -m uvicorn app:app --port 8000 &  # or agent CLI:
PYTHONPATH="." python agent.py                  # CLI loop
curl http://localhost:8000/health               # {"mode":"live"}
curl http://localhost:8000/calendar/appointments
curl http://localhost:8000/crm/leads
curl -s -X POST http://localhost:8000/chat -H "Content-Type: application/json" -d '{"message":"What are your timings?","history":[]}' | jq
```

## 4) Real Phone (optional, needs ID in India)
```bash
# 1. Twilio: https://www.twilio.com/try-twilio → get number
# 2. In .env: TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_PHONE_NUMBER
# 3. Expose: npx localtunnel --port 8000  OR  ngrok http 8000
# 4. Twilio Console → Phone Numbers → Your Number → Voice Webhook: https://YOUR_URL/voice/incoming (POST)
# 5. Call your Twilio number → same Groq brain, Twilio TTS (Polly.Aditi) on phone, Orpheus in browser
```

## 5) What to Show a Recruiter (30 sec each)
- `app.py` → FastAPI + Browser Voice UI + `/tts` Orpheus only + `/voice/incoming` Twilio
- `agent.py` → Hybrid Groq (qwen/qwen3.8-27b 800tok, prompt JSON) → Mock fallback, history cap 8, no <think>
- `tools/calendar_tool.py` → Always-demo slots (hash-stable, no null loop) + APT-xxx booking
- `tools/rag_tool.py` → Chroma → keyword+synonym fallback
- `eval/test_calls.py` → 8 scenarios, Hinglish supported

## 6) Troubleshooting
- `no-speech` → speak louder, closer mic, within 2 sec of 🔴
- `network` mic error → check internet (Chrome STT needs Google), or type
- `2-3 voices` → fixed (Orpheus only, mic muted while speaking, old audio killed) — refresh if old tab
- `I` / `{"reply"` truncation → fixed (800 tokens, not 300)
- `no slots` loop → fixed (calendar always returns slots)
- Orpheus 400 error `model_terms_required` → accept terms link above, restart
- OpenAI 429 → keep `GROQ_API_KEY`, `MOCK_MODE=false` still works via Groq→Mock

## 7) Stop / Restart
```bash
# Find PID: netstat -ano | findstr :8000
# Kill: taskkill /PID <pid> /F
# Restart: PYTHONPATH="." python -m uvicorn app:app --port 8000 --host 0.0.0.0
```
