# Eval report: seed (library)

| Field | Value |
|---|---|
| dataset_sha256 | defc39c95347a31b3b2612862731e49b52ab59b6251aa5ac8b2ecacdf2926d3b |
| date | 2026-11-07T06:05:36.185776+00:00 |
| db_prefix | archive_dev |
| embedder_id | sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2@faf4aa4225822f3bc6376869cb1164e8e3feedd0:384 |
| events | 111 |
| extractor | structured (fallback fake-rules@1) |
| git_sha | 44485b7-dirty |
| latency | median of 3 replays |
| suite | seed |
| target | library |

## Metrics

| Metric | Value |
|---|---|
| recall@5 | 0.840 |
| recall@10 | 0.933 |
| mrr | 0.700 |
| stale_rate | 0 |
| isolation_violations | 0 |
| abstention_precision | 0 |
| p50_ms | 11.7 |
| p95_ms | 20.1 |

## Per category

| Category | n | recall@5 | recall@10 | mrr | stale_rate | isolation_violations |
|---|---|---|---|---|---|---|
| abstention | 15 | n/a | n/a | n/a | n/a | 0 |
| cross_lingual | 15 | 0.533 | 0.867 | 0.357 | 0 | 0 |
| knowledge_update | 15 | 0.867 | 0.933 | 0.841 | 0 | 0 |
| multi_hop | 15 | 0.933 | 0.933 | 0.458 | 0 | 0 |
| single_hop | 15 | 1 | 1 | 1 | 0 | 0 |
| task_isolation | 15 | n/a | n/a | n/a | n/a | 0 |
| temporal | 15 | 0.867 | 0.933 | 0.844 | 0 | 0 |

## 10 worst queries

| id | category | query | rr | stale | top why |
|---|---|---|---|---|---|
| mh14 | multi_hop | Gök Gözlem Şenliği yarışmasına katılan takımı kim yönetiyor? | 0.00 | None | `{"vector_rank": 2.0, "fulltext_rank": 1.0, "graph_rank": 1.0, "rrf": 0.0489, "importance_mult": 1.25, "decay": 1.0, "confidence": 0.8, "feedback": 1.0, "score": 0.0489}` |
| tm2 | temporal | Deniz şu an nerede çalışıyor? | 0.00 | False | `{"vector_rank": 1.0, "fulltext_rank": 1.0, "graph_rank": 1.0, "rrf": 0.0492, "importance_mult": 1.25, "decay": 1.0, "confidence": 0.8, "feedback": 1.0, "score": 0.0492}` |
| ku2 | knowledge_update | Deniz şu an nerede çalışıyor? | 0.00 | False | `{"vector_rank": 2.0, "fulltext_rank": 1.0, "graph_rank": 1.0, "rrf": 0.0489, "importance_mult": 1.25, "decay": 1.0, "confidence": 0.8, "feedback": 1.0, "score": 0.0489}` |
| cl10 | cross_lingual | Which operating system does Deniz run? | 0.00 | None | `{"vector_rank": 8.0, "fulltext_rank": 1.0, "graph_rank": 1.0, "rrf": 0.0475, "importance_mult": 1.25, "decay": 1.0, "confidence": 0.8, "feedback": 1.0, "score": 0.0475}` |
| cl15 | cross_lingual | Which musician does Deniz listen to most? | 0.00 | None | `{"vector_rank": 8.0, "fulltext_rank": 2.0, "graph_rank": 2.0, "rrf": 0.047, "importance_mult": 1.25, "decay": 1.0, "confidence": 0.82, "feedback": 1.0, "score": 0.0481}` |
| ku3 | knowledge_update | What is Deniz's job title? | 0.11 | False | `{"vector_rank": 2.0, "fulltext_rank": 1.0, "graph_rank": 1.0, "rrf": 0.0489, "importance_mult": 1.25, "decay": 1.0, "confidence": 0.8, "feedback": 1.0, "score": 0.0489}` |
| cl12 | cross_lingual | What is the name of Deniz's cat? | 0.12 | None | `{"vector_rank": 3.0, "fulltext_rank": 3.0, "graph_rank": 3.0, "rrf": 0.0476, "importance_mult": 1.25, "decay": 1.0, "confidence": 0.8, "feedback": 1.0, "score": 0.0476}` |
| cl13 | cross_lingual | Who is Deniz's high school friend? | 0.14 | None | `{"vector_rank": 6.0, "fulltext_rank": 1.0, "graph_rank": 1.0, "rrf": 0.0479, "importance_mult": 1.25, "decay": 1.0, "confidence": 0.8, "feedback": 1.0, "score": 0.0479}` |
| tm3 | temporal | What is Deniz's job title? | 0.17 | False | `{"vector_rank": 2.0, "fulltext_rank": 1.0, "graph_rank": 1.0, "rrf": 0.0489, "importance_mult": 1.25, "decay": 1.0, "confidence": 0.8, "feedback": 1.0, "score": 0.0489}` |
| cl1 | cross_lingual | Deniz'in dizüstü bilgisayarı hangisi? | 0.17 | None | `{"vector_rank": 6.0, "fulltext_rank": 1.0, "graph_rank": 1.0, "rrf": 0.0479, "importance_mult": 1.25, "decay": 1.0, "confidence": 0.8, "feedback": 1.0, "score": 0.0479}` |

## Gate

FAIL
- p95_ms rose 8.8 -> 20.1 (> 25%)

```json
{
  "by_category": {
    "abstention": {
      "abstention_precision": 0.0,
      "isolation_violations": 0.0,
      "mrr": 0.0,
      "p50_ms": 10.453969000081997,
      "p95_ms": 16.616767200048344,
      "questions": 15.0,
      "recall@10": 0.0,
      "recall@5": 0.0,
      "stale_rate": 0.0
    },
    "cross_lingual": {
      "abstention_precision": 0.0,
      "isolation_violations": 0.0,
      "mrr": 0.35674603174603176,
      "p50_ms": 10.99194600010378,
      "p95_ms": 16.837887600286194,
      "questions": 15.0,
      "recall@10": 0.8666666666666667,
      "recall@5": 0.5333333333333333,
      "stale_rate": 0.0
    },
    "knowledge_update": {
      "abstention_precision": 0.0,
      "isolation_violations": 0.0,
      "mrr": 0.8407407407407407,
      "p50_ms": 11.208836000150768,
      "p95_ms": 17.501173200435005,
      "questions": 15.0,
      "recall@10": 0.9333333333333333,
      "recall@5": 0.8666666666666667,
      "stale_rate": 0.0
    },
    "multi_hop": {
      "abstention_precision": 0.0,
      "isolation_violations": 0.0,
      "mrr": 0.45777777777777773,
      "p50_ms": 11.93934699995225,
      "p95_ms": 19.19087500000387,
      "questions": 15.0,
      "recall@10": 0.9333333333333333,
      "recall@5": 0.9333333333333333,
      "stale_rate": 0.0
    },
    "single_hop": {
      "abstention_precision": 0.0,
      "isolation_violations": 0.0,
      "mrr": 1.0,
      "p50_ms": 16.915941000206658,
      "p95_ms": 51.67145639998125,
      "questions": 15.0,
      "recall@10": 1.0,
      "recall@5": 1.0,
      "stale_rate": 0.0
    },
    "task_isolation": {
      "abstention_precision": 0.0,
      "isolation_violations": 0.0,
      "mrr": 0.0,
      "p50_ms": 16.44292100036182,
      "p95_ms": 21.30839739966177,
      "questions": 15.0,
      "recall@10": 0.0,
      "recall@5": 0.0,
      "stale_rate": 0.0
    },
    "temporal": {
      "abstention_precision": 0.0,
      "isolation_violations": 0.0,
      "mrr": 0.8444444444444444,
      "p50_ms": 12.62940400010848,
      "p95_ms": 21.90712520014131,
      "questions": 15.0,
      "recall@10": 0.9333333333333333,
      "recall@5": 0.8666666666666667,
      "stale_rate": 0.0
    }
  },
  "meta": {
    "dataset_sha256": "defc39c95347a31b3b2612862731e49b52ab59b6251aa5ac8b2ecacdf2926d3b",
    "date": "2026-11-07T06:05:36.185776+00:00",
    "db_prefix": "archive_dev",
    "embedder_id": "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2@faf4aa4225822f3bc6376869cb1164e8e3feedd0:384",
    "events": 111,
    "extractor": "structured (fallback fake-rules@1)",
    "git_sha": "44485b7-dirty",
    "latency": "median of 3 replays",
    "suite": "seed",
    "target": "library"
  },
  "metrics": {
    "abstention_precision": 0.0,
    "isolation_violations": 0.0,
    "mrr": 0.699941798941799,
    "p50_ms": 11.747491999813064,
    "p95_ms": 20.14449719995355,
    "questions": 105.0,
    "recall@10": 0.9333333333333333,
    "recall@5": 0.84,
    "stale_rate": 0.0
  }
}
```
