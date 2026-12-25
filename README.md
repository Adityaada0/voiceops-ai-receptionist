# VoiceOps · AI voice receptionist

**A FastAPI receptionist for a sample salon.** Ava handles appointment requests, answers questions from a business FAQ, and records leads. Customers can type in a browser, speak through a microphone, or call through an optional Twilio integration.

[Architecture](#architecture) · [Run locally](#run-locally) · [Voice setup](#voice-setup) · [Evaluation](#evaluation)

> **Project scope**  
> The calendar uses sample availability. Bookings and leads live in memory and reset when the server restarts. The handoff tool returns transfer instructions. It does not connect a live operator.

## Architecture

```mermaid
flowchart TD
    A[Browser text or speech] --> B[FastAPI chat]
    C[Twilio call] --> D[Voice webhooks]
    B --> E[Agent]
    D --> E
    E --> F[Availability and bookings]
    E --> G[Business FAQ]
    E --> H[Leads and handoff]
    F --> I[Reply]
    G --> I
    H --> I
    I --> J[Browser text or Orpheus audio]
    I --> K[Twilio voice response]
```

The browser uses the Web Speech API to turn speech into text. The agent selects a tool, passes in the request details, and uses the result to answer. During audio playback, the browser pauses the microphone so Ava does not hear her own reply.

| Component | Responsibility |
| --- | --- |
| [FastAPI app](app.py) | Serves the browser interface, chat, speech synthesis and Twilio webhooks. |
| [Agent](agent.py) | Routes messages through Groq, OpenAI or local rules and records tool calls. |
| [Calendar](tools/calendar_tool.py) | Returns available times for a date and service, then assigns a booking ID. |
| [FAQ retrieval](tools/rag_tool.py) | Searches the salon knowledge base with vector or keyword matching. |
| [Lead tracking](tools/crm_tool.py) | Records contact details and prepares handoff instructions. |
| [Tool server](mcp_server.py) | Exposes separate HTTP endpoints for availability, bookings, FAQs and leads. |

## Run locally

Use Python 3.11. For local text mode, leave `GROQ_API_KEY` and `OPENAI_API_KEY` unset in both the environment and any local `.env` file.

```bash
git clone https://github.com/Adityaada0/voiceops-ai-receptionist.git
cd voiceops-ai-receptionist
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app:app --port 8000 --reload
```

On Windows PowerShell, activate the environment with `.\.venv\Scripts\Activate.ps1` in place of `source .venv/bin/activate`.

Open `http://localhost:8000` in your browser. Try a question such as *What are your opening hours?* or *Book a haircut tomorrow at 2 PM for Priya.* Use the following endpoints to inspect the local state.

```bash
curl http://localhost:8000/health
curl http://localhost:8000/calendar/appointments
curl http://localhost:8000/crm/leads
```

For a terminal conversation, run `python agent.py` from the repository root.

## Voice setup

### Browser

1. Set `GROQ_API_KEY` in a local `.env` file and set `MOCK_MODE=false`. Keep provider keys out of version control.
2. Enable access to [Orpheus](https://console.groq.com/playground?model=canopylabs%2Forpheus-v1-english) for speech synthesis. The app requests the `autumn` voice.
3. Restart the server. In a browser with speech recognition support, select **Start Voice Call** and allow microphone access.

The text agent can also use `OPENAI_API_KEY` as a fallback. Browser voice output uses Groq. Check the mode returned by each chat request to see which provider handled it.

### Twilio

Configure a Twilio number to send incoming voice requests by HTTP POST to `https://<your-host>/voice/incoming`. The response asks Twilio to collect speech and send the transcript to `/voice/process`. The same agent handles browser and phone requests.

## Evaluation

From the repository root, run the [eight conversation scenarios](eval/test_calls.py).

```bash
python -m eval.test_calls
```

The script prints each reply, the tools invoked, the agent mode and elapsed time. It reports the average agent response time across the run.

For cases with an expected tool, a pass means the agent called that tool. The greeting has no tool assertion. To verify a booking, inspect the appointment record as well. The timing excludes browser speech recognition and audio playback.
