# VoiceOps | Local voice receptionist

A FastAPI receptionist for a sample salon. Ask for opening hours, check available appointments, book a slot or request a callback. Local mode needs no API keys and makes no paid calls. The first setup needs internet access to install packages and an optional speech model.

[Run guide](RUN_GUIDE.md) | [Conversation checks](eval/test_calls.py) | [Salon FAQ](knowledge_base/business_faq.md)

## Try it

After setup, run `python app.py` and visit http://127.0.0.1:8000. Windows users can double-click `start-local.cmd`.

- Ask "Haircut slots tomorrow". On Sundays the salon is closed. Use a future YYYY-MM-DD date instead.
- Choose an offered time, for example "the second one for Priya". Review the details and say or type "confirm booking". To change a pending request, try "Actually, make it the day after tomorrow in the evening."
- Ask "How long does a haircut take?" or "Do you accept UPI?"
- Select Record, stop after a short sentence, check the transcript and press Send. Enable Read replies aloud for [Kokoro Heart](RUN_GUIDE.md) or an installed English fallback voice.

## Architecture

```mermaid
flowchart LR
  Mic[Browser microphone] --> PCM[16 kHz mono audio]
  PCM --> Vosk[Local Vosk]
  Vosk --> Review[Editable transcript]
  Review --> Chat[FastAPI chat]
  Text[Typed question] --> Chat
  Chat --> Router[Local intent rules]
  Router --> FAQ[Markdown FAQ]
  FAQ -->|Unmatched question| Qwen[Optional offline Qwen topic classifier]
  Qwen --> Lookup[Look up accepted topic in Markdown]
  Lookup --> Reply
  Router --> DB[SQLite calendar]
  Router --> Leads[In-memory callbacks]
  FAQ --> Reply[Text, Kokoro Heart or system voice]
  DB --> Reply
  Leads --> Reply
```

[Local routing](tools/local_router.py) handles a small English vocabulary. An [optional local language model](tools/understanding.py) helps match unfamiliar questions to the salon FAQ. [Calendar rules](tools/calendar_tool.py) use the server clock and a fixed schedule. A database constraint allows one appointment per service, date and start time. It does not model staff, overlapping services or appointment durations. Callback requests expire when the process exits and do not trigger calls.

## Evaluation

Run `python -m eval.test_calls` and `python -m unittest discover -s eval -v`. The scenarios check replies, tool selection and stored records in temporary databases. The regression suite covers duplicate requests, closed dates, malformed times, local provider isolation, callbacks and the transcription interface. It does not measure live microphone accuracy.

## Scope

Keep this demo on loopback and use sample data. The dashboard shows all bookings and callback requests without sign-in. SQLite stores appointment details in plain text. The demo has no real calendar integration, cancellation workflow or operator transfer. The separate `mcp_server.py` is an HTTP wrapper, not a complete MCP implementation.

Groq, OpenAI and Twilio are optional external integrations. See the [run guide](RUN_GUIDE.md) for opt-in details.
