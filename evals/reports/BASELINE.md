# Eval report: seed (library)

| Field | Value |
|---|---|
| dataset_sha256 | defc39c95347a31b3b2612862731e49b52ab59b6251aa5ac8b2ecacdf2926d3b |
| date | 2026-11-07T05:59:34.280235+00:00 |
| db_prefix | archive_dev |
| embedder_id | fake-hash@1:64 |
| events | 111 |
| extractor | structured (fallback fake-rules@1) |
| git_sha | a7da7fb |
| latency | median of 5 replays |
| suite | seed |
| target | library |

## Metrics

| Metric | Value |
|---|---|
| recall@5 | 0.747 |
| recall@10 | 0.827 |
| mrr | 0.628 |
| stale_rate | 0 |
| isolation_violations | 0 |
| abstention_precision | 0 |
| p50_ms | 3.6 |
| p95_ms | 8.8 |

## Per category

| Category | n | recall@5 | recall@10 | mrr | stale_rate | isolation_violations |
|---|---|---|---|---|---|---|
| abstention | 15 | n/a | n/a | n/a | n/a | 0 |
| cross_lingual | 15 | 0.200 | 0.467 | 0.190 | 0 | 0 |
| knowledge_update | 15 | 0.867 | 0.867 | 0.833 | 0 | 0 |
| multi_hop | 15 | 0.800 | 0.867 | 0.379 | 0 | 0 |
| single_hop | 15 | 1 | 1 | 0.900 | 0 | 0 |
| task_isolation | 15 | n/a | n/a | n/a | n/a | 0 |
| temporal | 15 | 0.867 | 0.933 | 0.840 | 0 | 0 |

## 10 worst queries

| id | category | query | rr | stale | top why |
|---|---|---|---|---|---|
| mh2 | multi_hop | Spaceport Cup yarışmasına katılan takımı kim yönetiyor? | 0.00 | None | `{"vector_rank": 3.0, "fulltext_rank": 1.0, "graph_rank": 1.0, "rrf": 0.0487, "importance_mult": 1.25, "decay": 1.0, "confidence": 0.8, "feedback": 1.0, "score": 0.0487}` |
| mh14 | multi_hop | Gök Gözlem Şenliği yarışmasına katılan takımı kim yönetiyor? | 0.00 | None | `{"vector_rank": 1.0, "fulltext_rank": 1.0, "graph_rank": 1.0, "rrf": 0.0492, "importance_mult": 1.25, "decay": 1.0, "confidence": 0.8, "feedback": 1.0, "score": 0.0492}` |
| tm2 | temporal | Deniz şu an nerede çalışıyor? | 0.00 | False | `{"vector_rank": 1.0, "fulltext_rank": 1.0, "rrf": 0.0328, "importance_mult": 1.25, "decay": 1.0, "confidence": 0.8, "feedback": 1.0, "score": 0.0328}` |
| ku2 | knowledge_update | Deniz şu an nerede çalışıyor? | 0.00 | False | `{"vector_rank": 1.0, "fulltext_rank": 1.0, "graph_rank": 4.0, "rrf": 0.0484, "importance_mult": 1.25, "decay": 1.0, "confidence": 0.8, "feedback": 1.0, "score": 0.0484}` |
| ku3 | knowledge_update | What is Deniz's job title? | 0.00 | False | `{"vector_rank": 35.0, "fulltext_rank": 2.0, "graph_rank": 1.0, "rrf": 0.043, "importance_mult": 1.25, "decay": 1.0, "confidence": 0.9, "feedback": 1.0, "score": 0.0484}` |
| cl1 | cross_lingual | Deniz'in dizüstü bilgisayarı hangisi? | 0.00 | None | `{"vector_rank": 13.0, "fulltext_rank": 5.0, "graph_rank": 1.0, "rrf": 0.0455, "importance_mult": 1.25, "decay": 1.0, "confidence": 0.9, "feedback": 1.0, "score": 0.0512}` |
| cl2 | cross_lingual | Deniz hangi yabancı dili konuşuyor? | 0.00 | None | `{"vector_rank": 6.0, "fulltext_rank": 3.0, "graph_rank": 6.0, "rrf": 0.0462, "importance_mult": 1.25, "decay": 1.0, "confidence": 0.8, "feedback": 1.0, "score": 0.0462}` |
| cl4 | cross_lingual | Deniz'in bisikleti ne marka? | 0.00 | None | `{"vector_rank": 10.0, "fulltext_rank": 4.0, "graph_rank": 1.0, "rrf": 0.0463, "importance_mult": 1.25, "decay": 1.0, "confidence": 0.9, "feedback": 1.0, "score": 0.0521}` |
| cl8 | cross_lingual | Deniz hangi kod editörünü kullanıyor? | 0.00 | None | `{"vector_rank": 11.0, "fulltext_rank": 21.0, "graph_rank": 1.0, "rrf": 0.0428, "importance_mult": 1.25, "decay": 1.0, "confidence": 0.9, "feedback": 1.0, "score": 0.0482}` |
| cl10 | cross_lingual | Which operating system does Deniz run? | 0.00 | None | `{"vector_rank": 6.0, "fulltext_rank": 1.0, "graph_rank": 4.0, "rrf": 0.0472, "importance_mult": 1.25, "decay": 1.0, "confidence": 0.8, "feedback": 1.0, "score": 0.0472}` |

```json
{
  "by_category": {
    "abstention": {
      "abstention_precision": 0.0,
      "isolation_violations": 0.0,
      "mrr": 0.0,
      "p50_ms": 3.38052000006428,
      "p95_ms": 4.504356599863968,
      "questions": 15.0,
      "recall@10": 0.0,
      "recall@5": 0.0,
      "stale_rate": 0.0
    },
    "cross_lingual": {
      "abstention_precision": 0.0,
      "isolation_violations": 0.0,
      "mrr": 0.1900793650793651,
      "p50_ms": 3.552924999894458,
      "p95_ms": 4.194464000102016,
      "questions": 15.0,
      "recall@10": 0.4666666666666667,
      "recall@5": 0.2,
      "stale_rate": 0.0
    },
    "knowledge_update": {
      "abstention_precision": 0.0,
      "isolation_violations": 0.0,
      "mrr": 0.8333333333333334,
      "p50_ms": 2.6037800002995937,
      "p95_ms": 3.818546200000128,
      "questions": 15.0,
      "recall@10": 0.8666666666666667,
      "recall@5": 0.8666666666666667,
      "stale_rate": 0.0
    },
    "multi_hop": {
      "abstention_precision": 0.0,
      "isolation_violations": 0.0,
      "mrr": 0.3788888888888889,
      "p50_ms": 3.8572829998884117,
      "p95_ms": 4.983837999861862,
      "questions": 15.0,
      "recall@10": 0.8666666666666667,
      "recall@5": 0.8,
      "stale_rate": 0.0
    },
    "single_hop": {
      "abstention_precision": 0.0,
      "isolation_violations": 0.0,
      "mrr": 0.9,
      "p50_ms": 4.911902000003465,
      "p95_ms": 13.922426600493054,
      "questions": 15.0,
      "recall@10": 1.0,
      "recall@5": 1.0,
      "stale_rate": 0.0
    },
    "task_isolation": {
      "abstention_precision": 0.0,
      "isolation_violations": 0.0,
      "mrr": 0.0,
      "p50_ms": 6.356977999985247,
      "p95_ms": 11.899462400015182,
      "questions": 15.0,
      "recall@10": 0.0,
      "recall@5": 0.0,
      "stale_rate": 0.0
    },
    "temporal": {
      "abstention_precision": 0.0,
      "isolation_violations": 0.0,
      "mrr": 0.84,
      "p50_ms": 3.462244999809627,
      "p95_ms": 4.1222259999813105,
      "questions": 15.0,
      "recall@10": 0.9333333333333333,
      "recall@5": 0.8666666666666667,
      "stale_rate": 0.0
    }
  },
  "meta": {
    "dataset_sha256": "defc39c95347a31b3b2612862731e49b52ab59b6251aa5ac8b2ecacdf2926d3b",
    "date": "2026-11-07T05:59:34.280235+00:00",
    "db_prefix": "archive_dev",
    "embedder_id": "fake-hash@1:64",
    "events": 111,
    "extractor": "structured (fallback fake-rules@1)",
    "git_sha": "a7da7fb",
    "latency": "median of 5 replays",
    "suite": "seed",
    "target": "library"
  },
  "metrics": {
    "abstention_precision": 0.0,
    "isolation_violations": 0.0,
    "mrr": 0.6284603174603175,
    "p50_ms": 3.623272999902838,
    "p95_ms": 8.816164600148113,
    "questions": 105.0,
    "recall@10": 0.8266666666666667,
    "recall@5": 0.7466666666666667,
    "stale_rate": 0.0
  }
}
```
