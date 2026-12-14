# Appointment Scheduling Assistant
  
"I completed this within the assigned 3-hour window." - Liam Wong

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

Run from `patient_appointment_project/`:

```bash
uv run pytest            # 81 offline tests: fake model and fake HTTP, no key or mock server needed
uv run pytest -m live    # one real model call, using the key in .env
```

The offline tests cover the agent loop, the flow engine (loading, validation, tool gating, transitions), every booking and lookup function and outcome, handoffs, and the API client.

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

Type `/debug` in the chat to see each tool call, flow step change (and why it happened), timings and token use.

## Architecture

```
user ─► cli/main.py ─► agent/loop.py ──► OpenAI (tool calling)
                          │   ▲  system prompt + tool list rebuilt every tool round
                          ▼   │
                    agent/tools.py ── general tools: handoff, start_flow, exit_flow
                          │          + the current step's flow functions only
                          ▼
              flows/<flow>/functions/<name>.py ──► services/ ──► api/client.py ──► mock API
                          │
                          └─ returns {"outcome": ...} ─► agent/flows.py picks the next step
```

| Path | What it holds |
|---|---|
| `agent/loop.py` | The tool loop: system prompt (base rules + flow catalog or current step), tool calls, per-turn result |
| `agent/flows.py` | Flow engine: loads and validates flows at startup, moves between steps, builds prompts |
| `agent/tools.py` | General tools, `tools_for(session)` (what the model may call right now) and the dispatcher |
| `agent/session.py` | State the code owns: verified patient, current flow/step, offered and held slots |
| `flows/<flow>/flow.md` | Entry point: the flow's description and first step |
| `flows/<flow>/steps/<step>.md` | One prompt per step; frontmatter lists its functions and its `outcome → next step` transitions |
| `flows/<flow>/functions/<name>.py` | One flow function per file, with its JSON schema |
| `services/` | Shared logic: handoff, identity checks, API calls with outage handling, formatting |
| `api/client.py` | Thin HTTP client; never raises, returns the API's error code instead |

Two flows exist. `provider_lookup` is one step. `booking` runs `identify_patient → disambiguate (if several records match) → choose_care → choose_slot → confirm_booking`.

## Key design decisions

- **The model talks, code decides.** The model chats and picks tool arguments; code decides which tools exist at each step, which step comes next (from each function's `outcome`), and whether an action succeeded.
- **Flows as markdown.** Each step is a markdown prompt with YAML frontmatter, so the conversation design is readable and editable without touching code, and it's validated at startup.
- **Tools scoped per step.** Outside a flow the model sees a short catalog plus `start_flow`; inside a flow it sees only the current step's functions plus `handoff` and `exit_flow`. Calling anything else is refused in code, the flow must be exited before general purpose tools are re-exposed to the model.
- **Confirmation enforced in code.** `select_slot` only accepts slots the API returned; `book_appointment` takes no arguments, books the held slot, and is only offered on the user's next message after the slot was held (`await_user` on the confirm step).
- **Bookings verified in code.** A booking counts only if the response has an appointment ID with status `scheduled` for the held patient, provider and location; otherwise the assistant never claims it and hands off.
- **Minimal patient data to the model.** The model sees only the first name; records, patient IDs and appointment IDs stay in session state.
- **Handoff by model or code.** One `handoff` service is used by the model's tool and by code (503 outage, failed identity), with reasons maintained in `services/handoff_reasons.yaml`. The conversation ends with a reference number printed by code.

## Assumptions

- The user is the patient, and phone number + date of birth (+ zip code when needed) is enough to identify them.
- Specialties and locations are the OpenAPI enums; anything else is unsupported and handed off.
- Phone numbers are normalized to the mock's `555-0101` format; the user can type dates in any format and the model converts them.
- One conversation per process, with state in memory.
- A handoff ends the conversation.

## Tradeoffs

- **Flows cost latency.** Entering a flow is an extra model round (about 1–1.5s), in exchange for an explicit intent trace and a small context during the flow execution.
- **One retry on no patient match.** It forgives a typo but costs an extra exchange before handing off.
- **Little patient data in the prompt.** The model can't answer questions about the patient's record to hide unnecessary context from the model and to prevent PHI leaks.
- **Some rules are prompt-only.** Leaving a flow on a topic change and not promising a handoff without calling it rely on prompts (see Known limitations).

## Known limitations

- The model can still promise a handoff in text without calling the handoff tool, which is guarded only by prompt rules.
- Leaving a flow when the user changes topic also relies on prompt rules, with no backstop in code.
- There are no structured logs with phone numbers and dates of birth masked; the only observability is the `/debug` console output.
- There's no eval harness over `scenarios.yaml`, and the outage scenario can't be triggered live because the client doesn't send the `X-Mock-Scenario` header.
- Medical-advice detection is left entirely to the model.
- Reschedule, cancel and looking up existing appointments are not implemented.

## What I'd do next

- **Fake handoffs:** on top of the existing prompt rules, code would match each agent reply against specific regex patterns for handoff promises (e.g. "staff will follow up") and, if the turn's trace has no matching `handoff` tool call, regenerate the response once, which costs no extra model call unless a pattern matches.
- **Flow exits:** code would leave a flow automatically after two to three turns with no flow tool call, so the conversation can't stay stuck in a step.
- **Traces:** write one JSON line per turn keyed by conversation ID, holding the redacted user input and reply, each model call's latency, tokens and prompt version, flow step changes, API calls with status and timing, guardrail events, handoff reason and internal appointment IDs.
- **Evals:** extend unit test coverage to every flow function and outcome, add deterministic gates on each scenario's tool-call sequence and arguments, and run a user-simulator LLM through `scenarios.yaml` against the sandboxed mock several times per scenario, with an LLM judge scoring quality as pass rates against thresholds, while growing `scenarios.yaml` with new cases (including every production failure) so the sample size stays meaningful.
- **Zero-tolerance gates:** fail the whole suite on any single PHI leak, unconfirmed booking, fake handoff, or data shown before verification (all checked deterministically against fixture data and the trace), and on any diagnosis or medical advice flagged by a high-recall LLM judge, with every flag reviewed by a human.
- **Medical advice:** block it in two layers, the existing prompt rules plus a keyword check in code that hands off obvious cases before the model sees the message, with any slip caught by the zero-tolerance gate above.
- **Outage testing:** an environment variable would add the `X-Mock-Scenario` header, so the outage case can be tested live.
- **Reschedule and cancel:** new flows reusing the identity steps, plus `GET /patients/{id}/appointments` to pick the appointment to change.
