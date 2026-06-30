# Sakra World Hospital — Voice Receptionist

A fully functional AI voice receptionist for Sakra World Hospital, Bangalore. Callers can book, reschedule, cancel, and look up appointments by speaking naturally. Built with Vapi (voice AI), Claude Sonnet 4.6 (reasoning), FastAPI (backend), and PostgreSQL (database), deployed on Railway.

---

## Live Demo

**Phone number:** +1 (731) 595-8564
**Backend API:** https://voice-receptionist-production-7dca.up.railway.app
**API Docs:** https://voice-receptionist-production-7dca.up.railway.app/docs

Call the number and say something like:
> "I'd like to book an appointment with a cardiologist for next Monday morning."

---

## What It Does

- Book appointments with real Sakra World Hospital doctors across 8 departments
- Find available slots by department, doctor name, date, or time of day
- Reschedule existing appointments to a new slot with the same doctor
- Cancel appointments by confirmation code
- Look up existing bookings by confirmation code or phone number
- Handles concurrent booking attempts (exactly one succeeds)
- 14-day rolling slot calendar, 28% pre-booked to simulate a real hospital

---

## Architecture
<img width="2720" height="2320" alt="voice_receptionist_architecture" src="https://github.com/user-attachments/assets/7bf999c6-17a3-4c23-89e9-e4609c40c78f" />

```
Caller (phone/browser)
        │
        ▼
   Vapi Platform
   ├── Deepgram nova-2     (speech-to-text)
   ├── Claude Sonnet 4.6   (reasoning + tool calling)
   └── Vapi Savannah       (text-to-speech)
        │
        │ HTTP tool calls
        ▼
   Railway (cloud)
   ├── FastAPI backend
   │   ├── POST /api/find_slots
   │   ├── POST /api/book_appointment
   │   ├── POST /api/reschedule_appointment
   │   ├── POST /api/cancel_appointment
   │   └── POST /api/lookup_appointment
   └── PostgreSQL database
       ├── departments
       ├── doctors
       ├── slots
       ├── patients
       ├── appointments
       └── call_logs
```

---

## Tech Stack

| Layer | Technology |
|---|---|
| Voice platform | Vapi |
| LLM | Claude Sonnet 4.6 (Anthropic) |
| Speech-to-text | Deepgram nova-2 |
| Text-to-speech | Vapi Savannah |
| Backend framework | FastAPI 0.138 |
| ASGI server | Uvicorn |
| Database | PostgreSQL 18 |
| ORM | SQLAlchemy 2.0 |
| DB driver | psycopg[binary] 3.3 |
| Validation | Pydantic 2.13 |
| Deployment | Railway |
| Scraper | requests + BeautifulSoup4 + lxml |
| Eval harness | httpx + rich |
| HTTP client | httpx |
| Config | python-dotenv |

---

## Project Structure

```
voice-receptionist/
├── backend/                    # FastAPI backend
│   ├── app/
│   │   ├── api/
│   │   │   ├── appointment.py  # book, cancel, reschedule, lookup endpoints
│   │   │   ├── doctor.py       # find_slots endpoint
│   │   │   └── webhook.py      # Vapi end-of-call webhook
│   │   ├── database/
│   │   │   ├── connection.py   # SQLAlchemy engine + session
│   │   │   ├── models.py       # ORM models (Doctor, Slot, Appointment...)
│   │   │   └── seed.py         # seeds DB from clinic_doctors.json
│   │   ├── prompts/
│   │   │   └── system_prompt.txt
│   │   └── main.py             # FastAPI app entrypoint
│   ├── .env                    # DATABASE_URL (not committed)
│   ├── requirements.txt
│   └── schema.sql
│
├── scraper/                    # Doctor data scraper
│   ├── scrape_doctors.py       # scrapes Sakra World Hospital website
│   ├── map_departments.py      # maps doctors to departments
│   └── requirements.txt
│
├── agent/                      # Vapi agent deployment
│   ├── deploy.py               # creates/updates Vapi assistant
│   ├── tools.json              # tool schemas for all 5 endpoints
│   ├── assistant_config.json   # voice, model, transcriber config
│   ├── .env                    # VAPI_API_KEY + BACKEND_URL (not committed)
│   └── requirements.txt
│
├── evaluation/                 # Automated test harness
│   ├── evaluator.py            # conversational eval against live agent
│   ├── test_booking_flow.py    # 12 backend API tests
│   ├── run_all.py              # runs all evals
│   └── requirements.txt
│
└── data/
    └── clinic_doctors.json     # real scraped doctor data
```

---

## Setup & Running Locally

### Prerequisites
- Python 3.11+
- PostgreSQL 18
- Git

### 1. Clone the repo

```bash
git clone https://github.com/YOUR_USERNAME/voice-receptionist.git
cd voice-receptionist
```

### 2. Set up the backend

```bash
cd backend
python -m venv .venv

# Windows
.\.venv\Scripts\activate

# Mac/Linux
source .venv/bin/activate

pip install -r requirements.txt
```

Create `backend/.env`:
```
DATABASE_URL=postgresql+psycopg://postgres:YOUR_PASSWORD@localhost:5432/sakra_db
```

Create the database:
```bash
psql -U postgres -c "CREATE DATABASE sakra_db;"
```

Seed the database with real doctor data:
```bash
set PYTHONPATH=.    # Windows
export PYTHONPATH=. # Mac/Linux

python -m app.database.seed
```

Expected output:
```
Seeded 14 doctors across 8 departments.
Generated 1456 slots over the next 14 days.
Pre-booked 408 slots (28%) to simulate a partially-full real calendar.
```

Run the backend:
```bash
uvicorn app.main:app --reload
```

API docs available at: http://127.0.0.1:8000/docs

### 3. Run the backend tests

```bash
cd evaluation
python -m venv .venv
.\.venv\Scripts\activate  # Windows
pip install -r requirements.txt
pip install tzdata         # Windows only

# Make sure backend is running first
python test_booking_flow.py
```

Expected output (all 12 passing):
```
PASS  Backend is reachable and healthy
PASS  At least 5 real departments are loaded
PASS  At least 10 real doctors are loaded
PASS  Doctors have real names/titles (spot check)
PASS  find_slots rejects empty query with 400
PASS  Book happy path returns confirmation code
PASS  Concurrency: exactly one of 15 simultaneous bookings succeeds
PASS  Reschedule to a different doctor is rejected
PASS  Reschedule to same doctor's other slot succeeds
PASS  Old confirmation code is dead after reschedule
PASS  Old slot reopens after reschedule
PASS  Cancel succeeds
```

### 4. Set up the Vapi agent

```bash
cd agent
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

Create `agent/.env`:
```
VAPI_API_KEY=your_vapi_private_key
BACKEND_URL=https://your-railway-url.up.railway.app
```

Deploy the agent to Vapi:
```bash
python deploy.py
```

This creates the assistant and all 5 tools in your Vapi account. Copy the printed assistant ID and save it:
```
VAPI_ASSISTANT_ID=your-assistant-id
```

---

## Deployment (Railway)

The backend is deployed on Railway with a managed PostgreSQL add-on.

1. Push code to GitHub
2. Go to railway.app → New Project → Deploy from GitHub
3. Select the `backend/` folder as the root
4. Add environment variable: `DATABASE_URL` (Railway provides this automatically for the PostgreSQL add-on)
5. After deploy, run the seed script against Railway's database:

```bash
set DATABASE_URL=postgresql+psycopg://YOUR_RAILWAY_DB_URL
set PYTHONPATH=.
python -m app.database.seed
```

---

## API Endpoints

All endpoints are POST and accept/return JSON.

### Find slots
```
POST /api/find_slots
{
  "department": "Cardiology",
  "doctor_name": "",
  "date": "2026-06-28",
  "time_of_day": "morning"
}
```

### Book appointment
```
POST /api/book_appointment
{
  "slot_id": 42,
  "patient_name": "Priya Sharma",
  "patient_phone": "9123456789",
  "reason": "Chest pain follow-up"
}
```

### Lookup appointment
```
POST /api/lookup_appointment
{
  "confirmation_code": "SKR1042",
  "patient_phone": "9123456789"
}
```

### Reschedule appointment
```
POST /api/reschedule_appointment
{
  "confirmation_code": "SKR1042",
  "new_slot_id": 87
}
```

### Cancel appointment
```
POST /api/cancel_appointment
{
  "confirmation_code": "SKR1042"
}
```

---

## Data

Doctor and department data is real, scraped from the Sakra World Hospital website (sakraworldhospital.com/doctors) in June 2026. The slot calendar is synthetic but modelled on realistic Indian OPD scheduling conventions:

- Morning block: 9:30am–1:00pm
- Evening block: 5:00pm–7:00pm (some doctors)
- Senior consultants: longer per-patient slots (30 min)
- Junior consultants: shorter slots (15 min), higher throughput
- Working days vary by doctor (Mon–Sat typical)
- 28% of slots pre-booked to simulate a real hospital calendar

---

## Environment Variables

| Variable | Where | Description |
|---|---|---|
| `DATABASE_URL` | `backend/.env` | PostgreSQL connection string |
| `VAPI_API_KEY` | `agent/.env` | Vapi private API key |
| `BACKEND_URL` | `agent/.env` | Deployed Railway backend URL |
| `VAPI_ASSISTANT_ID` | `evaluation/.env` | Vapi assistant ID for eval harness |

---

## Evaluation

The evaluation harness in `evaluation/` tests both the backend API layer and the conversational agent layer.

**Backend tests** (`test_booking_flow.py`) — 12 automated checks:
- Health and data integrity checks
- Full booking happy path
- Concurrency safety (15 simultaneous bookings, exactly 1 succeeds)
- Business logic (reschedule to different doctor rejected)
- State consistency (old slot reopens after reschedule)

**Conversational eval** (`evaluator.py`) — drives the live Vapi agent through scripted scenarios and verifies the agent made the correct tool calls and the database reflects the expected state.

---

## Known Limitations

- Phone number is US-based (+1 731) — international callers need to use the Vapi dashboard's browser-based test call feature
- Slot calendar resets on each seed run (idempotent re-seeding wipes existing data)
- Vapi free tier credits apply (~$10 included on signup)
