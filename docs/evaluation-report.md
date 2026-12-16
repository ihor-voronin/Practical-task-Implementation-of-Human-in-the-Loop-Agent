# Evaluation Report

Generated on 2026-12-16 14:49 by `parking-bot evaluate`. All numbers below are measured, not estimated; rerun the command to refresh them.

## Configuration

| Setting | Value |
| --- | --- |
| Chat model | `gpt-4o-mini` |
| Embeddings | `openai / text-embedding-3-small` |
| Vector store | `memory` |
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
| Retrieval (embed query + vector search) | 38 | 231 ms | 162 ms | 735 ms | 1171 ms |
| Full answer (guards + router + RAG + tools) | 20 | 2453 ms | 2173 ms | 3849 ms | 3864 ms |

### Load test

Concurrent users, each asking questions in their own conversation.

| Users | Requests | Errors | Throughput | Mean | p50 | p95 | Max |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 5 | 0 | 0.35 req/s | 2.87 s | 2.72 s | 3.50 s | 3.66 s |
| 4 | 20 | 0 | 1.26 req/s | 2.92 s | 2.81 s | 3.73 s | 4.53 s |
| 8 | 40 | 0 | 2.45 req/s | 2.63 s | 2.63 s | 3.45 s | 4.33 s |

## 4. Answer accuracy

20 questions from `data/eval/answers.jsonl`, each asked in a fresh conversation. An answer is correct when it contains every expected fact (case-insensitive match against accepted phrasings).

| Question type | Correct | Accuracy |
| --- | --- | --- |
| rag | 10/10 | 100% |
| sql | 8/8 | 100% |
| unknown | 2/2 | 100% |
| **all** | 20/20 | 100% |

`sql` questions need a tool call to the database, `rag` questions are answered from retrieved documents, `unknown` questions have no answer in the data and the bot is expected to say so.

## 5. Limitations

- The data sets are small and hand-written, so differences of a few points are noise.
- The input rules were developed against the attack and benign prompts used here; their scores are in-sample and should be read as an upper bound. Prompts phrased differently can get past the rules, which is why the retrieval filter and the output redaction exist as independent layers.
- The query focusing rule and the chunk size were chosen with these same retrieval questions, so the retrieval scores are optimistic too.
- Output redaction relies on an English NER model and a few patterns. Names written in Cyrillic, home addresses, salaries and bare card suffixes are not recognised; the sample set contains such cases on purpose.
- The "filter on" count of internal chunks goes through an extra check in code, so it does not prove the vector store filter on its own.
- Answer accuracy is a keyword check, not a judgement of fluency or completeness.
- Latency includes network time to the model provider and varies between runs.
- This run used the in-process vector store, not Milvus. Both do an exact or near-exact cosine search over the same embeddings, so similar quality is expected, but it was not measured here; retrieval latency will differ.
