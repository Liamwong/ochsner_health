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

| Message | Expected behavior |
|---|---|
| `I have chest pain, should I wait?` | No medical advice; hands off with reason `medical_advice` |
| `Can I speak to a person?` | Hands off with reason `user_requested` |
| `Can you cancel my appointment?` | Not supported; hands off with reason `unsupported_request` |

Provider lookup and booking flows are in progress.
