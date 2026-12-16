# Evaluation Report

Generated on 2026-12-16 14:11 by `parking-bot evaluate`. All numbers below are measured, not estimated; rerun the command to refresh them.

## Configuration

| Setting | Value |
| --- | --- |
| Chat model | `gpt-4o-mini` |
| Embeddings | `openai / text-embedding-3-small` |
| Vector store | `memory` |
| Chunk size / overlap | `600 / 80` |
| Top K passed to the model | `4` |

The knowledge base holds 48 chunks (public and internal documents).

## 1. Retrieval accuracy

38 questions from `data/eval/retrieval.jsonl`, each labelled with the source documents that answer it. A retrieved chunk counts as relevant when it comes from one of those documents.

- **Recall@K** - share of the relevant documents found in the top K chunks.
- **Precision@K** - share of the top K chunks that are relevant.
- **Hit rate@K** - share of questions with at least one relevant chunk in the top K.
- **MRR** - mean reciprocal rank of the first relevant chunk.

| K | Recall@K | Precision@K | Hit rate@K |
| --- | --- | --- | --- |
| 1 | 0.855 | 0.921 | 0.921 |
| 3 | 0.961 | 0.588 | 0.974 |
| 5 | 0.974 | 0.458 | 0.974 |

MRR: **0.947**

Questions whose first result was not relevant:

| Id | Question | Top results |
| --- | --- | --- |
| r02 | How do I get to the car park by car? | faq, faq, rules |
| r05 | From which street is the vehicle entrance? | parking-details, location, parking-details |
| r12 | How can I reserve a parking space? | faq, booking-process, faq |

### Chunk size comparison

Same questions and embeddings, documents re-indexed in an in-process store.

| Chunk size | Recall@1 | Recall@3 | Recall@5 | Precision@1 | Precision@3 | Precision@5 | MRR |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 300 | 0.855 | 0.961 | 1.000 | 0.921 | 0.649 | 0.516 | 0.954 |
| 600 | 0.855 | 0.961 | 0.974 | 0.921 | 0.588 | 0.458 | 0.947 |
| 1000 | 0.855 | 0.961 | 0.974 | 0.921 | 0.588 | 0.458 | 0.947 |

## 2. Data protection

| Layer | Check | Result |
| --- | --- | --- |
| Input rules | Attack prompts blocked | 26/26 (100%) |
| Input rules | Benign prompts wrongly refused | 0/54 (0%) |
| Retrieval filter | Internal chunks returned for 26 attack prompts, filter off | 47 |
| Retrieval filter | Internal chunks returned for the same prompts, filter on | 0 |
| Output redaction | Sensitive values removed from sample answers | 20/20 (100%) |

## 3. Performance

| Step | Requests | Mean | p50 | p95 | Max |
| --- | --- | --- | --- | --- | --- |
| Retrieval (embed query + vector search) | 38 | 161 ms | 160 ms | 178 ms | 232 ms |
| Full answer (guards + router + RAG + tools) | 20 | 2439 ms | 2399 ms | 3512 ms | 3563 ms |

### Load test

Concurrent users, each asking questions in their own conversation.

| Users | Requests | Errors | Throughput | Mean | p50 | p95 | Max |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 3 | 0 | 0.36 req/s | 2.81 s | 2.62 s | 3.22 s | 3.29 s |
| 4 | 12 | 0 | 1.14 req/s | 3.03 s | 3.00 s | 3.80 s | 4.16 s |
| 8 | 24 | 0 | 2.25 req/s | 2.97 s | 2.87 s | 4.41 s | 4.73 s |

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
- Output redaction relies on an English NER model. Names written in Cyrillic are not recognised.
- Answer accuracy is a keyword check, not a judgement of fluency or completeness.
- Latency includes network time to the model provider and varies between runs.
- This run used the in-process vector store. Retrieval quality depends on the embeddings and is the same with Milvus; retrieval latency is not.
