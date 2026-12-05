## Retrieval Failure Diagnosis
**Eval set:** eval_set_multi.json | **Date:** 2026-05-19 14:38
**Queries:** 20 total — 17 passing (85.0%), 3 failing (15.0%)

### Failure breakdown
| Primary Hypothesis | Count | % of Failures |
|---|---|---|
| chunk_boundary | 2 | 66.7% |
| deep_miss | 1 | 33.3% |

### Distance distribution (failing queries)
| Statistic | Value |
|---|---|
| Mean | 0.528 |
| Median | 0.525 |
| Min | 0.520 |
| Max | 0.538 |
| % > 0.55 (threshold) | 0.0% |

### Full-corpus rank (failing queries)
| Statistic | Value |
|---|---|
| Mean rank | 3.0 |
| Median rank | 2.0 |
| Mean corpus size | 441 |
| % in top 15 | 100.0% |

### Interpretation


**Secondary failure mode: Chunk Boundary (66.7%)**  
The ground-truth information straddles a chunk boundary; neighbouring chunks are retrieved instead. Addressable through larger chunk sizes or overlapping retrieval, at the cost of noisier context.