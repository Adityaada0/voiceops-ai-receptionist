"""
FastAPI App - Main entry for:
- Local chat demo (browser)
- Twilio voice webhook (real phone calls)
"""
import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, Form
from fastapi.responses import HTMLResponse, JSONResponse, Response, FileResponse
from fastapi.concurrency import run_in_threadpool
from pathlib import Path
from typing import Literal
from tools import heart, languages, speech, understanding
from tools.spoken import spoken
from tools.conversation import Draft, Turn, respond
import logging
from pydantic import BaseModel
from dotenv import load_dotenv
import os

load_dotenv()

from agent import run_agent, local_mode
from tools.calendar_tool import get_booked_appointments
from tools.crm_tool import get_leads

def warm_models():
    # Share the request locks so a first call cannot load a second copy.
    for name, enabled, lock, load in (
        ("Whisper", speech.multilingual, speech._lock, speech.whisper),
        ("Qwen", understanding.available, understanding._lock, understanding._load),
        ("Heart", heart.available, heart._lock, heart.engine),
        ("Vosk", speech.english, speech._lock, lambda: speech.load_model(speech.model_path())),
    ):
        try:
            if enabled():
                with lock:
                    load()
                logging.info("%s ready", name)
        except Exception:
            logging.exception("Could not preload %s", name)


@asynccontextmanager
async def lifespan(app):
    task = None
    if local_mode() and os.getenv("VOICEOPS_PRELOAD", "on").lower() != "off":
        task = asyncio.create_task(asyncio.to_thread(warm_models))
    try:
        yield
    finally:
        if task:
            await task


app = FastAPI(title="VoiceOps Receptionist", lifespan=lifespan)

class ChatReq(BaseModel):
    language: languages.Mode = "en"
    message: str
    history: list = []
    draft: Draft | None = None

class TTSReq(BaseModel):
    text: str

def cloud_voice():
    return not local_mode() and os.getenv("GROQ_API_KEY", "").startswith("gsk_")


@app.post("/tts")
def tts(req: TTSReq):
    raw = req.text.strip()[:500]
    hindi = bool(languages.DEV.search(raw))
    text = languages.spoken_hi(raw) if hindi else spoken(raw)
    if not text:
        return JSONResponse({"error": "empty text"}, status_code=400)
    if hindi or not cloud_voice():
        if heart.available():
            try:
                return Response(content=heart.synthesize(text), media_type="audio/wav",
                                headers={"X-TTS": "hf_alpha" if hindi else "af_heart", "Cache-Control": "no-store"})
            except Exception:
                logging.exception("Heart synthesis failed")
        return JSONResponse({"error": "Local Heart voice unavailable."}, status_code=503)
    try:
        from groq import Groq
        groq_key = os.getenv("GROQ_API_KEY","")
        if not groq_key.startswith("gsk_"):
            return JSONResponse({"error": "no groq key"}, status_code=500)
        client = Groq(api_key=groq_key)
        resp = client.audio.speech.create(model="canopylabs/orpheus-v1-english", input=text, voice="autumn", response_format="wav")
        data = resp.read()
        if not data or len(data) < 1000:
            return JSONResponse({"error": "empty audio"}, status_code=500)
        print(f"[TTS] Orpheus ok {len(data)} bytes")
        return Response(content=data, media_type="audio/wav", headers={"X-TTS":"orpheus"})
    except Exception as e:
        print(f"[TTS] Orpheus fail: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)



@app.get("/")
def home():
    return FileResponse(Path(__file__).with_name("index.html"))


@app.post("/transcribe")
async def transcribe(request: Request, mixed: bool = False,
                     language: Literal["auto", "hi", "en"] = "auto", full: bool = False):
    if not speech.available():
        return JSONResponse({"error": "Install Vosk or Whisper and its model first."}, status_code=503)
    if request.headers.get("content-type") != "application/octet-stream":
        return JSONResponse({"error": "Expected 16 kHz mono PCM16."}, status_code=415)
    pcm = bytearray()
    async for chunk in request.stream():
        if len(pcm) + len(chunk) > 16000 * 2 * 16:
            return JSONResponse({"error": "Please record at most 15 seconds."}, status_code=413)
        pcm.extend(chunk)
    if not pcm or len(pcm) % 2:
        return JSONResponse({"error": "Invalid recording."}, status_code=400)
    try:
        if full or language != "auto":
            return {"text": await run_in_threadpool(speech.transcribe, bytes(pcm), True, language, full)}
        if mixed:
            return {"text": await run_in_threadpool(speech.transcribe, bytes(pcm), True)}
        return {"text": await run_in_threadpool(speech.transcribe, bytes(pcm))}
    except (ImportError, OSError, RuntimeError):
        return JSONResponse({"error": "Check the speech recognizer installation and model."}, status_code=503)


@app.post("/call/turn")
def call_turn(turn: Turn):
    return respond(turn)


@app.post("/chat")
def chat(req: ChatReq):
    if local_mode() and req.draft is not None:
        return {"mode": "local", **respond(Turn(message=req.message, language=req.language,
                                               draft=req.draft, history=req.history[-8:]))}
    result = run_agent(req.message, req.history)
    result["speech"] = spoken(result["reply"])
    return result

@app.get("/calendar/appointments")
def appointments():
    return get_booked_appointments()

@app.get("/crm/leads")
def leads():
    return get_leads()

# Twilio Voice Webhook - handles real phone calls
@app.post("/voice/incoming")
async def voice_incoming(request: Request):
    """
    Twilio hits this when someone calls your number.
    Returns TwiML to answer and gather speech.
    """
    twiml = """<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say voice="Polly.Aditi">Hello, welcome to Glow Salon and Spa. How can I help you today?</Say>
    <Gather input="speech" action="/voice/process" method="POST" timeout="5" speechTimeout="auto" language="en-IN"/>
    <Say>We didn't hear anything. Please call again. Goodbye!</Say>
</Response>"""
    return HTMLResponse(content=twiml, media_type="application/xml")

@app.post("/voice/process")
async def voice_process(request: Request, SpeechResult: str = Form(None), From: str = Form(None)):
    # SpeechResult is what caller said (via Twilio STT)
    caller_speech = SpeechResult or "Hello"
    phone = From or ""
    
    print(f"[VOICE] Caller ({phone}): {caller_speech}")
    result = run_agent(caller_speech)
    reply = spoken(result["reply"][:400])
    
    # Escape XML
    reply = reply.replace("&", "and").replace("<", "").replace(">", "")
    
    twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say voice="Polly.Aditi">{reply}</Say>
    <Gather input="speech" action="/voice/process" method="POST" timeout="5" speechTimeout="auto" language="en-IN"/>
    <Say>Thank you for calling Glow Salon. Goodbye!</Say>
</Response>"""
    return HTMLResponse(content=twiml, media_type="application/xml")

@app.get("/health")
def health():
    return {"status": "ok", "service": "VoiceOps Receptionist",
            "mode": "local" if local_mode() else "auto",
            "microphone": speech.available(),
            "multilingual": speech.multilingual(),
            "english": speech.english(),
            "local_classifier": understanding.available(),
            "heart": heart.available(), "cloud_voice": cloud_voice()}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
