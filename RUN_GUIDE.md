# Run VoiceOps locally

For a follow-up, the local receptionist can use the last two exchanges
to interpret a short question. Try asking about hair color prices, then
“Is that the final amount?” The model picks a response category. Menu
prices, contact details and calendar actions stay in Python. If the salon
has no verified policy, Ava can offer its listed number. She cannot send
a request to staff or guarantee that they will accept it.

## Interrupting a spoken reply

With headphones connected, select **Let me interrupt Ava by speaking**
before starting a hands-free call. The mic stays active during playback.
Sustained sound stops Ava and the next pause sends your turn automatically.
Audio captured during uninterrupted playback is discarded in the browser.
This uses a volume threshold, so loud background sounds or speaker echo can
trigger it. Leave it unchecked to mute the mic during replies and use
**Stop audio** instead. For uncertain transcripts use **Record** outside a
call and review the text before sending.

Local startup loads installed speech and intent models in the background.
Set `VOICEOPS_PRELOAD=off` before launching to load them on demand instead.
When both Q4_K_M files are installed, VoiceOps prefers Qwen2.5 1.5B.
It uses 0.5B when the larger file is absent. The setup script still installs
the smaller model. Five fixed English responses can reuse audio in memory.
For short Hindi or Hinglish recordings, the Hindi mic uses a longer minimum
audio window than Auto. Review names, services and dates before sending.

## Trying local service recommendations

In browser chat, try these messages one at a time.

1. I'm getting married next week.
2. Budget thoda kam hai.
3. Do you take cards?
4. 800
5. Second one
6. Monday at 2 pm for Priya
7. Cancel

Only use "confirm booking" if you want a real entry in your local calendar.
The list shows up to three individually priced choices, ordered by price.
Ranges, starting prices, and services without a matching calendar entry
are excluded. A menu choice selects a service, not a reserved slot.
Choosing a haircut variant still uses the shared haircut calendar.

The local model composes short English follow-up questions from constrained
phrases. The app reads prices from the Services & Prices section of
`knowledge_base/business_faq.md` at startup. Restart after editing the menu.
Set `VOICEOPS_LLM=off` to use the standard questions without generation.
The recommendations apply to local browser calls and chat with a draft.

## Pausing and resuming a local booking

Try "haircut Monday at 2 pm for Aman", then "hang on" or "ruko".
Ava pauses the draft and releases the microphone in hands-free mode.
You can type questions about parking or payment while paused. Type
"resume" or restart the call and say "resume" to recheck the calendar.
If someone else took the slot, choose another time. Only a separate
"confirm booking" saves the reviewed appointment. "Cancel" clears the draft.
The draft lives on the current page. Reloading discards it. A pause
does not reserve a slot or change an existing appointment.

The optional local model selects a restricted intent label for indirect
requests. Calendar operations and FAQ facts come from the existing Python
tools. Replies are still templated. These changes cover local chat with a
draft and browser calls. The separate telephone webhook is unchanged.

## First setup

Use a virtual environment. The local path was tested with Python 3.14 on Windows.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-local.txt
```

On macOS or Linux activate with `source .venv/bin/activate`. If you have uv, you can use `uv pip install -r requirements-local.txt`.

## Switching between English, Hindi and Hinglish

Local browser chat and calls default to Auto. Try "मुझे सोमवार को हेयरकट चाहिए",
"दूसरा", "मेरा नाम अमन है", then "Hinglish mein bolo" or "speak English".
Switching keeps your draft. Say "बुकिंग पक्की करो" or "confirm kar do" to book.
You can also choose a fixed reply language. Auto uses common phrases and script
to estimate the language after transcription. Short replies usually keep the
previous language. Some FAQs and less common prompts still use English.
API clients can send language as auto, en (default), hi or hinglish on
/chat and /call/turn. Use reply for display and speech for /tts.

In local chat, try "haircut on Monday", then "gyarah se do baje ke beech",
"pehla wala", "Aman" and "haan confirm kar do".
Ranges include both endpoints. "Nearest slot" searches up to 30 days,
starting today. Picking a slot still requires confirmation before saving.

For optional multilingual microphone input, run once in the activated environment.

~~~powershell
python -m pip install pywhispercpp==1.5.3
python setup_multilingual.py
~~~

Restart the server and refresh. The microphone and reply languages are independent.
Select Hindi / Hinglish for mostly Hindi speech or English for mostly English.
Use Auto for switching languages or English fast for Vosk.
For faster spoken replies, enable **Prefer a fast device voice**. If the browser
has no matching local voice, Ava uses the regular voice. The timing line shows
the last recognition request, reply request and time to start audio playback.
**Record** keeps the last clip in browser memory for a slower full-context retry.
Change the microphone language before retrying if needed. Sending, starting a
new recording or call, or leaving the page clears the clip. Whisper can
take 20 seconds or more on a laptop CPU and mishear names, short phrases
and mixed-language speech. Check the transcript before sending.

## Optional offline microphone

In the same environment, run the following once. If pip has trouble building the srt dependency on Windows, use `uv pip install vosk==0.3.45`.

```sh
python -m pip install vosk==0.3.45
python setup_voice.py
```

This downloads the [Vosk small Indian English model](https://alphacephei.com/vosk/models) and checks the archive digest. To use another compatible English model, extract it and set VOSK_MODEL_PATH to the folder containing am and conf. Models and local records are ignored by Git.

## Ava's offline voice (Heart)

In the main virtual environment, run these commands once. The setup downloads
the two Kokoro files if missing, verifies them and renders the greeting locally.

```sh
python -m pip install kokoro-onnx==0.7.0 soundfile
python setup_heart.py
```

Restart the server, then select **Test voice**. Enable **Read replies aloud**
for spoken responses. The fixed greeting plays from disk. New answers take
longer, especially the first time the model loads. **Stop audio** discards
pending playback but does not interrupt computation already running on the server.
Kokoro uses af_heart for English and hf_alpha for Hindi and Hinglish.
If synthesis fails, the page tries an installed local voice for that language.

## Optional offline language model

The local assistant looks up direct matches first. If a salon question is unclear,
Qwen2.5 0.5B Instruct can suggest scheduling preferences or a topic for the FAQ.
Try "haircut", "how soon could you fit me in?" and "something a little later".
During a booking, the model can suggest a time of day, the next opening,
an earlier or later search, or a request to repeat the options. The calendar
supplies every opening. Only the caller can choose a time and confirm.
FAQ answers come from the
salon's Markdown file. The model cannot write appointments, confirm bookings,
or generate policies. It can still misunderstand a question.

Install once in the main environment on Windows with Python 3.11 or newer.

```powershell
uv pip install --only-binary llama-cpp-python --index https://abetlen.github.io/llama-cpp-python/whl/cpu llama-cpp-python==0.3.38
python setup_llm.py
```

The setup script verifies the SHA-256 of the [Q4_K_M model](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/blob/main/qwen2.5-0.5b-instruct-q4_k_m.gguf)
and stores it under models. Restart VoiceOps. Look for **Qwen scheduling + FAQ** in local mode.
Ask "How late can I come in?" or "Could you come to my apartment?".
The first model request takes longer to load. Set `VOICEOPS_LLM=off` before
launch to use keywords only. If the package or weights are missing, that fallback
is automatic.

Run `python -m eval.intent_check` and `python -m eval.intent_check --new`
to compare keyword-only and combined FAQ matching on two small development sets.
These timings exclude speech recognition, playback and speech generation.

## Launch

Run `python app.py` or double-click `start-local.cmd` on Windows. Open http://127.0.0.1:8000. The Windows launcher forces local mode. Stop with Ctrl+C.

1. Check that the page says Local mode. Type "Opening hours" to test chat.
2. Select Test voice to preview the chosen language. Auto starts in English.
3. Select Record and allow microphone access. Speak for up to 15 seconds. Check names and times before sending. Audio goes to the local server for transcription and is not saved by the application.
4. Ask for a haircut on a future weekday, then reply with an offered time and a first name. Confirm that the appointment remains after a restart.
5. For a callback demo, try "Call me back at 5550101010, my name is Sam". No call is placed.

The default database is voiceops.sqlite3 in the repository. Set VOICEOPS_DB to a separate database path to isolate a demo. Use the same time zone as the salon. The health endpoint reports local or auto mode, model installation and cloud voice configuration. It cannot check your microphone permission.

## Compare offline voices

This standalone experiment leaves the receptionist's voice unchanged. Download
`kokoro-v1.0.int8.onnx` and `voices-v1.0.bin` from the
[Kokoro ONNX release](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0)
into `models/`. Run these commands from the project folder using Python 3.12 on Windows.

```powershell
uv venv --python 3.12 .venv/audition
uv pip install --python .venv/audition/Scripts/python.exe kokoro-onnx==0.7.0 soundfile
.venv/audition/Scripts/python.exe eval/audition.py
```

Open `models/Ava-voices.html` to compare all three voices. The clips use identical
text and speed. The times in `models/audition.json` measure full line generation,
excluding model load and playback. The first line includes warm-up.

## Hands-free calls

Start the server in local mode with Vosk installed. Select **Start hands-free call**
and grant microphone access. Wait for **Listening** after each reply. A pause
of about a second automatically sends your turn to the local server. The browser
mutes the mic while Ava replies. Use **Stop audio** to interrupt her.

Try this conversation with sample data.

1. Type "I want a haircut on Monday morning" and start a hands-free call.
2. Say "Actually, make it a facial instead."
3. Choose an offered time, for example "Ten thirty AM" or "the first one".
4. Say "My name is Priya."
5. Review the readback, then say "confirm booking" or "cancel".

You can also say "the day after tomorrow" or "tonight". Morning means before
noon, afternoon runs from noon to before 5 PM, and evening starts at 5 PM.
The choice stays active across changes of service or day. Say "any time" to
remove it. To select by position, wait until Ava has listed the options.
If a slot was taken in the meantime, Ava asks again.

You can type corrections while the call is active. Choose **End call** to
release the microphone and clear the pending request. Cancellation only clears
the draft. It cannot reverse a saved appointment. Local browser chat and manual
Record use the same confirmation flow as hands-free calls. Starting a call
carries the current draft into it. Ending a call clears it. Legacy clients
that omit the draft field on /chat still use direct booking.

The call assistant uses local booking rules and a per-call draft. Weekday
names mean their next occurrence. Say AM or PM explicitly. In noisy rooms,
use manual Record to review the transcript first. The browser uses a simple
volume threshold and limits each turn to about 15 seconds. No audio files
are saved by the server. Run `node --test eval/call_ui.test.cjs` for the
simulated microphone test.

## Optional external services

Local mode ignores provider keys. Only set VOICEOPS_MODE=auto if you want to allow external processing and possible charges. The legacy requirements.txt targets Python 3.11. Use a separate environment for those dependencies. Set GROQ_API_KEY or OPENAI_API_KEY in your private environment. Auto mode can send messages and tool results to a provider, and Groq speech can receive replies. The browser still uses local Vosk for recording.

The Twilio routes /voice/incoming and /voice/process are optional examples. Telephone calls need a provider and a reachable webhook. Do not publish this local demo as a public phone endpoint.
