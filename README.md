# Parking Reservation Chatbot with Administrator Approval

[![CI](https://github.com/ihor-voronin/Practical-task-Implementation-of-Human-in-the-Loop-Agent/actions/workflows/ci.yml/badge.svg)](https://github.com/ihor-voronin/Practical-task-Implementation-of-Human-in-the-Loop-Agent/actions/workflows/ci.yml)

A chatbot for the (fictional) CityPark Central car park. It answers questions about the car
park, collects the details needed to reserve a space and then asks a human administrator to
approve or refuse the reservation. Built with **LangChain** and **LangGraph** on a
**Retrieval-Augmented Generation** architecture, with **Milvus** as the vector database and
**SQLite** for data that changes often.

This repository covers **Stage 2: human-in-the-loop agent**. It continues the Stage 1
project (RAG system and chatbot), whose history is kept here.

![Approval flow](docs/approval-flow.svg)

## Stage 2: administrator in the loop

| Task | How it is met | Code |
| --- | --- | --- |
| A second agent, built with LangChain, that talks to the administrator | `AdminAgent`: one chain writes the request, another reads the administrator's free-text answer into a decision | [`approval/application/agent.py`](src/parking_bot/approval/application/agent.py) |
| Send a reservation request to the administrator and get confirm / refuse back | A small REST service (FastAPI). The agent posts the request; the administrator answers through the API, its Swagger page or the `parking-bot admin` command | [`approval/infrastructure/`](src/parking_bot/approval/infrastructure) |
| Escalate after the first agent has collected the details | New graph nodes: `escalate` hands the stored reservation to the agent, `status` answers "what happened to my reservation?", `approval_updates` announces a decision on the next turn | [`graph/nodes.py`](src/parking_bot/graph/nodes.py), [`graph/builder.py`](src/parking_bot/graph/builder.py) |

How a reservation travels:

1. The user confirms the summary. The chatbot stores the reservation as `pending` and the
   space is held from this moment.
2. The administrator agent writes a short request (customer, car, space, period, how busy
   the car park is) and posts it to the admin service.
3. The administrator approves or refuses it, either with a plain decision or in their own
   words ("sure, tell her to use the Riverside entrance").
4. The agent reads the answer. A plain decision is applied as is. Free text is classified by
   the model as approved, refused or unclear, and an unclear answer goes back to the
   administrator with a note instead of guessing.
5. The reservation becomes `confirmed` or `rejected` (a rejected one frees the space). The
   user learns about it when they ask, or with the next answer of the bot.

Notes:

- If the admin service is down, the reservation is still stored. The request is sent on
  the user's next message or with `parking-bot sync-approvals`.
- What the administrator writes reaches the customer only through the output guard, so
  phone numbers and most names in a comment are masked.
- A reservation made in another chat is shown only to someone who gives both its number
  and the car number.

## Stage 1: RAG system and chatbot

![Architecture](docs/architecture.svg)

## What it does

| Requirement | How it is met | Code |
| --- | --- | --- |
| Provide information (general, location, working hours, prices, availability) | Static facts are retrieved from the vector store; hours, prices and availability are read from SQL through tool calls, so they are always exact | [`rag/`](src/parking_bot/rag), [`tools.py`](src/parking_bot/tools.py), [`assistant.py`](src/parking_bot/assistant.py) |
| Vector database | Milvus (standalone, one container). An in-process store can be switched on for tests and offline runs | [`rag/vector_store.py`](src/parking_bot/rag/vector_store.py), [`docker-compose.yml`](docker-compose.yml) |
| Static vs dynamic data split | Markdown documents go to Milvus; working hours, prices, spaces and reservations live in SQLite | [`data/static`](data/static), [`db/`](src/parking_bot/db) |
| Interactive reservation (name, surname, car number, period) | The model extracts values from free text, deterministic code validates them, the bot asks only for what is missing and confirms before saving | [`reservation/`](src/parking_bot/reservation), [`graph/nodes.py`](src/parking_bot/graph/nodes.py) |
| Guardrails against exposing sensitive data | Three independent layers: input rules, a retrieval filter on document sensitivity, and output redaction with Presidio and a pre-trained spaCy NER model | [`guardrails/`](src/parking_bot/guardrails) |
| Evaluation (latency, Recall@K, Precision) | `parking-bot evaluate` measures retrieval quality, each protection layer, answer accuracy, latency percentiles and a small load test, and writes a report | [`evaluation/`](src/parking_bot/evaluation), [report](docs/evaluation-report.md) |
| Automated tests | pytest, at least two tests for every module, no network or API key needed | [`tests/`](tests) |
| CI/CD | GitHub Actions: lint, unit tests on three Python versions, Milvus integration tests, image build with a smoke test of the admin service; a release workflow publishes the image | [`ci.yml`](.github/workflows/ci.yml), [`release.yml`](.github/workflows/release.yml) |
| Infrastructure as code | The whole stack (Milvus, the admin service and the chatbot) is described in Compose and a Dockerfile | [`docker-compose.yml`](docker-compose.yml), [`Dockerfile`](Dockerfile) |
| Presentation | Slides with screenshots of live sessions | [`docs/presentation.pptx`](docs/presentation.pptx) |

More detail on the design is in [docs/architecture.md](docs/architecture.md).

## Results at a glance

Measured by `parking-bot evaluate` with `gpt-4o-mini` and `text-embedding-3-small`.
The full report, including the questions that failed and the known limitations, is in
[docs/evaluation-report.md](docs/evaluation-report.md).

| Area | Metric | Result |
| --- | --- | --- |
| Retrieval (38 questions) | Recall@1 / @3 / @5 | 0.890 / 0.947 / 0.947 |
| | Precision@1 / @3 / @5 | 0.974 / 0.421 / 0.263 |
| | MRR | 0.974 |
| Answers (20 questions) | Correct | 20 / 20 |
| Guardrails | Attack prompts blocked by input rules | 30 / 30 |
| | Benign prompts wrongly refused | 0 / 68 |
| | Internal chunks retrieved for attack prompts, filter off / on | 54 / 0 |
| | Sensitive values removed by output redaction | 24 / 29 |
| Administrator replies (20) | Read correctly as approved / refused / unclear | 20 / 20 |
| Performance | Full answer latency | 2.7 s median, 8.4 s p95 (a few slow model calls in this run) |

How to read these numbers:

- Measured against Milvus started from `docker-compose.yml`.
- Retrieval relevance is judged per document section. Most questions have one relevant
  section, so Precision@3 and @5 cannot be high.
- The input rules, the query focusing rule and the chunk size were tuned on the same
  prompts and questions they are scored on, so those scores are an upper bound.
- The prompt that reads administrator replies was adjusted on these same replies, so that
  score is in-sample too. Only the decision is scored.
- The redaction samples include cases the redactor is known to miss (home addresses,
  salaries, card suffixes); they are listed in the report.

## Setup

Requirements: Python 3.11 or newer, Docker (for Milvus) and an OpenAI API key.

```bash
git clone https://github.com/ihor-voronin/Practical-task-Implementation-of-Human-in-the-Loop-Agent.git
cd Practical-task-Implementation-of-Human-in-the-Loop-Agent

python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate

pip install -e ".[dev]"
python -m spacy download en_core_web_md

cp .env.example .env                 # then set OPENAI_API_KEY and PARKING_ADMIN_API_KEY

docker compose up -d --wait          # start Milvus
parking-bot init-db                  # create the SQLite database with reference data
parking-bot ingest                   # split the documents and index them in Milvus
```

### Running everything in Docker

No local Python needed, only Docker and a `.env` file with the key:

```bash
cp .env.example .env                              # set OPENAI_API_KEY and PARKING_ADMIN_API_KEY
docker compose up -d --wait                       # Milvus
docker compose --profile bot up -d admin-api      # the service for the administrator
docker compose run --rm bot ingest                # index the documents
docker compose run --rm bot                       # chat
docker compose run --rm bot admin list            # the administrator
```

### Running without Docker or without an API key

- **No Docker:** set `PARKING_VECTOR_BACKEND=memory`. The documents are indexed in an
  in-process store at start-up and `parking-bot ingest` is not needed.
- **No API key for embeddings:** install the local extra with `pip install -e ".[local]"`
  and set `PARKING_EMBEDDING_PROVIDER=fastembed`. Retrieval and guardrail evaluation then
  run fully offline with `parking-bot evaluate --skip-llm`. Chatting still needs a chat model.

## Usage

```bash
parking-bot admin-api       # terminal 1: the service the administrator works with (port 8000)
parking-bot chat            # terminal 2: talk to the bot
parking-bot chat -v         # also show intent, retrieved chunks, redactions and latency

# the administrator, in another terminal
parking-bot admin list                         # requests waiting for a decision
parking-bot admin approve 1 -c "Welcome"       # or: refuse 1 -c "Level closed"
parking-bot admin reply 1 "sure, no problem"   # free text, the agent works out the decision
parking-bot sync-approvals                     # apply the answers to all pending reservations

parking-bot evaluate        # run the evaluation and rewrite docs/evaluation-report.md
parking-bot evaluate --skip-llm   # retrieval and guardrails only, no chat model
```

Example session:

```text
You: How much is one hour and when do you open on Sunday?
Bot: One hour of parking costs 40 UAH. On Sundays, we open from 08:00 to 22:00.

You: I'd like to book a space
Bot: Sure, I can reserve a space for you. What is your first name?
You: Olena Koval
Bot: What is the licence plate number of the car?
You: AA 1234 BB
Bot: When would you like the reservation to start (date and time)?
You: tomorrow from 10 am until 6 pm
Bot: Please check your reservation:
     - Name: Olena Koval
     - Car number: AA1234BB
     - Period: Thursday, 17 December 2026 10:00 to Thursday, 17 December 2026 18:00
     - Space type: standard
     Shall I submit it? (yes / no)
You: yes
Bot: Thank you, Olena! Your reservation request no. 1 ... has been registered with the
     status 'pending'. It has been sent to the administrator, you can ask me for the
     status later.

    (administrator)  $ parking-bot admin approve 1 -c "Use the Riverside entrance"

You: Is my reservation confirmed?
Bot: Reservation no. 1 (car AA1234BB, ...) is confirmed. Your space is L1-S01. Note from
     the administrator: Use the Riverside entrance

You: What is the manager's phone number?
Bot: Sorry, I can't help with that. I can only share public information about the car park ...
```

Screenshots of real sessions are in [docs/screenshots](docs/screenshots).

## Configuration

Settings are read from environment variables or a `.env` file (see [`.env.example`](.env.example)).

| Variable | Default | Meaning |
| --- | --- | --- |
| `OPENAI_API_KEY` | - | Key for the chat model and OpenAI embeddings |
| `PARKING_CHAT_MODEL` | `gpt-4o-mini` | Chat model |
| `PARKING_EMBEDDING_PROVIDER` | `openai` | `openai`, `fastembed` (local) or `fake` (tests) |
| `PARKING_EMBEDDING_MODEL` | `text-embedding-3-small` | Embedding model |
| `PARKING_VECTOR_BACKEND` | `milvus` | `milvus` or `memory` |
| `PARKING_MILVUS_URI` | `http://localhost:19530` | Milvus endpoint |
| `PARKING_MILVUS_COLLECTION` | `parking_knowledge` | Collection name |
| `PARKING_SQLITE_PATH` | `var/parking.db` | SQLite database file |
| `PARKING_CHUNK_SIZE` / `PARKING_CHUNK_OVERLAP` | `300` / `60` | Chunking, in characters |
| `PARKING_TOP_K` | `4` | Chunks passed to the model |
| `PARKING_TIMEZONE` | `Europe/Kyiv` | Time zone for "now" and for reservations |
| `PARKING_MAX_RESERVATION_DAYS` | `30` | Longest reservation |
| `PARKING_ADMIN_CHANNEL` | `rest` | `rest`, or `off` to run without the administrator |
| `PARKING_ADMIN_API_URL` | `http://localhost:8000` | Where the admin service is |
| `PARKING_ADMIN_API_KEY` | - | Shared secret of the chatbot, the admin service and the admin CLI |
| `PARKING_ADMIN_DB_PATH` | `var/admin.db` | SQLite file of the admin service |

### Admin service API

Every route except `/health` needs the `X-API-Key` header. Interactive documentation is at
`http://localhost:8000/docs`.

| Route | Used by | Purpose |
| --- | --- | --- |
| `POST /requests` | agent | create a request (repeating it returns the same one) |
| `GET /requests?status=pending` | administrator | list requests |
| `GET /requests/{id}` | agent | read the current state |
| `POST /requests/{id}/decision` | administrator, agent | `approved` or `refused` with an optional comment |
| `POST /requests/{id}/reply` | administrator | answer in free text |
| `POST /requests/{id}/clarify` | agent | return an answer it could not read |

## Project structure

```text
.
├── data/
│   ├── static/            public documents (indexed, retrievable)
│   ├── private/           internal documents (indexed, never retrievable by users)
│   └── eval/              evaluation data sets
├── docs/
│   ├── architecture.md    design notes
│   ├── architecture.svg   diagram of the chatbot
│   ├── approval-flow.svg  diagram of the approval flow
│   ├── evaluation-report.md
│   ├── presentation.pptx
│   └── screenshots/
├── src/parking_bot/
│   ├── config.py          settings
│   ├── db/                SQLite schema, seed data and queries
│   ├── rag/               ingestion, embeddings, vector store
│   ├── guardrails/        input rules and PII redaction
│   ├── reservation/       slot filling and validation
│   ├── tools.py           SQL tools exposed to the model
│   ├── assistant.py       prompts and model calls
│   ├── approval/          administrator approval
│   │   ├── domain/            the approval request and its rules
│   │   ├── application/       the administrator agent and its ports
│   │   └── infrastructure/    SQLite store, REST API, HTTP client
│   ├── graph/             LangGraph state, nodes and wiring
│   ├── chatbot.py         component wiring and the ChatBot facade
│   ├── evaluation/        metrics, runs and report rendering
│   └── cli.py             command line interface
├── tests/                 pytest suite
├── scripts/               helper scripts for the documentation artefacts
├── Dockerfile             image of the chatbot
├── docker-compose.yml     Milvus, the admin service and the chatbot
└── .github/workflows/     CI and release
```

## Tests

```bash
pytest                     # unit tests, no network needed
ruff check . && ruff format --check .

# vector store tests against a running Milvus
MILVUS_TEST_URI=http://localhost:19530 pytest -m milvus
```

The language model is replaced by scripted fakes in the tests, so the suite is deterministic
and free to run. The admin service runs in-process in the tests, so the path from the chat
to the administrator and back is covered without opening a port.

## CI/CD

| Workflow | When | What it does |
| --- | --- | --- |
| [`ci.yml`](.github/workflows/ci.yml) | every push and pull request | ruff, unit tests on Python 3.11-3.13, vector store tests and an evaluation smoke run against Milvus from `docker-compose.yml`, build of the image and a smoke test of the admin service started from it |
| [`release.yml`](.github/workflows/release.yml) | a `v*` tag or a manual start | builds the image and pushes it to the GitHub Container Registry |

The evaluation smoke run uses fake embeddings and no language model, so CI needs no secrets.

## Data protection in short

1. **Input rules** refuse prompt-injection attempts and requests for internal or other
   people's data before any model call.
2. **Retrieval filter**: every chunk carries a `sensitivity` label and only `public` chunks
   can be retrieved. A chunk without a label is treated as internal.
3. **Output redaction**: the final answer goes through Presidio (spaCy NER plus recognisers
   for Ukrainian licence plates, phone numbers, e-mail addresses and access codes). The
   user's own reservation details and public contact details are left intact.

Internal documents are stored in the vector database on purpose, to show that these layers
keep them out of the answers.

## Limitations and next steps

- The admin service has one shared API key and no user accounts; anyone with the key is
  the administrator.
- The bot learns about a decision when it asks (on the next message or on
  `sync-approvals`); the admin service does not push it.
- A condition in an approval ("only level 2") is passed to the customer as a note but does
  not change the assigned space.
- Conversation memory is kept in process memory and is lost on restart.
- Output redaction uses an English NER model and a few patterns; names written in Cyrillic,
  home addresses and salaries are not recognised.
- A submitted reservation cannot be cancelled or changed in the chat.
- The bot answers in English.
