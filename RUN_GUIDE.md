# Run VoiceOps locally

## First setup

Use a virtual environment. The local path was tested with Python 3.14 on Windows.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-local.txt
```

On macOS or Linux activate with `source .venv/bin/activate`. If you have uv, you can use `uv pip install -r requirements-local.txt`.

## Switching between English and Hinglish

In local chat, try "haircut on Monday", then "gyarah se do baje ke beech",
"pehla wala", "Aman" and "haan confirm kar do". Ava answers in English.
Ranges include both endpoints. "Nearest slot" searches up to 30 days,
starting today. Picking a slot still requires confirmation before saving.

For optional multilingual microphone input, run once in the activated environment.

~~~powershell
python -m pip install pywhispercpp==1.5.3
python setup_multilingual.py
~~~

Restart the server, refresh and enable **English + Hinglish mic** once.
The model runs locally and detects language per turn. Vosk remains the
faster default when installed. Try **Record** first because Whisper can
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

Restart the server, then select **Test Heart**. Enable **Read replies aloud**
for spoken responses. The fixed greeting plays from disk. New answers take
longer, especially the first time the model loads. **Stop audio** discards
pending playback but does not interrupt computation already running on the server.
If Heart cannot load, the page tries an installed English voice.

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
2. Select Test Heart if installed, otherwise Test voice uses a local English system voice.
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

The call assistant uses local English rules and a per-call draft. Weekday
names mean their next occurrence. Say AM or PM explicitly. In noisy rooms,
use manual Record to review the transcript first. The browser uses a simple
volume threshold and limits each turn to about 15 seconds. No audio files
are saved by the server. Run `node --test eval/call_ui.test.cjs` for the
simulated microphone test.

## Optional external services

Local mode ignores provider keys. Only set VOICEOPS_MODE=auto if you want to allow external processing and possible charges. The legacy requirements.txt targets Python 3.11. Use a separate environment for those dependencies. Set GROQ_API_KEY or OPENAI_API_KEY in your private environment. Auto mode can send messages and tool results to a provider, and Groq speech can receive replies. The browser still uses local Vosk for recording.

The Twilio routes /voice/incoming and /voice/process are optional examples. Telephone calls need a provider and a reachable webhook. Do not publish this local demo as a public phone endpoint.
