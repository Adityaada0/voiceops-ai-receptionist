"""
FastAPI App - Main entry for:
- Local chat demo (browser)
- Twilio voice webhook (real phone calls)
"""
from fastapi import FastAPI, Request, Form
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from dotenv import load_dotenv
import os, io, tempfile, asyncio

load_dotenv()

from agent import run_agent
from tools.calendar_tool import get_booked_appointments
from tools.crm_tool import get_leads

app = FastAPI(title="VoiceOps Receptionist")

class ChatReq(BaseModel):
    message: str
    history: list = []

class TTSReq(BaseModel):
    text: str

@app.post("/tts")
async def tts(req: TTSReq):
    """Natural TTS: Orpheus ONLY"""
    text = req.text.strip()[:500]
    if not text:
        return JSONResponse({"error": "empty text"}, status_code=400)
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



@app.get("/", response_class=HTMLResponse)
def home():
    return """
<!DOCTYPE html>
<html>
<head>
<title>VoiceOps - AI Receptionist Demo</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
body{font-family:system-ui, sans-serif; max-width:800px; margin:0 auto; padding:20px; background:#0a0a0a; color:#eee;}
.card{background:#1a1a1a; border:1px solid #333; border-radius:16px; padding:20px; margin:20px 0;}
.badge{ background:#7c3aed; padding:4px 10px; border-radius:20px; font-size:12px; }
.chat{ height:400px; overflow-y:auto; border:1px solid #333; border-radius:12px; padding:15px; background:#111; }
.msg{ margin:10px 0; padding:10px 14px; border-radius:12px; max-width:80%; }
.user{ background:#7c3aed; margin-left:auto; text-align:right; }
.ava{ background:#222; border:1px solid #333; }
.input-row{ display:flex; gap:10px; margin-top:15px; }
input{ flex:1; padding:12px; border-radius:10px; border:1px solid #333; background:#222; color:#fff; }
button{ padding:12px 20px; border-radius:10px; border:none; background:#7c3aed; color:#fff; cursor:pointer; font-weight:600; }
button.voice{ background:#ec4899; }
button.voice.listening{ background:#ef4444; animation: pulse 1s infinite; }
button:disabled{ opacity:0.5; cursor:not-allowed; }
.tools{ font-size:12px; color:#888; margin-top:4px; }
h1{ background: linear-gradient(90deg,#7c3aed,#ec4899); -webkit-background-clip:text; -webkit-text-fill-color:transparent; }
@keyframes pulse { 0% { transform: scale(1); } 50% { transform: scale(1.05); } 100% { transform: scale(1); } }
.voice-status{ font-size:13px; color:#ec4899; min-height:18px; margin-top:8px; }
</style>
</head>
<body>
<h1>🎙️ VoiceOps — AI Voice Receptionist</h1>
<p><span class="badge">GROQ LIVE</span> Glow Salon & Spa, Bangalore • Groq qwen/qwen3.8-27b + Mock Fallback • No phone needed</p>

<div class="card" style="border-color:#ec4899; background:linear-gradient(135deg,#1a1a1a,#1e0f1f);">
<h3 style="margin:0 0 10px 0">🎤 Browser Voice Mode — Talk to Ava (No Phone / No ID)</h3>
<p style="font-size:13px; color:#aaa; margin:0 0 12px 0">Click start, speak into your laptop mic, Ava replies by voice. Same Groq brain as phone calls.</p>
<button id="voiceBtn" class="voice" onclick="toggleVoice()">🎙️ Start Voice Call</button>
<button onclick="stopSpeaking()" style="background:#333; padding:8px 14px; font-size:13px;">🔇 Stop</button>
<button onclick="testVoice()" style="background:#2563eb; padding:8px 14px; font-size:13px;">🔊 Test Audio</button>
<div id="voiceStatus" class="voice-status"></div>
<div id="voiceTranscript" style="font-size:12px; color:#888; margin-top:6px; min-height:16px;"></div>
</div>

<div class="card">
<h3>Try these (click or speak):</h3>
<button onclick="sendMsg('Hi')">Hi</button>
<button onclick="sendMsg('What are your timings?')">Timings?</button>
<button onclick="sendMsg('Price for haircut?')">Price?</button>
<button onclick="sendMsg('Book a haircut tomorrow at 2pm, my name is Priya')">Book Haircut</button>
<button onclick="sendMsg('Book a facial on 2026-08-30 at 10am for Rahul')">Book Facial</button>
<button onclick="sendMsg('Where are you located?')">Location?</button>
</div>

<div id="chat" class="chat"></div>

<div class="input-row">
<input id="inp" placeholder="Type or use voice... e.g. Book haircut tomorrow 2pm" onkeydown="if(event.key==='Enter')send()">
<button onclick="send()">Send 📤</button>
</div>

<div class="card" style="display:flex; gap:20px;">
<div style="flex:1"><h4>📅 Appointments</h4><pre id="apts" style="font-size:12px; white-space:pre-wrap;"></pre></div>
<div style="flex:1"><h4>📋 Leads</h4><pre id="leads" style="font-size:12px; white-space:pre-wrap;"></pre></div>
</div>

<script>
let history = [];
let recognition = null;
let isListening = false;
let voiceMode = false;
let isSpeaking = false;

function addMsg(text, cls, tools){
  const c=document.getElementById('chat');
  c.innerHTML+=`<div class="msg ${cls}">${text}${tools?`<div class='tools'>🔧 ${tools}</div>`:''}</div>`;
  c.scrollTop=c.scrollHeight;
}
async function sendMsg(t){ document.getElementById('inp').value=t; send(); }
async function send(){
  const inp=document.getElementById('inp');
  const msg=inp.value.trim(); if(!msg) return;
  await processMessage(msg);
  inp.value='';
}
async function processMessage(msg){
  addMsg(msg,'user');
  document.getElementById('voiceStatus').textContent = 'Ava is thinking...';
  const res=await fetch('/chat',{method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({message:msg, history})});
  const data=await res.json();
  addMsg(data.reply,'ava', data.tool_results.map(t=>t.tool).join(', ') + ` • ${data.latency}s • ${data.mode}`);
  history.push({role:'user', content:msg}); history.push({role:'assistant', content:data.reply});
  refreshData();
  // Speak reply if voice mode is active
  if(voiceMode) speak(data.reply);
  document.getElementById('voiceStatus').textContent = voiceMode ? 'Listening... speak now' : '';
  return data;
}
async function refreshData(){
  const a=await (await fetch('/calendar/appointments')).json();
  document.getElementById('apts').textContent= a.length? a.map(x=> `${x.id}: ${x.name} - ${x.service} @ ${x.date} ${x.time}`).join('\\n') : 'No bookings yet';
  const l=await (await fetch('/crm/leads')).json();
  document.getElementById('leads').textContent= l.length? l.slice(-5).map(x=> `${x.name}: ${x.inquiry.slice(0,40)}`).join('\\n') : 'No leads yet';
}
refreshData();
addMsg("Hello! Welcome to Glow Salon & Spa. I'm Ava. How can I help you today? Try voice or text!","ava");

// Voice functions
let lastError = null;
let errorCount = 0;
function initVoice(){
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if(!SR){
    alert('Voice not supported in this browser. Please use Chrome or Edge on desktop.');
    return null;
  }
  const rec = new SR();
  rec.continuous = false;
  rec.interimResults = false;
  rec.lang = 'en-IN';
  rec.onstart = () => {
    document.getElementById('voiceBtn').textContent = '🔴 Listening...';
    document.getElementById('voiceBtn').classList.add('listening');
    document.getElementById('voiceStatus').textContent = 'Listening... speak now (speak clearly)';
    lastError = null;
  };
  rec.onend = () => {
    document.getElementById('voiceBtn').textContent = '🎙️ Start Voice Call';
    document.getElementById('voiceBtn').classList.remove('listening');
    if(isSpeaking) return; // Ava is speaking — don't restart now, speak() will restart after audio
    // Don't auto-restart if there was a network error — it will just loop forever
    if(isListening && voiceMode && lastError !== 'network' && !speechSynthesis.speaking){
      // Only auto-restart if no error
      if(errorCount < 2){
        setTimeout(()=>{ if(voiceMode && isListening && !speechSynthesis.speaking) try{ rec.start(); }catch(e){} }, 800);
      }
    } else if(lastError === 'network'){
      document.getElementById('voiceStatus').innerHTML = '⚠️ Mic error: network — Chrome Speech API needs internet to reach Google. <br><small style=\"color:#aaa\">Fix: Check internet, or just type instead — typing uses the same Groq brain. <a href=\"#\" onclick=\"toggleVoice();return false;\" style=\"color:#ec4899\">Click to stop</a></small>';
    } else if(isListening){
      document.getElementById('voiceStatus').textContent = '';
    }
  };
  rec.onerror = (e) => {
    console.error('Speech error:', e.error, e);
    lastError = e.error;
    errorCount++;
    if(e.error === 'network'){
      document.getElementById('voiceStatus').innerHTML = '⚠️ Network error — Chrome cannot reach Google Speech service.<br><small style=\"color:#aaa\">This is not your mic — it is Chrome\\'s cloud STT needing internet.<br>• Check internet is on<br>• Try Chrome (not Brave/Firefox)<br>• Or just type — same Groq brain!<br>Error count: '+errorCount+'</small>';
      // Stop loop after network error
      isListening = false;
      voiceMode = false;
      try{ rec.stop(); }catch(e){}
    } else if(e.error === 'not-allowed'){
      document.getElementById('voiceStatus').textContent = 'Mic blocked — click 🔒 in address bar → Allow Microphone → Refresh';
      isListening = false;
      voiceMode = false;
    } else if(e.error === 'no-speech'){
      // Most common — user didn't speak loud/fast enough, or mic not picking up
      document.getElementById('voiceStatus').innerHTML = 'No speech heard — speak <b>immediately after</b> you see 🔴 Listening, loud & clear. <br><small style=\"color:#aaa\">Tip: Keep mic close, speak within 3 secs. Click Stop then Start to retry.</small>';
      lastError = null; // allow restart
      errorCount = 0;
      // Auto-restart listening once so user can try again without clicking
      setTimeout(()=>{
        if(voiceMode && isListening){
          document.getElementById('voiceStatus').textContent = 'Try again — Listening... speak now!';
          try{ rec.start(); }catch(e){}
        }
      }, 1000);
    } else {
      document.getElementById('voiceStatus').textContent = 'Mic error: ' + e.error + ' — try typing instead';
    }
  };
  rec.onresult = (e) => {
    errorCount = 0;
    lastError = null;
    const transcript = e.results[0][0].transcript;
    document.getElementById('voiceTranscript').textContent = 'You said: \"' + transcript + '\"';
    try{ rec.stop(); }catch(e){}
    processMessage(transcript);
  };
  return rec;
}
function toggleVoice(){
  if(!recognition) recognition = initVoice();
  if(!recognition) return;
  // Test mic permission first via getUserMedia
  if(!isListening){
    navigator.mediaDevices.getUserMedia({audio:true}).then(stream=>{
      // Mic works, close test stream and start recognition
      stream.getTracks().forEach(t=>t.stop());
      isListening = true;
      voiceMode = true;
      errorCount = 0;
      lastError = null;
      try{ recognition.start(); }catch(e){ console.log(e); }
      document.getElementById('voiceStatus').textContent = 'Voice call started — speak now';
    }).catch(err=>{
      document.getElementById('voiceStatus').innerHTML = 'Mic permission denied — click 🔒 in address bar → Allow Microphone<br><small>'+err.message+'</small>';
    });
  } else {
    isListening = false;
    voiceMode = false;
    errorCount = 0;
    try{ recognition.stop(); }catch(e){}
    speechSynthesis.cancel();
    document.getElementById('voiceStatus').textContent = 'Call ended — you can still type below';
    document.getElementById('voiceTranscript').textContent = '';
  }
}
function speak(text){
  console.log('TTS (orpheus only):', text);
  isSpeaking = true;
  try{ recognition.stop(); }catch(e){}
  // Kill any previous audio — this was causing 2-3 voices
  if(window._avaAudio){ try{ window._avaAudio.pause(); window._avaAudio.src=''; window._avaAudio.load(); }catch(e){} window._avaAudio=null; }
  let clean = text.replace(/\{[^}]*\}/g, '').trim();
  clean = clean.replace(/<think>.*?<\/think>/gs, '').trim();
  if(!clean) clean = text.replace(/<think>.*?<\/think>/gs, '').trim().slice(0,400);
  clean = clean.slice(0, 400);
  if(!clean){ isSpeaking=false; document.getElementById('voiceStatus').textContent='No text to speak'; return; }
  document.getElementById('voiceStatus').textContent = '🔊 Ava speaking...';
  fetch('/tts',{method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({text:clean})}).then(async r=>{
    if(!r.ok){ const j=await r.json().catch(()=>({})); throw new Error(j.error||('tts '+r.status)); }
    const blob = await r.blob();
    console.log('TTS orpheus bytes:', blob.size);
    const url = URL.createObjectURL(blob);
    const audio = new Audio(url);
    window._avaAudio = audio;
    audio.onended = ()=>{
      URL.revokeObjectURL(url);
      window._avaAudio=null;
      isSpeaking=false;
      if(voiceMode && isListening){
        document.getElementById('voiceStatus').textContent = 'Listening... speak now';
        setTimeout(()=>{ try{ recognition.start(); }catch(e){} }, 400);
      } else { document.getElementById('voiceStatus').textContent=''; }
    };
    audio.onerror = (e)=>{ console.error('Audio error',e); isSpeaking=false; document.getElementById('voiceStatus').textContent='Audio error'; };
    await audio.play();
  }).catch(e=>{
    console.error('Orpheus TTS failed', e);
    isSpeaking=false;
    document.getElementById('voiceStatus').textContent = 'TTS failed: '+(e.message||e)+' — try again';
  });
}
function fallbackBrowser(clean){ /* removed — orpheus only */ }
function stopSpeaking(){
  isSpeaking=false;
  if(window._avaAudio){ try{ window._avaAudio.pause(); window._avaAudio.src=''; window._avaAudio.load(); }catch(e){} window._avaAudio=null; }
  document.getElementById('voiceStatus').textContent = voiceMode ? 'Listening... speak now' : '';
}
function testVoice(){
  console.log('Test voice clicked');
  speak('Hello! This is Ava from Glow Salon. If you can hear me, your audio is working!');
}
</script>
</body>
</html>
    """

@app.post("/chat")
def chat(req: ChatReq):
    result = run_agent(req.message, req.history)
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
    reply = result["reply"][:400]  # Keep TwiML short
    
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
    return {"status": "ok", "service": "VoiceOps Receptionist", "mode": "mock" if os.getenv("MOCK_MODE","true")=="true" else "live"}

if __name__ == "__main__":
    import uvicorn
    print("Starting VoiceOps on http://localhost:8000")
    uvicorn.run(app, host="0.0.0.0", port=8000)

# Orpheus TTS: single-voice autumn, echo-cancelled, mic muted while speaking
