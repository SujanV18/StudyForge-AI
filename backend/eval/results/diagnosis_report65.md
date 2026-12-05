## Retrieval Failure Diagnosis
**Eval set:** eval_set.json | **Date:** 2026-05-19 13:32
**Queries:** 30 total — 14 passing (46.7%), 16 failing (53.3%)

### Failure breakdown
| Primary Hypothesis | Count | % of Failures |
|---|---|---|
| chunk_boundary | 7 | 43.8% |
| vocabulary_mismatch | 4 | 25.0% |
| deep_miss | 2 | 12.5% |
| distance_threshold_filtered | 2 | 12.5% |
| outside_fetch_window | 1 | 6.2% |

### Distance distribution (failing queries)
| Statistic | Value |
|---|---|
| Mean | 0.504 |
| Median | 0.443 |
| Min | 0.338 |
| Max | 0.716 |
| % > 0.55 (threshold) | 31.2% |

### Full-corpus rank (failing queries)
| Statistic | Value |
|---|---|
| Mean rank | 77.5 |
| Median rank | 6.0 |
| Mean corpus size | 441 |
| % in top 15 | 62.5% |

### Interpretation

**Dominant failure mode: Vocabulary Mismatch (25.0%)**  
The query and ground-truth chunk use different vocabulary to express the same concept. Local embedding models (e.g. Qwen3-Embedding) struggle to bridge this gap. Mean direct distance 0.504 is well above the threshold 0.65. Addressing this requires either a stronger domain-adapted embedding model (Voyage, BGE-M3) or fine-tuning on domain-specific (query, chunk) pairs.

**Secondary failure mode: Chunk Boundary (43.8%)**  
The ground-truth information straddles a chunk boundary; neighbouring chunks are retrieved instead. Addressable through larger chunk sizes or overlapping retrieval, at the cost of noisier context.