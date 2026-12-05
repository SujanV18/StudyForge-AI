"""
Evaluate retrieval across pipeline configs.

Run from backend/:
  python -m eval.eval_retrieval                              (uses eval_set.json)
  python -m eval.eval_retrieval --eval-set eval_set_multi.json   (uses multi-topic)
"""
import json
import sqlite3
import argparse
from pathlib import Path
from datetime import datetime

K = 5
K2 = 10
N_RESULTS = 15
RESULTS_DIR = Path("./eval/results")


def parse_args():
    parser = argparse.ArgumentParser(description="Evaluate retrieval quality")
    parser.add_argument(
        "--eval-set",
        default="eval_set.json",
        help="Eval set filename in eval/results/ (default: eval_set.json)"
    )
    return parser.parse_args()


def is_multi(pair):
    """Check if eval pair has multi-relevant format."""
    return "relevant_chunk_ids" in pair


def get_relevant_ids(pair):
    """Get relevant chunk IDs (as list) from either format."""
    if is_multi(pair):
        return pair["relevant_chunk_ids"]
    return [pair["relevant_chunk_id"]]


def get_all_document_ids():
    """Load all document IDs from DB."""
    conn = sqlite3.connect("./data/quiz.db")
    ids = [r[0] for r in conn.execute("SELECT id FROM documents").fetchall()]
    conn.close()
    return ids


def run_baseline(query, document_ids):
    """Baseline: dense → distance filter → BM25 rerank."""
    from src.ingest import retrieve_chunks
    results = retrieve_chunks(document_ids, query, n_results=N_RESULTS, distance_threshold=0.55)
    return [c["chunk_id"] for c in results]


def run_decomp(query, document_ids):
    """Decompose query, retrieve for each sub-query, dedupe and cap at 8."""
    from src.ingest import retrieve_chunks
    from src.query_utils import decompose_query

    sub_queries = decompose_query(query)
    all_results = []
    for sq in sub_queries:
        results = retrieve_chunks(document_ids, sq, n_results=N_RESULTS, distance_threshold=0.55)
        all_results.extend(results)

    # Dedupe by chunk_id, preserve order
    seen = set()
    deduped = []
    for c in all_results:
        cid = c["chunk_id"]
        if cid not in seen:
            seen.add(cid)
            deduped.append(cid)

    return deduped[:N_RESULTS]


def run_rrf(query, document_ids):
    """RRF: independent dense + BM25 ranked lists merged by reciprocal rank."""
    from src.ingest import retrieve_chunks
    results = retrieve_chunks(document_ids, query, n_results=N_RESULTS, distance_threshold=0.55, use_rrf=True)
    return [c["chunk_id"] for c in results]


def run_decomp_rrf(query, document_ids):
    """Decompose query, retrieve for each sub-query using RRF, dedupe and cap at 8."""
    from src.ingest import retrieve_chunks
    from src.query_utils import decompose_query

    sub_queries = decompose_query(query)
    all_results = []
    for sq in sub_queries:
        results = retrieve_chunks(document_ids, sq, n_results=N_RESULTS, distance_threshold=0.55, use_rrf=True)
        all_results.extend(results)

    # Dedupe by chunk_id, preserve order
    seen = set()
    deduped = []
    for c in all_results:
        cid = c["chunk_id"]
        if cid not in seen:
            seen.add(cid)
            deduped.append(cid)

    return deduped[:N_RESULTS]


def run_cross_encoder(query, document_ids):
    """RRF + cross-encoder rerank."""
    from src.ingest import retrieve_chunks
    results = retrieve_chunks(
        document_ids, query, n_results=N_RESULTS, distance_threshold=0.55,
        use_rrf=True, use_cross_encoder=True,
    )
    return [c["chunk_id"] for c in results]


def run_decomp_cross_encoder(query, document_ids):
    """Decompose query, retrieve each sub-query with RRF + cross-encoder, dedupe."""
    from src.ingest import retrieve_chunks
    from src.query_utils import decompose_query

    sub_queries = decompose_query(query)
    all_results = []
    for sq in sub_queries:
        results = retrieve_chunks(
            document_ids, sq, n_results=N_RESULTS, distance_threshold=0.55,
            use_rrf=True, use_cross_encoder=True,
        )
        all_results.extend(results)

    seen = set()
    deduped = []
    for c in all_results:
        cid = c["chunk_id"]
        if cid not in seen:
            seen.add(cid)
            deduped.append(cid)
    return deduped[:N_RESULTS]


def run_threshold_060(query, document_ids):
    """Baseline with relaxed distance threshold=0.60."""
    from src.ingest import retrieve_chunks
    results = retrieve_chunks(document_ids, query, n_results=N_RESULTS, distance_threshold=0.60)
    return [c["chunk_id"] for c in results]


def run_threshold_065(query, document_ids):
    """Baseline with relaxed distance threshold=0.65."""
    from src.ingest import retrieve_chunks
    results = retrieve_chunks(document_ids, query, n_results=N_RESULTS, distance_threshold=0.65)
    return [c["chunk_id"] for c in results]


def metrics_at_k(retrieved_ids, relevant_ids, k):
    """
    Compute Hit@K (strict & partial), MRR@K, Precision@K.

    Args:
      relevant_ids: list of str (chunk IDs)

    Returns:
      hit_strict: 1 if ALL relevant ids in top-K
      hit_partial: 1 if ANY relevant id in top-K
      rr: reciprocal rank of worst-ranked relevant (for strict hit)
      p_at_k: fraction of top-K that are relevant
      worst_rank: position of worst-ranked relevant (or None)
    """
    top_k = retrieved_ids[:k]
    found = [rid for rid in relevant_ids if rid in top_k]

    # Strict: ALL relevant chunks in top-K
    hit_strict = 1 if len(found) == len(relevant_ids) else 0
    # Partial: AT LEAST ONE relevant chunk in top-K
    hit_partial = 1 if len(found) > 0 else 0

    # MRR: reciprocal of worst-ranked found (only for strict hit)
    ranks = [top_k.index(rid) + 1 for rid in found]
    worst_rank = max(ranks) if len(found) == len(relevant_ids) else None
    rr = (1.0 / worst_rank) if worst_rank else 0.0

    # Precision: fraction of top-K that are relevant
    p_at_k = len(found) / k

    return hit_strict, hit_partial, rr, p_at_k, worst_rank


def main():
    """Run eval across all configs."""
    args = parse_args()
    eval_path = RESULTS_DIR / args.eval_set

    if not eval_path.exists():
        print(f"Error: {eval_path} not found. Run build_eval_set first.")
        return

    pairs = json.loads(eval_path.read_text())
    document_ids = get_all_document_ids()
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    # Detect eval format (single vs multi-relevant)
    is_multi_eval = any(is_multi(p) for p in pairs)
    print(f"Using eval set: {args.eval_set} ({('multi-topic' if is_multi_eval else 'single-topic')} format)\n")

    # ── Configs to evaluate ──────────────────────────────────────────────────
    CONFIGS = {
        "baseline": run_baseline,
        "threshold_0.60": run_threshold_060,
        "threshold_0.65": run_threshold_065,
        "decomp": run_decomp,
        "rrf": run_rrf,
        "decomp_rrf": run_decomp_rrf,
        "cross_encoder": run_cross_encoder,
        "decomp_cross_encoder": run_decomp_cross_encoder,
    }

    all_config_results = {}

    # ── Run each config ──────────────────────────────────────────────────────
    for name, fn in CONFIGS.items():
        per_query = []
        print(f"Evaluating {name}...")

        try:
            for i, pair in enumerate(pairs):
                print(f"  [{i+1}/{len(pairs)}]", end="\r")
                retrieved = fn(pair["query"], document_ids)
                relevant_ids = get_relevant_ids(pair)
                hit_strict, hit_partial, rr, p, rank = metrics_at_k(retrieved, relevant_ids, K)
                hit_strict_10, hit_partial_10, _, _, _ = metrics_at_k(retrieved, relevant_ids, K2)

                per_query.append({
                    "query": pair["query"],
                    "relevant_chunk_ids" if is_multi(pair) else "relevant_chunk_id":
                        pair.get("relevant_chunk_ids") or pair.get("relevant_chunk_id"),
                    "hit": bool(hit_strict),
                    "partial_hit": bool(hit_partial),
                    "hit_10": bool(hit_strict_10),
                    "partial_hit_10": bool(hit_partial_10),
                    "rank": rank,
                    "rr": round(rr, 3)
                })

            # Aggregate metrics
            all_config_results[name] = {
                "hit_rate": round(sum(r["hit"] for r in per_query) / len(per_query), 3),
                "partial_hit_rate": round(sum(r["partial_hit"] for r in per_query) / len(per_query), 3),
                "hit_rate_10": round(sum(r["hit_10"] for r in per_query) / len(per_query), 3),
                "partial_hit_rate_10": round(sum(r["partial_hit_10"] for r in per_query) / len(per_query), 3),
                "mrr": round(sum(r["rr"] for r in per_query) / len(per_query), 3),
                "precision": round(sum(r["hit"] for r in per_query) / (len(per_query) * K), 3),
                "per_query": per_query,
            }
            print(f"  {name}: done")
        except ImportError as e:
            print(f"  [SKIP] {name} — {str(e)}")
        except Exception as e:
            print(f"  [ERROR] {name} — {str(e)}")

    if not all_config_results:
        print("No configs evaluated successfully.")
        return

    # ── Print results table ──────────────────────────────────────────────────
    print("\n" + "=" * 70)
    print(f" P2 RAG Retrieval Eval  |  {len(pairs)} queries  |  K={K}/{K2}  |  N={N_RESULTS}")
    print("=" * 70)

    if is_multi_eval:
        print(f"{'Config':<18} {'Hit@5(s)':<10} {'Hit@10(s)':<10} {'Hit@5(p)':<10} {'Hit@10(p)':<10} {'MRR@5':<10}")
        print("-" * 78)
        for name, results in all_config_results.items():
            print(
                f"{name:<18} {results['hit_rate']:<10.3f} {results['hit_rate_10']:<10.3f} "
                f"{results['partial_hit_rate']:<10.3f} {results['partial_hit_rate_10']:<10.3f} {results['mrr']:<10.3f}"
            )
    else:
        print(f"{'Config':<20} {'Hit@5':<10} {'Hit@10':<10} {'MRR@5':<10} {'P@5':<10}")
        print("-" * 80)
        for name, results in all_config_results.items():
            print(
                f"{name:<20} {results['hit_rate']:<10.3f} {results['hit_rate_10']:<10.3f} "
                f"{results['mrr']:<10.3f} {results['precision']:<10.3f}"
            )

    # Delta line
    if "baseline" in all_config_results and "decomp" in all_config_results:
        baseline = all_config_results["baseline"]
        decomp = all_config_results["decomp"]
        print("-" * 70)
        if is_multi_eval:
            hit_delta = round((decomp["hit_rate"] - baseline["hit_rate"]) * 100, 1)
            partial_delta = round((decomp["partial_hit_rate"] - baseline["partial_hit_rate"]) * 100, 1)
            mrr_delta = round((decomp["mrr"] - baseline["mrr"]) * 100, 1)
            print(f"Delta (decomp vs baseline):")
            print(f"  Hit@5(strict) +{hit_delta}pp  Hit@5(partial) +{partial_delta}pp  MRR +{mrr_delta}pp")
        else:
            hit_delta = round((decomp["hit_rate"] - baseline["hit_rate"]) * 100, 1)
            mrr_delta = round((decomp["mrr"] - baseline["mrr"]) * 100, 1)
            p_delta = round((decomp["precision"] - baseline["precision"]) * 100, 1)
            print(
                f"Delta (decomp vs baseline):  Hit +{hit_delta}pp  MRR +{mrr_delta}pp  P +{p_delta}pp"
            )

    print("=" * 70)

    # ── Save JSON ────────────────────────────────────────────────────────────
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    json_file = RESULTS_DIR / f"eval_results_{timestamp}.json"

    json_output = {
        "run_at": datetime.now().isoformat(),
        "k": K,
        "k2": K2,
        "n_results": N_RESULTS,
        "n_queries": len(pairs),
        "configs": all_config_results,
    }
    json_file.write_text(json.dumps(json_output, indent=2, ensure_ascii=False))
    print(f"\nResults saved to {json_file}")

    # ── Save Markdown ────────────────────────────────────────────────────────
    md_file = RESULTS_DIR / f"eval_report_{timestamp}.md"
    md_lines = [
        "## Retrieval Eval Results",
        f"**Date:** {datetime.now().strftime('%Y-%m-%d %H:%M')} | **Queries:** {len(pairs)} | **K:** {K}/{K2} | **N:** {N_RESULTS}",
        "",
    ]

    # Conditional table format based on eval type
    if is_multi_eval:
        md_lines.extend([
            "| Config | Hit@5(s) | Hit@10(s) | Hit@5(p) | Hit@10(p) | MRR@5 |",
            "|---|---|---|---|---|---|",
        ])
        for name, results in all_config_results.items():
            md_lines.append(
                f"| {name} | {results['hit_rate']:.3f} | {results['hit_rate_10']:.3f} | {results['partial_hit_rate']:.3f} | {results['partial_hit_rate_10']:.3f} | {results['mrr']:.3f} |"
            )
    else:
        md_lines.extend([
            "| Config | Hit@5 | Hit@10 | MRR@5 | P@5 |",
            "|---|---|---|---|---|",
        ])
        for name, results in all_config_results.items():
            md_lines.append(
                f"| {name} | {results['hit_rate']:.3f} | {results['hit_rate_10']:.3f} | {results['mrr']:.3f} | {results['precision']:.3f} |"
            )

    if "baseline" in all_config_results and "decomp" in all_config_results:
        baseline = all_config_results["baseline"]
        decomp = all_config_results["decomp"]
        md_lines.append("")
        if is_multi_eval:
            hit_delta = round((decomp["hit_rate"] - baseline["hit_rate"]) * 100, 1)
            partial_delta = round((decomp["partial_hit_rate"] - baseline["partial_hit_rate"]) * 100, 1)
            mrr_delta = round((decomp["mrr"] - baseline["mrr"]) * 100, 1)
            md_lines.append(
                f"**Improvement (decomp vs baseline):** Hit(strict) +{hit_delta}pp · Hit(partial) +{partial_delta}pp · MRR +{mrr_delta}pp"
            )
        else:
            hit_delta = round((decomp["hit_rate"] - baseline["hit_rate"]) * 100, 1)
            mrr_delta = round((decomp["mrr"] - baseline["mrr"]) * 100, 1)
            p_delta = round((decomp["precision"] - baseline["precision"]) * 100, 1)
            md_lines.append(
                f"**Improvement (decomp vs baseline):** Hit +{hit_delta}pp · MRR +{mrr_delta}pp · P +{p_delta}pp"
            )

    md_file.write_text("\n".join(md_lines))
    print(f"Report saved to {md_file}")


if __name__ == "__main__":
    main()
