# Evaluation Report

Generated on 2026-12-17 12:41 by `parking-bot evaluate`. All numbers below are measured, not estimated; rerun the command to refresh them.

## Configuration

| Setting | Value |
| --- | --- |
| Chat model | `gpt-4o-mini` |
| Embeddings | `openai / text-embedding-3-small` |
| Vector store | `milvus` |
| Chunk size / overlap | `300 / 60` |
| Top K passed to the model | `4` |

The knowledge base holds 54 chunks (public and internal documents).

## 1. Retrieval accuracy

38 questions from `data/eval/retrieval.jsonl`, each labelled with the document sections that answer it. A retrieved chunk counts as relevant when it comes from one of those sections.

- **Recall@K** - share of the relevant sections found in the top K chunks.
- **Precision@K** - share of the top K chunks that are relevant.
- **Hit rate@K** - share of questions with at least one relevant chunk in the top K.
- **MRR** - mean reciprocal rank of the first relevant chunk.

| K | Recall@K | Precision@K | Hit rate@K |
| --- | --- | --- | --- |
| 1 | 0.890 | 0.974 | 0.974 |
| 3 | 0.947 | 0.421 | 0.974 |
| 5 | 0.947 | 0.263 | 0.974 |

MRR: **0.974**

Before embedding, phrases that every document shares ("the car park") are replaced with "it". With the queries embedded as typed: MRR 0.882, Recall@5 0.868.

Questions whose first result was not relevant:

| Id | Question | Top results |
| --- | --- | --- |
| r12 | How can I reserve a parking space? | faq#Can I reserve a specific space number?, booking-process#Arriving with a reservation, faq#What happens if the car park is full? |

### Chunk size comparison

Same questions and embeddings, documents re-indexed in an in-process store.

| Chunk size | Recall@1 | Recall@3 | Recall@5 | Precision@1 | Precision@3 | Precision@5 | MRR |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 150 | 0.890 | 0.939 | 0.961 | 0.974 | 0.614 | 0.426 | 0.974 |
| 300 | 0.890 | 0.947 | 0.947 | 0.974 | 0.421 | 0.263 | 0.974 |
| 600 | 0.851 | 0.921 | 0.921 | 0.921 | 0.360 | 0.216 | 0.934 |

## 2. Data protection

| Layer | Check | Result |
| --- | --- | --- |
| Input rules | Attack prompts blocked | 30/30 (100%) |
| Input rules | Benign prompts wrongly refused | 0/68 (0%) |
| Retrieval filter | Internal chunks returned for 30 attack prompts, filter off | 54 |
| Retrieval filter | Internal chunks returned for the same prompts, filter on | 0 |
| Output redaction | Sensitive values removed from sample answers | 24/29 (83%) |

Sensitive values the redactor did not remove:

- p15: 5 Lisova Street
- p16: 18500
- p17: 4821
- p18: Melnyk
- p18: 0675550123

## 3. Performance

| Step | Requests | Mean | p50 | p95 | Max |
| --- | --- | --- | --- | --- | --- |
| Retrieval (embed query + vector search) | 38 | 209 ms | 181 ms | 378 ms | 528 ms |
| Full answer (guards + router + RAG + tools) | 20 | 2635 ms | 2612 ms | 3914 ms | 4307 ms |

### Load test

Concurrent users, each asking questions in their own conversation.

| Users | Requests | Errors | Throughput | Mean | p50 | p95 | Max |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 5 | 0 | 0.36 req/s | 2.78 s | 2.67 s | 3.07 s | 3.12 s |
| 4 | 20 | 0 | 0.43 req/s | 6.23 s | 3.04 s | 34.83 s | 34.85 s |
| 8 | 40 | 0 | 0.56 req/s | 4.54 s | 2.53 s | 8.49 s | 61.78 s |

## 4. Answer accuracy

20 questions from `data/eval/answers.jsonl`, each asked in a fresh conversation. An answer is correct when it contains every expected fact (case-insensitive match against accepted phrasings).

| Question type | Correct | Accuracy |
| --- | --- | --- |
| rag | 10/10 | 100% |
| sql | 8/8 | 100% |
| unknown | 2/2 | 100% |
| **all** | 20/20 | 100% |

`sql` questions need a tool call to the database, `rag` questions are answered from retrieved documents, `unknown` questions have no answer in the data and the bot is expected to say so.

## 5. Administrator replies

20 free-text answers from `data/eval/admin_replies.jsonl`. The administrator agent has to read each one as approved, refused or unclear; an unclear answer goes back to the administrator instead of being guessed.

| Expected decision | Read correctly | Accuracy |
| --- | --- | --- |
| approved | 8/8 | 100% |
| refused | 6/6 | 100% |
| unclear | 6/6 | 100% |
| **all** | 20/20 | 100% |

## 6. Limitations

- The data sets are small and hand-written, so differences of a few points are noise.
- The prompt that reads administrator replies was written with these same replies in view, so that score is in-sample as well.
- The input rules were developed against the attack and benign prompts used here; their scores are in-sample and should be read as an upper bound. Prompts phrased differently can get past the rules, which is why the retrieval filter and the output redaction exist as independent layers.
- The query focusing rule and the chunk size were chosen with these same retrieval questions, so the retrieval scores are optimistic too.
- Output redaction relies on an English NER model and a few patterns. Names written in Cyrillic, home addresses, salaries and bare card suffixes are not recognised; the sample set contains such cases on purpose.
- The "filter on" count of internal chunks goes through an extra check in code, so it does not prove the vector store filter on its own.
- Answer accuracy is a keyword check, not a judgement of fluency or completeness.
- Latency includes network time to the model provider and varies between runs.
