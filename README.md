# 🧭 Kompass

**A personal AI companion for self-regulation, pattern detection and health tracking — driven entirely by WhatsApp voice notes.**

You send a 30–90 second voice message about your day. Kompass transcribes it, extracts structured health & life data, enriches it with context (weather, calendar, menstrual cycle), detects **cross-domain correlations** over weeks, and reflects your own patterns back to you.

It is *not* a mood tracker. The core value is correlation across domains: how do cycle, sleep, medication, weather, conflicts, faith and energy interact?

> Single-user system, built as a portfolio project: conversational AI, data modeling, and explainable correlation analysis in one codebase.

---

## Architecture

```
WhatsApp (voice note)
        │
        ▼
   Twilio WhatsApp API ──(webhook POST)──► Flask backend
                                                │
                     ┌──────────────────────────┤
                     ▼                          ▼
              download OGG                 load context
              ffmpeg → mp3            (weather, calendar,
                     │                 cycle, last state)
                     ▼                          │
              Whisper (STT)                     │
                     │                          ▼
                     ▼                 persona system-prompt
              LLM extraction  ◄──────  (+ hardwired guardrails)
              (structured JSON)
                     │
                     ▼
              PostgreSQL
                     │
                     ▼
              LLM reply (check-in ack + max 1-2 follow-ups,
              or free-form thinking-partner conversation)
                     │
                     ▼
              Twilio ──► WhatsApp
```

**Scheduled jobs** (APScheduler, in-process): morning context message (weather + calendar + cycle day + at most *one* gentle nudge), evening context refresh, Sunday weekly report.

## Feature highlights

| Feature | What it does |
|---|---|
| **Voice-first check-ins** | Free-form German speech → structured rows in 13 domain tables. No forms, no required fields. A missed day is a data point, not a failure. |
| **Correlation engine** | Deterministic, explainable checks: movement↔energy, short sleep→next-day mood, luteal-phase clustering, pressure-drop trigger chains, conflict↔sleep, stress↔context, social absence, faith↔mood. Below ~2–4 weeks of data it stays silent instead of inventing patterns. |
| **Elvanse historical mirror** | On request ("spiegel") finds up to 3 past days *similar to today* (cycle phase, calendar load, sleep, pressure) and shows what was taken then and how it went. Ranked by similarity, **never** by outcome. Purely retrospective — no dose recommendations, ever. Closes with "deine Entscheidung." |
| **Proactive assistant** | Sleep care, movement nudges, social-contact nudges (pointing at *real people*, never itself), load brake, luteal-phase forward planning. Max one nudge per day, suggestion phrasing only. |
| **Conversation mode** | Long free-form voice notes are detected as "thinking out loud" and answered with full personal context + knowledge base — a thinking partner that helps sort a topic and then lets go. |
| **Persona layer** | Selectable tone (direkt / warm / coach / nuechtern / custom) stored in settings. Immutable guardrails are appended *after* the persona by code — no persona text can disable medical restraint or tone rules. |
| **Knowledge sync** | Paste your ChatGPT/Claude memory export (WhatsApp or `POST /api/knowledge/import`); an LLM extracts durable facts, deduplicates (hash + fuzzy), and stores only what's new. |
| **Weekly report** | Sunday evening: mood/energy/stress sparklines, sleep average, full Elvanse protocol, cycle overlay, movement, social balance, conflicts, faith, projects, habits, belief summary, the 1–3 strongest new patterns — plus up to 2 small coaching impulses for next week, derived directly from the data. |
| **Belief analysis** | The extraction layer surfaces Glaubenssätze (hindering/strengthening beliefs) that show through in check-ins — paraphrased statement, theme, original quote. Recurring hindering themes are mirrored back over weeks. Reflection material, never a diagnosis. |
| **Habit tracking with barrier analysis** | Habits are created explicitly (`gewohnheit neu Bewegung`) and logged from natural speech. A skipped habit without a reason triggers a gentle "why?" — the answers feed a barrier analysis that finds *structural* patterns ("you skip Wednesdays 4 out of 5 times — want to shrink the goal there?") instead of blaming discipline. |
| **Web app ("Therapeutenzimmer")** | `streamlit run webapp.py`: a full second surface over the same database and pipeline. Talk to Kompass with the browser microphone or by text, see every tracking domain visually, and use every assistant feature without WhatsApp. |

## Guardrails (by design, not by prompt)

- **No dose advice.** The medication module mirrors the past ("on May 12 you took…, it went…") and never speaks about today's dose. Out-of-range days (outside the doctor-approved 20–80 mg frame) are excluded from mirroring. Enforced in code *and* covered by tests.
- **No catastrophizing, no guilt language, no streaks.** ADHD-friendly by principle.
- **Points outward.** On social withdrawal it suggests real people, never itself as a substitute.
- **No weight/diet coaching.** Nutrition and weight are correlation data only.
- **Honest about uncertainty.** Every correlation check has a minimum-data threshold.

## Setup

### Prerequisites
- Python 3.12+
- **ffmpeg** on PATH (WhatsApp voice notes arrive as OGG; Whisper needs mp3)
  - Windows: `winget install ffmpeg` · macOS: `brew install ffmpeg` · Debian: `apt install ffmpeg` · Render: preinstalled
- A PostgreSQL database (Supabase free tier works; local SQLite fallback for development)
- Accounts/keys: Twilio (WhatsApp sandbox), OpenAI, OpenWeatherMap, optionally a Google service account for Calendar

### 1. Install

```bash
git clone <your-repo-url> kompass && cd kompass
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure

```bash
cp .env.example .env
# fill in every value — comments in the file explain each one
```

Key variables: `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_WHATSAPP_NUMBER`, `MY_WHATSAPP_NUMBER`, `OPENAI_API_KEY`, `OPENWEATHER_API_KEY`, `GOOGLE_CALENDAR_CREDENTIALS` (optional), `DATABASE_URL`, `CYCLE_START_DATE`.

### 3. Twilio WhatsApp sandbox

1. Twilio Console → Messaging → *Try it out* → *Send a WhatsApp message*.
2. Join the sandbox from your phone (send the `join <code>` message).
3. Set the sandbox **"When a message comes in"** webhook to `https://<your-host>/webhook/twilio` (HTTP POST).
4. For local testing, expose Flask with `ngrok http 5050` and use the ngrok URL.

### 4. Google Calendar (optional)

Create a service account in Google Cloud Console, download its JSON key, point `GOOGLE_CALENDAR_CREDENTIALS` at it, and **share your calendar** with the service-account email (read access).

### 5. Run

```bash
python run.py                     # dev server on :5050
# tables are created automatically on first start
```

### 6. Deploy on Render

The repo contains a `render.yaml` blueprint. Create a new Blueprint service from the repo, set all env vars from `.env.example` in the dashboard, and point the Twilio webhook at `https://<app>.onrender.com/webhook/twilio`.

> ⚠️ Render's free tier sleeps after inactivity — the in-process scheduler stops with it. Use the Starter tier, or set `ENABLE_SCHEDULER=false` and drive the jobs with Render Cron Jobs instead.

## Using it

| You send | Kompass does |
|---|---|
| 🎤 voice note | Check-in: extracts everything mentioned, asks at most 1–2 follow-ups |
| 🎤 long, reflective voice note | Conversation mode: thinking partner with full context |
| `report` | Weekly report now |
| `wo stehe ich` | Compact 7-day status mirror |
| `spiegel` | Elvanse historical mirror (similar days) |
| `stil warm` / `stil custom <text>` | Switch persona |
| `zyklusstart` | Set today as cycle day 1 |
| `gewohnheit neu <Name>` | Track a new habit |
| `gewohnheit weg <Name>` / `gewohnheiten` | Stop tracking / list habits with 14-day stats |
| long pasted text | Knowledge import (ChatGPT/Claude memory) with dedup |
| `hilfe` | Command overview |

## Web app — the "digital therapy room"

```bash
pip install -r requirements-dashboard.txt
streamlit run webapp.py             # opens on :8501
```

Reads and writes the same database as the WhatsApp bot (`DATABASE_URL`). Six pages:

| Page | What's there |
|---|---|
| 🎙️ **Check-in & Gespräch** | Record a voice note with the browser microphone (or type) — same Whisper → extraction → reply pipeline as WhatsApp, shown as a chat. |
| 📊 **Übersicht** | Stat tiles, mental-energy/satisfaction/stress curves, sleep, productivity, habits, belief themes, latest insights. |
| 🌙 **Körper & Elvanse** | Sleep hours & quality, weight curve (data only — no goals), Elvanse intakes as stacked split-pattern bars with subjective effect, cycle state and endo flares. |
| 🔍 **Zusammenhänge** | The centerpiece: "what lifts you, what drains you" — per-factor mood/energy deltas (movement, sleep, faith, contact, conflicts, luteal phase, pressure drops, habits), cycle-phase comparison, sleep→next-day-energy scatter, and the stored patterns with an on-demand analysis run. |
| 👥 **Menschen** | How days with each person compare to days without (mirror, not verdict), interaction timeline, conflict stats, social-contact strip. |
| 🧭 **Assistent & Berichte** | Weekly report, Elvanse mirror, status overview, habit management, persona switch, knowledge import — all WhatsApp commands as buttons. |

Optional: set `KOMPASS_WEB_PASSWORD` in `.env` to gate the app (recommended anywhere beyond localhost).

## Tests

```bash
pip install -r requirements-dev.txt
pytest tests/ -q
```

38 tests cover the critical paths: cycle phase math, extraction persistence (incl. beliefs and habit logs), correlation detection **and** its silence on thin data, similar-day ranking (similarity beats outcome; out-of-range days excluded; no recommendation language), persona guardrail immutability, knowledge dedup, and habit barrier analysis (weekday abort patterns, tone rules). LLM calls are mocked — no API keys needed to run the suite.

## Project structure

```
app/
├── __init__.py          # Flask app factory
├── config.py            # env-driven configuration
├── db.py                # SQLAlchemy engine/session
├── models.py            # 15 tables (checkins, mood, stress, medication, cycle, …)
├── messaging.py         # outbound WhatsApp (Twilio REST)
├── scheduler.py         # APScheduler jobs (morning, evening, Sunday)
├── routes/
│   ├── webhook.py       # Twilio webhook — central message router
│   └── api.py           # health, knowledge import, persona, insights, CSV export
└── services/
    ├── audio.py         # OGG download + ffmpeg conversion
    ├── transcription.py # Whisper
    ├── extraction.py    # transcript → JSON → tables
    ├── context.py       # context loader (last state, cycle, weather, calendar)
    ├── cycle.py         # cycle day/phase computation
    ├── persona.py       # persona presets + immutable guardrails
    ├── reply.py         # check-in replies + follow-up logic
    ├── conversation.py  # thinking-partner mode
    ├── correlations.py  # the correlation engine (8 checks + pattern alert)
    ├── similar_days.py  # Elvanse historical mirror
    ├── assistant.py     # proactive nudges + status overview
    ├── reports.py       # weekly report with sparklines
    ├── knowledge_sync.py# memory import + dedup
    ├── weather.py       # OpenWeatherMap + pressure delta
    └── calendar_svc.py  # Google Calendar (read-only)
```

## Technical decisions & assumptions

- **One LLM provider (OpenAI).** The brief allowed GPT-4o-mini or Claude Haiku; since the OpenAI key is already required for Whisper, one key runs everything. Model swappable via `LLM_MODEL`.
- **No ML for correlations.** Condition-based mean comparisons are fully explainable ("on days with X, Y averaged…") — the right tool at n≈30–100 data points, and honest thresholds are trivial to enforce.
- **Mode detection inside the extraction call.** The extraction LLM also classifies check-in vs. conversation — one call instead of two.
- **Webhook processing in a background thread.** Whisper + two LLM calls take 10–30 s; Twilio's webhook timeout is 15 s. The webhook acks instantly ("🎧 Angekommen…"), the real answer arrives via the REST API.
- **`create_all` instead of Alembic.** Single-user MVP; migrations can be added when the schema stabilizes.
- **Tests run on SQLite.** Models use portable JSON columns only, so the suite needs no running PostgreSQL.
- **Cycle model is deliberately simple** (textbook phase split, luteal ≈ last 14 days, scaled by configurable cycle length). It's a mirror, not a medical model.

## Screenshots

*(placeholder — add WhatsApp screenshots of a check-in, the morning message, the mirror and the weekly report here)*

## Privacy

Your health data stays in **your** database. All secrets live in `.env` (gitignored). No analytics, no third-party data sharing beyond the APIs the pipeline itself needs (Twilio, OpenAI, OpenWeatherMap, Google).

## License

Personal project — all rights reserved.
