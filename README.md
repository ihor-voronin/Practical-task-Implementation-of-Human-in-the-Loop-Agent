# Parking Reservation Chatbot

[![CI](https://github.com/ihor-voronin/Practical-task-RAG-System-and-Chatbot/actions/workflows/ci.yml/badge.svg)](https://github.com/ihor-voronin/Practical-task-RAG-System-and-Chatbot/actions/workflows/ci.yml)

A chatbot for the (fictional) CityPark Central car park. It answers questions about the car
park and collects the details needed to reserve a space. Built with **LangChain** and
**LangGraph** on a **Retrieval-Augmented Generation** architecture, with **Milvus** as the
vector database and **SQLite** for data that changes often.

This repository covers **Stage 1: RAG system and chatbot**.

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
| CI/CD | GitHub Actions: lint, unit tests on three Python versions, Milvus integration tests, image build; a release workflow publishes the image | [`ci.yml`](.github/workflows/ci.yml), [`release.yml`](.github/workflows/release.yml) |
| Infrastructure as code | The whole stack (Milvus and the chatbot) is described in Compose and a Dockerfile | [`docker-compose.yml`](docker-compose.yml), [`Dockerfile`](Dockerfile) |
| Presentation | 13 slides with screenshots of live sessions | [`docs/presentation.pptx`](docs/presentation.pptx) |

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
| Performance | Full answer latency | 2.3 s median, 3.6 s p95 |

How to read these numbers:

- Measured against Milvus started from `docker-compose.yml`.
- Retrieval relevance is judged per document section. Most questions have one relevant
  section, so Precision@3 and @5 cannot be high.
- The input rules, the query focusing rule and the chunk size were tuned on the same
  prompts and questions they are scored on, so those scores are an upper bound.
- The redaction samples include cases the redactor is known to miss (home addresses,
  salaries, card suffixes); they are listed in the report.

## Setup

Requirements: Python 3.11 or newer, Docker (for Milvus) and an OpenAI API key.

```bash
git clone https://github.com/ihor-voronin/Practical-task-RAG-System-and-Chatbot.git
cd Practical-task-RAG-System-and-Chatbot

python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate

pip install -e ".[dev]"
python -m spacy download en_core_web_md

cp .env.example .env                 # then put your OPENAI_API_KEY into .env

docker compose up -d --wait          # start Milvus
parking-bot init-db                  # create the SQLite database with reference data
parking-bot ingest                   # split the documents and index them in Milvus
```

### Running everything in Docker

No local Python needed, only Docker and a `.env` file with the key:

```bash
cp .env.example .env                              # put your OPENAI_API_KEY into .env
docker compose up -d --wait                       # Milvus
docker compose run --rm bot ingest                # index the documents
docker compose run --rm bot                       # chat
```

### Running without Docker or without an API key

- **No Docker:** set `PARKING_VECTOR_BACKEND=memory`. The documents are indexed in an
  in-process store at start-up and `parking-bot ingest` is not needed.
- **No API key for embeddings:** install the local extra with `pip install -e ".[local]"`
  and set `PARKING_EMBEDDING_PROVIDER=fastembed`. Retrieval and guardrail evaluation then
  run fully offline with `parking-bot evaluate --skip-llm`. Chatting still needs a chat model.

## Usage

```bash
parking-bot chat            # talk to the bot
parking-bot chat -v         # also show intent, retrieved chunks, redactions and latency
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
     status 'pending'. The administrator will review it shortly.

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

## Project structure

```text
.
├── data/
│   ├── static/            public documents (indexed, retrievable)
│   ├── private/           internal documents (indexed, never retrievable by users)
│   └── eval/              evaluation data sets
├── docs/
│   ├── architecture.md    design notes
│   ├── architecture.svg   diagram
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
│   ├── graph/             LangGraph state, nodes and wiring
│   ├── chatbot.py         component wiring and the ChatBot facade
│   ├── evaluation/        metrics, runs and report rendering
│   └── cli.py             command line interface
├── tests/                 pytest suite
├── scripts/               helper scripts for the documentation artefacts
├── Dockerfile             image of the chatbot
├── docker-compose.yml     Milvus standalone and the chatbot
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
and free to run.

## CI/CD

| Workflow | When | What it does |
| --- | --- | --- |
| [`ci.yml`](.github/workflows/ci.yml) | every push and pull request | ruff, unit tests on Python 3.11-3.13, vector store tests and an evaluation smoke run against Milvus from `docker-compose.yml`, build of the chatbot image |
| [`release.yml`](.github/workflows/release.yml) | a `v*` tag or a manual start | builds the image and pushes it to `ghcr.io/ihor-voronin/practical-task-rag-system-and-chatbot` |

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

- Reservations are stored with the status `pending`; approval by an administrator is the
  subject of Stage 2.
- Conversation memory is kept in process memory and is lost on restart.
- Output redaction uses an English NER model and a few patterns; names written in Cyrillic,
  home addresses and salaries are not recognised.
- A submitted reservation cannot be cancelled or changed in the chat.
- The bot answers in English.
