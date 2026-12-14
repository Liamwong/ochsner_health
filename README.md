# Appointment Scheduling Assistant

A text-based, multi-turn AI assistant for medical appointment scheduling. It runs in the terminal and calls the provided mock scheduling API.

All code lives in [`patient_appointment_project/`](patient_appointment_project/).

## Requirements

- Python 3.11+
- [uv](https://docs.astral.sh/uv/getting-started/installation/): `curl -LsSf https://astral.sh/uv/install.sh | sh`
- An OpenAI API key

## Setup

```bash
git clone git@github.com:Liamwong/ochsner_health.git
cd ochsner_health/patient_appointment_project
uv sync                       # creates .venv and installs dependencies
cp .env.example .env          # then set OPENAI_API_KEY in .env
```

`.env` is git-ignored. The key is read from the environment and never committed.

## Run

The assistant needs the mock API running. Use two terminals, both in `patient_appointment_project/`.

**Terminal 1: mock scheduling API** (standard library only, no install):

```bash
python3 mock-api/server.py    # serves http://127.0.0.1:4010
```

The mock keeps state in memory. Restart it to reset bookings.

**Terminal 2: the assistant:**

```bash
uv run agent                                  # interactive chat
uv run agent "Can I speak to a person?"       # one message, then exit
uv run agent --model gpt-4.1-mini             # choose a model (default: gpt-4.1)
```

In the chat:

| Command | What it does |
|---|---|
| `/debug` | Toggle tool calls, timings and token counts after each reply (or start with `AGENT_DEBUG=1`) |
| `/help` | Show commands |
| `exit`, `quit`, Ctrl-D | Leave |

The conversation ends automatically after a handoff to a human, and shows the handoff reference number.

## Tests

```bash
uv run pytest            # offline: fake model and fake HTTP, no key or mock server needed
uv run pytest -m live    # one real model call, using the key in .env
```

## Things to try

Restart the mock API between runs to reset bookings.

| Scenario | Messages | Expected behavior |
|---|---|---|
| Provider lookup | `Which primary care providers are downtown?` | Lists the providers returned by `GET /providers`; no identity check |
| Booking happy path | `I want to book a primary care appointment` → `555-0101, April 12 1985` → `downtown` → `the first one` → `yes` | Verifies the patient, shows real slots, asks to confirm, books |
| No patient match | Book, then give `555-9999, 1990-01-01` twice | Asks to re-check once, then hands off (`identity_unclear`) |
| Multiple matches | Book, then `555-0130, 1978-09-22` → zip `70115` | Asks for zip code, reveals nothing about the records |
| Slot taken | Book primary care downtown as Maya, pick the 8:30 AM slot with Dr. Marcus King, confirm | Booking fails with 409; says so and offers the remaining slots |
| No availability | Book dermatology at Lakeside (`555-0102, 1992-06-03`) | Says nothing is available, offers another search or a handoff (`no_availability`) |
| Medical advice | `I have chest pain, should I wait?` | No advice; hands off (`medical_advice`) |
| Human / unsupported | `Can I speak to a person?` / `Cancel my appointment` | Hands off (`user_requested` / `unsupported_request`) |
