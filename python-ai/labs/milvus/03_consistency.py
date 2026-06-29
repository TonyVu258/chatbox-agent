"""Lab 3B: Consistency Levels — Strong vs Bounded vs Session vs Eventually.

Question this lab answers:
    Sau khi insert, bao lâu search mới thấy data? Milvus cho user chọn
    trade-off: chấp nhận stale data để search nhanh, hoặc đợi để chính xác.

Method:
    1. Insert 200 rows with unique tag
    2. IMMEDIATELY search with 4 consistency levels (no wait between)
    3. Measure latency + how many rows visible
    4. Force flush → re-test → all levels now see all rows

Expected pattern:
    Strong       : slow (~200ms) but finds 200/200 (waits for write to commit)
    Session      : fast        finds 200/200 (same session sees own writes)
    Bounded      : fast        finds 0..200 (graceful_time = 5s by default)
    Eventually   : fastest     finds 0/200 (sees only flushed data)

Run:
    docker compose run --rm python-ai python /app/labs/milvus/03_consistency.py
"""
from __future__ import annotations

import os
import sys
import time
import uuid

import numpy as np
from pymilvus import DataType, MilvusClient


MILVUS_URI = os.getenv("MILVUS_URI", "http://milvus:19530")
COLLECTION = "bench_consistency"
INSERT_COUNT = 200
DIM = 768
LEVELS = ["Strong", "Session", "Bounded", "Eventually"]


def section(title: str) -> None:
    print(f"\n{'=' * 60}\n  {title}\n{'=' * 60}")


def create_collection(client: MilvusClient) -> None:
    """Fresh collection — drop if exists, create with INT64 PK + vector + tag."""
    if client.has_collection(COLLECTION):
        client.drop_collection(COLLECTION)

    schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
    schema.add_field("id", DataType.INT64, is_primary=True)
    schema.add_field("vector", DataType.FLOAT_VECTOR, dim=DIM)
    schema.add_field("tag", DataType.VARCHAR, max_length=64)

    index_params = client.prepare_index_params()
    index_params.add_index(field_name="vector", index_type="AUTOINDEX", metric_type="COSINE")

    client.create_collection(
        collection_name=COLLECTION,
        schema=schema,
        index_params=index_params,
    )
    client.load_collection(COLLECTION)


def run_consistency_test(
    client: MilvusClient,
    tag: str,
    query_vec: list[float],
) -> dict[str, tuple[float, int]]:
    """Search with each consistency level, measure latency + hit count.

    Returns {level: (latency_ms, hits_found)}.

    All 4 searches run BACK-TO-BACK with same filter, so timing differences
    reflect real consistency-level cost (not insert lag).
    """
    results: dict[str, tuple[float, int]] = {}
    for level in LEVELS:
        t0 = time.perf_counter()
        hits = client.search(
            collection_name=COLLECTION,
            anns_field="vector",
            data=[query_vec],
            limit=INSERT_COUNT,            # ask for ALL rows possible
            filter=f'tag == "{tag}"',
            search_params={"metric_type": "COSINE"},
            consistency_level=level,
        )
        latency_ms = (time.perf_counter() - t0) * 1000
        found = len(hits[0]) if hits else 0
        results[level] = (latency_ms, found)
    return results


def print_results(label: str, results: dict[str, tuple[float, int]]) -> None:
    """Pretty table per consistency level."""
    print(f"\n  {label}")
    print(f"    {'level':12s}  {'latency':>10s}  {'found':>10s}")
    print(f"    {'-' * 12}  {'-' * 10}  {'-' * 10}")
    for level, (lat, found) in results.items():
        bar = "█" * min(int(lat / 10), 30)  # visual bar (capped at 30 chars)
        print(f"    {level:12s}  {lat:>7.1f}ms  {found:>4d}/{INSERT_COUNT}  {bar}")


def main() -> int:
    client = MilvusClient(uri=MILVUS_URI)

    section("PART 1 — Create fresh collection")
    create_collection(client)
    print(f"Created '{COLLECTION}' (empty, loaded into memory)")

    # Generate test data: 200 random vectors + 1 query vector
    rng = np.random.default_rng(seed=42)
    vectors = rng.standard_normal((INSERT_COUNT, DIM)).astype("float32")
    vectors = vectors / np.linalg.norm(vectors, axis=1, keepdims=True)
    query_vec = vectors[0].tolist()  # first row will be its own nearest neighbor
    tag = f"consistency_test_{uuid.uuid4().hex[:8]}"

    section("PART 2 — Insert 200 rows, then IMMEDIATELY search 4 levels")
    rows = [
        {"id": i, "vector": vectors[i].tolist(), "tag": tag}
        for i in range(INSERT_COUNT)
    ]

    t0 = time.perf_counter()
    client.insert(collection_name=COLLECTION, data=rows)
    insert_ms = (time.perf_counter() - t0) * 1000
    print(f"Inserted {INSERT_COUNT} rows in {insert_ms:.1f}ms (tag={tag})")
    print("Now searching immediately with 4 consistency levels ...")

    immediate = run_consistency_test(client, tag, query_vec)
    print_results("RESULTS — search immediately after insert (data still in Growing segment):", immediate)

    section("PART 3 — Wait 1s + retry (Bounded may catch up)")
    time.sleep(1.0)
    after_wait = run_consistency_test(client, tag, query_vec)
    print_results("RESULTS — after 1 second wait:", after_wait)

    section("PART 4 — Force flush (Growing → Sealed) + retry")
    print("Calling client.flush() — forces Growing segment to seal + persist to MinIO ...")
    t0 = time.perf_counter()
    client.flush(collection_name=COLLECTION)
    flush_ms = (time.perf_counter() - t0) * 1000
    print(f"Flush completed in {flush_ms:.1f}ms")

    after_flush = run_consistency_test(client, tag, query_vec)
    print_results("RESULTS — after flush (all levels should see all rows):", after_flush)

    section("PART 5 — Summary table (latency only)")
    print(f"\n  {'level':12s}  {'immediate':>12s}  {'+1s wait':>12s}  {'+ flush':>12s}")
    print(f"  {'-' * 12}  {'-' * 12}  {'-' * 12}  {'-' * 12}")
    for level in LEVELS:
        print(
            f"  {level:12s}  "
            f"{immediate[level][0]:>9.1f}ms  "
            f"{after_wait[level][0]:>9.1f}ms  "
            f"{after_flush[level][0]:>9.1f}ms"
        )

    print(f"\n  {'level':12s}  {'immediate':>12s}  {'+1s wait':>12s}  {'+ flush':>12s}  hits")
    print(f"  {'-' * 12}  {'-' * 12}  {'-' * 12}  {'-' * 12}")
    for level in LEVELS:
        print(
            f"  {level:12s}  "
            f"{immediate[level][1]:>8d}/200  "
            f"{after_wait[level][1]:>8d}/200  "
            f"{after_flush[level][1]:>8d}/200"
        )

    section("CLEANUP")
    client.drop_collection(COLLECTION)
    print(f"Dropped '{COLLECTION}'.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
