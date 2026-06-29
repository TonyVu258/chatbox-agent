"""Lab 3C: Index Comparison — FLAT vs HNSW benchmark.

Question this lab answers:
    How much faster is HNSW vs no index? At what cost (recall)?

Method:
    1. Generate 5,000 random 768-dim vectors (simulating embeddings)
    2. Insert same data into 2 collections (FLAT and HNSW indexes)
    3. Run same 100 queries against both
    4. Measure: build time, avg search latency, recall, storage size

Recall = % of true top-K results that HNSW finds, vs FLAT (ground truth).

Run:
    docker compose run --rm python-ai python /app/labs/milvus/02_indexes.py
"""
from __future__ import annotations

import os
import sys
import time
from typing import Any

import numpy as np
from pymilvus import DataType, MilvusClient


MILVUS_URI = os.getenv("MILVUS_URI", "http://milvus:19530")
BENCH_SIZE = 5_000     # vectors per collection
DIM = 768              # nomic-embed-text dimension (same as Tony's RAG)
QUERY_COUNT = 100      # number of test queries
TOP_K = 10             # top-K to retrieve

# Bench collections — temp, will be dropped at end.
COL_FLAT = "bench_flat"
COL_HNSW = "bench_hnsw"


def section(title: str) -> None:
    """Visual section divider for readability."""
    print(f"\n{'=' * 60}\n  {title}\n{'=' * 60}")


def generate_data(n: int, dim: int) -> tuple[np.ndarray, np.ndarray]:
    """Generate (data, queries) — random unit-length vectors.

    Unit-length normalization makes COSINE similarity behave like dot product
    (faster), and matches what real embeddings look like.
    """
    rng = np.random.default_rng(seed=42)  # reproducible
    data = rng.standard_normal((n, dim)).astype("float32")
    data = data / np.linalg.norm(data, axis=1, keepdims=True)

    queries = rng.standard_normal((QUERY_COUNT, dim)).astype("float32")
    queries = queries / np.linalg.norm(queries, axis=1, keepdims=True)
    return data, queries


def build_collection(
    client: MilvusClient,
    name: str,
    data: np.ndarray,
    index_type: str,
    extra_params: dict[str, Any] | None = None,
) -> float:
    """Create collection + insert + build index. Returns build duration (seconds).

    'Build' includes: insert + flush + index creation. We measure end-to-end
    because that's the real "cost" to user — flush is required before index
    can be built (Sealed segments only).
    """
    if client.has_collection(name):
        client.drop_collection(name)

    schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
    schema.add_field("id", DataType.INT64, is_primary=True)
    schema.add_field("vector", DataType.FLOAT_VECTOR, dim=DIM)

    index_params = client.prepare_index_params()
    index_params.add_index(
        field_name="vector",
        index_type=index_type,
        metric_type="COSINE",
        params=extra_params or {},
    )

    t0 = time.perf_counter()
    client.create_collection(collection_name=name, schema=schema, index_params=index_params)

    rows = [{"id": i, "vector": data[i].tolist()} for i in range(len(data))]
    # Batch insert in chunks of 1000 to mimic real-world ingest.
    for start in range(0, len(rows), 1000):
        client.insert(collection_name=name, data=rows[start:start + 1000])

    client.flush(collection_name=name)
    client.load_collection(name)
    elapsed = time.perf_counter() - t0
    print(f"  [{name}] built in {elapsed:.2f}s ({len(data)} vectors, index={index_type})")
    return elapsed


def benchmark_search(
    client: MilvusClient,
    name: str,
    queries: np.ndarray,
    search_params: dict[str, Any] | None = None,
) -> tuple[float, list[list[int]]]:
    """Run QUERY_COUNT searches, return (avg_latency_ms, list of top-K IDs per query)."""
    latencies: list[float] = []
    results: list[list[int]] = []

    for q in queries:
        t0 = time.perf_counter()
        res = client.search(
            collection_name=name,
            anns_field="vector",
            data=[q.tolist()],
            limit=TOP_K,
            search_params={"metric_type": "COSINE", **(search_params or {})},
        )
        latencies.append((time.perf_counter() - t0) * 1000)
        hit_ids = [int(h["id"]) for h in res[0]]
        results.append(hit_ids)

    avg = sum(latencies) / len(latencies)
    p95 = sorted(latencies)[int(len(latencies) * 0.95)]
    print(f"  [{name}] avg={avg:.2f}ms  p95={p95:.2f}ms  ({QUERY_COUNT} queries)")
    return avg, results


def compute_recall(ground_truth: list[list[int]], approximate: list[list[int]]) -> float:
    """Recall@K = avg |intersect(gt_topK, approx_topK)| / K across all queries."""
    recalls: list[float] = []
    for gt, ap in zip(ground_truth, approximate):
        intersect = len(set(gt) & set(ap))
        recalls.append(intersect / TOP_K)
    return sum(recalls) / len(recalls)


def main() -> int:
    client = MilvusClient(uri=MILVUS_URI)

    section("PART 1 — Generate test data")
    print(f"Generating {BENCH_SIZE} random {DIM}-dim vectors + {QUERY_COUNT} queries ...")
    data, queries = generate_data(BENCH_SIZE, DIM)
    print(f"Data shape: {data.shape}  Queries shape: {queries.shape}")

    section("PART 2 — Build FLAT index (brute-force baseline)")
    flat_build = build_collection(client, COL_FLAT, data, index_type="FLAT")

    section("PART 3 — Build HNSW index")
    hnsw_build = build_collection(
        client, COL_HNSW, data,
        index_type="HNSW",
        extra_params={"M": 16, "efConstruction": 200},
    )

    section("PART 4 — Run search benchmarks")
    print("FLAT (ground truth, exact search):")
    flat_avg, flat_results = benchmark_search(client, COL_FLAT, queries)
    print("\nHNSW (approximate, graph traversal):")
    hnsw_avg, hnsw_results = benchmark_search(client, COL_HNSW, queries, {"params": {"ef": 64}})

    section("PART 5 — Compute recall + summary")
    recall = compute_recall(flat_results, hnsw_results)
    speedup = flat_avg / hnsw_avg if hnsw_avg > 0 else 0

    print(f"\n  {'metric':22s}  {'FLAT':>10s}  {'HNSW':>10s}  ratio")
    print(f"  {'-' * 22}  {'-' * 10}  {'-' * 10}  -----")
    print(f"  {'build_time (s)':22s}  {flat_build:>10.2f}  {hnsw_build:>10.2f}  {hnsw_build/flat_build:.1f}x slower build")
    print(f"  {'avg_search (ms)':22s}  {flat_avg:>10.2f}  {hnsw_avg:>10.2f}  {speedup:.1f}x faster search")
    print(f"  {'recall@10 (%)':22s}  {'100.0':>10s}  {recall*100:>10.1f}  {(1-recall)*100:.1f}% miss rate")

    section("PART 6 — Re-run on REAL embeddings (Tony's documents)")
    print("Random vectors above → poor HNSW quality.")
    print("Now test on REAL nomic-embed-text vectors (have semantic clusters):")
    if not client.has_collection("documents"):
        print("  (skipped — 'documents' collection not found)")
    else:
        run_real_data_benchmark(client, queries.shape[1])

    section("CLEANUP")
    client.drop_collection(COL_FLAT)
    client.drop_collection(COL_HNSW)
    print("Dropped bench collections (Tony's 'documents' collection untouched).")

    return 0


def run_real_data_benchmark(client: MilvusClient, dim: int) -> None:
    """Pull real vectors from documents collection, build FLAT/HNSW side-by-side."""
    # Sample 5000 real vectors from documents collection
    print("  Sampling 5000 real vectors from 'documents' collection ...")
    rows = client.query(
        collection_name="documents",
        filter="",
        output_fields=["doc_id", "vector"],
        limit=5000,
    )
    if len(rows) < 100:
        print(f"  (skipped — only {len(rows)} vectors available)")
        return

    real_data = np.array([r["vector"] for r in rows], dtype="float32")
    # Use first 100 vectors as queries (will find themselves + similar at top)
    real_queries = real_data[:100]
    real_corpus = real_data[100:]

    print(f"  Corpus: {len(real_corpus)} real embeddings, queries: {len(real_queries)}")

    # Build 2 fresh collections with real data
    COL_FLAT_REAL = "bench_flat_real"
    COL_HNSW_REAL = "bench_hnsw_real"

    build_collection(client, COL_FLAT_REAL, real_corpus, "FLAT")
    build_collection(client, COL_HNSW_REAL, real_corpus, "HNSW", {"M": 16, "efConstruction": 200})

    print("\n  FLAT (ground truth):")
    flat_avg, flat_results = benchmark_search(client, COL_FLAT_REAL, real_queries)
    print("\n  HNSW:")
    hnsw_avg, hnsw_results = benchmark_search(client, COL_HNSW_REAL, real_queries, {"params": {"ef": 64}})

    recall = compute_recall(flat_results, hnsw_results)
    speedup = flat_avg / hnsw_avg if hnsw_avg > 0 else 0

    print(f"\n  REAL DATA results:")
    print(f"    avg_search FLAT={flat_avg:.2f}ms  HNSW={hnsw_avg:.2f}ms  → {speedup:.1f}x faster")
    print(f"    recall@10 = {recall*100:.1f}% (should be > 90% on real data)")

    client.drop_collection(COL_FLAT_REAL)
    client.drop_collection(COL_HNSW_REAL)


if __name__ == "__main__":
    sys.exit(main())
