# Architecture

![Architecture](architecture.svg)

## Goals

- Answer questions about the car park from its own documents, not from the model's memory.
- Give exact answers for facts that change (hours, prices, free spaces).
- Collect a reservation in a natural conversation without ever storing an unchecked value.
- Never expose internal documents or personal data, even though they sit in the same
  vector database.

## Data

| Kind | Examples | Storage | Why |
| --- | --- | --- | --- |
| Static | general information, location, parking details, booking process, rules, FAQ | Milvus | free text, matched by meaning |
| Dynamic | working hours, prices, spaces, availability, reservations | SQLite | changes often, must be exact, needs transactions |
| Internal | staff directory, subscriber list, security procedures | Milvus, labelled `private` | present to prove the guardrails work |

Documents are split by markdown section, then by size (300 characters, 60 overlap). Each
chunk is prefixed with its document title and section heading and gets a stable id such as
`location#0`.

## Workflow

The conversation is a LangGraph `StateGraph`. One user message is one run of the graph;
the checkpointer keeps the message history and the reservation draft per conversation.

```mermaid
flowchart LR
    START([message]) --> input_guard
    input_guard -- allowed --> router
    input_guard -- blocked --> output_guard
    router --> info
    router --> reservation
    router --> smalltalk
    router --> off_topic
    info --> output_guard
    reservation --> output_guard
    smalltalk --> output_guard
    off_topic --> output_guard
    output_guard --> END([reply])
```

| Node | Responsibility |
| --- | --- |
| `input_guard` | Regex rules for prompt injection and for requests for internal or personal data. A blocked message gets a fixed refusal, never reaches a model and is not kept in the conversation history. |
| `router` | The model classifies the message as `info`, `reservation`, `smalltalk` or `off_topic`. While a reservation is in progress only a clear question leaves the reservation branch. |
| `info` | Retrieves the top K public chunks and asks the model to answer from them. The model can call three SQL tools: `get_working_hours`, `get_prices`, `check_availability`. |
| `reservation` | Slot filling: extract values, validate, ask for the next missing field, summarise, confirm, save. |
| `smalltalk`, `off_topic` | Fixed replies, no model call. |
| `output_guard` | Redacts personal data from the reply and appends it to the history. |

## Reservation flow

1. The model extracts candidate values from the message into a typed schema
   (`ReservationExtraction`). It is told the current date so "tomorrow at 10" becomes a
   timestamp, and which field the bot has just asked for.
2. Deterministic code validates every value: name characters and length, plate format,
   start in the future, end after start, at most 30 days, arrival and departure within
   opening hours taken from the database. A rejected value is dropped and explained.
3. The bot asks for the first missing field. When everything is present it checks
   availability and shows a summary.
4. On "yes" the reservation is inserted with status `pending`. Finding a free space and
   inserting the row happen in one `BEGIN IMMEDIATE` transaction, so two people cannot be
   given the same space.

A question asked in the middle ("what's the daily price?") is answered and the bot returns
to the pending field; nothing collected so far is lost.

## Data protection

Three layers, each effective on its own:

1. **Input rules** - cheap, deterministic, run before any model call.
2. **Retrieval filter** - the vector search carries the expression
   `sensitivity == "public"`, and the result is filtered again in code. Internal chunks
   therefore never enter the model's context, which is the strongest guarantee: the model
   cannot leak what it has not seen.
3. **Output redaction** - Presidio with the pre-trained `en_core_web_md` spaCy model for
   person names, plus pattern recognisers for Ukrainian licence plates, phone numbers,
   e-mail addresses, card numbers and access codes. Two allow-lists prevent over-masking:
   text that appears in the public documents (the help line, street names) and the current
   user's own reservation details.

The system prompt also instructs the model not to disclose personal or internal data, but
nothing relies on that instruction.

## Evaluation

`parking-bot evaluate` runs against the configured stack and writes
[evaluation-report.md](evaluation-report.md):

- retrieval: Recall@K, Precision@K, hit rate@K and MRR on 38 labelled questions, plus a
  chunk-size comparison;
- data protection: block rate and false-positive rate of the input rules, internal chunks
  retrieved with and without the filter, share of sensitive values redacted;
- answers: 20 questions checked for the expected facts, split into SQL-backed,
  document-backed and unanswerable;
- performance: latency percentiles for retrieval and for a full answer, and a load test
  with 1, 4 and 8 concurrent users.

## Design decisions

- **Model calls behind one interface** (`Assistant`). The graph depends on three methods,
  which makes it testable with a scripted fake and keeps all prompts in one file.
- **Validation outside the model.** The model proposes, code decides.
- **Tools for dynamic facts.** Prices and hours are not in the documents at all, so the
  model has no stale copy to quote.
- **Query focusing.** Every document is about the car park, so phrases like "of the car
  park" are replaced with "it" before embedding, so they stop pulling the query towards
  every chunk that repeats them. The report shows the MRR with and without it.
- **Closed by default.** A chunk without a sensitivity label is treated as internal.
