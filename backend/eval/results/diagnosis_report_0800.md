## Retrieval Failure Diagnosis
**Eval set:** eval_set.json | **Date:** 2026-05-19 14:28
**Queries:** 30 total — 24 passing (80.0%), 6 failing (20.0%)

### Failure breakdown
| Primary Hypothesis | Count | % of Failures |
|---|---|---|
| distance_threshold_filtered | 2 | 33.3% |
| deep_miss | 1 | 16.7% |
| chunk_boundary | 1 | 16.7% |
| vocabulary_mismatch | 1 | 16.7% |
| outside_fetch_window | 1 | 16.7% |

### Distance distribution (failing queries)
| Statistic | Value |
|---|---|
| Mean | 0.489 |
| Median | 0.470 |
| Min | 0.340 |
| Max | 0.672 |
| % > 0.55 (threshold) | 33.3% |

### Full-corpus rank (failing queries)
| Statistic | Value |
|---|---|
| Mean rank | 19.7 |
| Median rank | 2.5 |
| Mean corpus size | 441 |
| % in top 15 | 66.7% |

### Interpretation

**Dominant failure mode: Vocabulary Mismatch (16.7%)**  
The query and ground-truth chunk use different vocabulary to express the same concept. Local embedding models (e.g. Qwen3-Embedding) struggle to bridge this gap. Mean direct distance 0.489 is well above the threshold 0.65. Addressing this requires either a stronger domain-adapted embedding model (Voyage, BGE-M3) or fine-tuning on domain-specific (query, chunk) pairs.

**Secondary failure mode: Chunk Boundary (16.7%)**  
The ground-truth information straddles a chunk boundary; neighbouring chunks are retrieved instead. Addressable through larger chunk sizes or overlapping retrieval, at the cost of noisier context.