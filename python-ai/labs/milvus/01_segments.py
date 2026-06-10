"""Lab 3A: Milvus Segments — explore internal storage units.

Run:
    docker compose run --rm python-ai python /app/labs/milvus/01_segments.py

What this lab demonstrates:
1. Collection-level stats (entities, schema)
2. Segment list with state (Growing / Sealed / Flushed)
3. Force flush → observe state transition
4. Insert new data → observe new Growing segment born
5. MinIO storage layout — files on disk per segment

Learning outcome: understand that Milvus collection = N segments, segments
are the unit of indexing, flush, compaction, and search parallelism.
"""
from __future__ import annotations

import os
import sys
import time
from typing import Any

from pymilvus import MilvusClient, utility, connections


MILVUS_URI = os.getenv("MILVUS_URI", "http://milvus:19530")
COLLECTION = os.getenv("MILVUS_COLLECTION", "documents")


def section(title: str) -> None:
    """Print a visual section divider."""
    print(f"\n{'=' * 70}\n  {title}\n{'=' * 70}")


# Map Milvus SegmentState enum int → human-readable name.
# Source: pymilvus.grpc_gen.common_pb2.SegmentState
_SEGMENT_STATE_NAMES = {
    0: "None",
    1: "NotExist",
    2: "Growing",     # in-memory, accepting writes, brute-force search
    3: "Sealed",      # flushed to MinIO, immutable, indexed
    4: "Flushed",     # alias for Sealed (rare)
    5: "Flushing",    # in transition Growing → Sealed
    6: "Dropped",
    7: "Importing",
}


def _state_name(state: Any) -> str:
    """Convert SegmentState enum/int → readable name."""
    try:
        return _SEGMENT_STATE_NAMES.get(int(state), f"Unknown({state})")
    except (TypeError, ValueError):
        return str(state)


def part1_collection_info(client: MilvusClient) -> None:
    """Print collection schema + entity count.

    Why: baseline — confirm we're looking at the right collection with 6,917
    chunks we indexed earlier.
    """
    section("PART 1 — Collection info")
    desc = client.describe_collection(COLLECTION)
    stats = client.get_collection_stats(COLLECTION)

    print(f"Collection: {COLLECTION}")
    print(f"  Description : {desc.get('description', '(none)')}")
    print(f"  Auto-id     : {desc.get('auto_id')}")
    print(f"  Row count   : {stats.get('row_count')}")
    print(f"  Fields      : {len(desc.get('fields', []))} declared + dynamic")
    for f in desc.get("fields", []):
        type_name = f.get("type")
        params = f.get("params", {})
        extra = f" dim={params.get('dim')}" if params.get("dim") else ""
        extra += f" max_len={params.get('max_length')}" if params.get("max_length") else ""
        pk = " [PK]" if f.get("is_primary") else ""
        print(f"    - {f.get('name'):20s} {type_name}{extra}{pk}")


def part2_segments_loaded(client: MilvusClient) -> list[dict[str, Any]]:
    """Print all LOADED segments (i.e. those in query node memory).

    `get_query_segment_info` only shows segments that are loaded for search.
    Sealed-but-not-loaded segments don't appear here (they exist on MinIO
    but aren't searchable until loaded).

    State meanings:
    - Growing  : in-memory, accepts new inserts, brute-force search
    - Sealed   : flushed to MinIO, immutable, indexed (fast search)
    - Flushing : in transition
    """
    section("PART 2 — Loaded segments")
    # use the lower-level connection for utility.get_query_segment_info
    connections.connect(alias="default", uri=MILVUS_URI)
    segments = utility.get_query_segment_info(COLLECTION, using="default")

    print(f"Total loaded segments: {len(segments)}")
    if not segments:
        print("  (none — collection may not be loaded)")
        return []

    rows: list[dict[str, Any]] = []
    print(f"\n  {'segmentID':22s} {'state':10s} {'rows':>8s} {'index':10s} {'mem(MB)':>10s}")
    print(f"  {'-' * 22} {'-' * 10} {'-' * 8} {'-' * 10} {'-' * 10}")
    for s in segments:
        state = _state_name(s.state)
        seg_id = str(s.segmentID)
        rows_count = int(s.num_rows)
        idx_name = (s.index_name or "(none)")[:10]
        mem_mb = int(s.mem_size) / 1_000_000 if s.mem_size else 0
        rows.append({"id": seg_id, "state": state, "rows": rows_count})
        print(f"  {seg_id:22s} {state:10s} {rows_count:>8d} {idx_name:10s} {mem_mb:>10.2f}")
    return rows


def part3_force_flush(client: MilvusClient) -> None:
    """Force flush — convert Growing → Sealed.

    Why: normally Milvus flushes automatically when segment hits ~512MB.
    Manual flush is useful for: writing benchmarks, ensuring durability
    before snapshot, debugging.

    Watch: segments that were Growing should transition to Sealed.
    """
    section("PART 3 — Force flush (Growing → Sealed)")
    print("Before flush:")
    part2_segments_loaded(client)

    print("\nCalling client.flush() ...")
    t0 = time.time()
    client.flush(collection_name=COLLECTION)
    print(f"Flush completed in {time.time() - t0:.2f}s")

    print("\nAfter flush:")
    part2_segments_loaded(client)


def part4_insert_and_observe(client: MilvusClient) -> None:
    """Insert 10 fake rows → observe new Growing segment.

    Why: after flush, the next insert goes into a NEW Growing segment
    (since old Growing became Sealed). This proves the lifecycle.

    Cleanup: delete inserted rows at end (PK prefix `_lab_demo_`).
    """
    section("PART 4 — Insert 10 new rows → new Growing segment")

    fake_rows = [
        {
            "doc_id": f"_lab_demo_{i:03d}",
            "vector": [0.1 * i] * 768,  # dummy 768-dim vector
            "source_tag": "lab_demo",
            "content": f"This is fake lab demo row {i}",
            "title": f"Demo {i}",
            "url": "",
            "lang": "en",
            "parent_doc_id": f"_lab_demo_{i:03d}",
            "chunk_idx": 0,
        }
        for i in range(10)
    ]
    print(f"Row count before insert : {client.get_collection_stats(COLLECTION)['row_count']}")
    print(f"Inserting {len(fake_rows)} rows ...")
    client.insert(collection_name=COLLECTION, data=fake_rows)
    time.sleep(1)  # give Milvus a moment to report new stats
    print(f"Row count after insert  : {client.get_collection_stats(COLLECTION)['row_count']}")

    print("\nSegments now (new Growing segment may not yet be in loaded list):")
    part2_segments_loaded(client)
    print("Note: brand new Growing segments don't always show in get_query_segment_info")
    print("      until they're loaded. The row count above is the real source of truth.")

    print("\nCleaning up — deleting demo rows ...")
    client.delete(
        collection_name=COLLECTION,
        filter='source_tag == "lab_demo"',
    )
    time.sleep(1)
    print(f"Row count after delete  : {client.get_collection_stats(COLLECTION)['row_count']}")
    print("Note: delete creates tombstones — row_count may not drop until next compaction.")


def part5_minio_layout() -> None:
    """Show MinIO objects = physical files behind Sealed segments.

    Each Sealed segment = multiple binlog files on MinIO:
    - insert_log/  : raw vector + scalar data
    - delta_log/   : tombstone deletes (since segments are immutable)
    - stats_log/   : per-segment statistics for query planner
    - index_files/ : built AUTOINDEX/HNSW data

    Without minio client lib installed → fallback to mc-style URL listing.
    """
    section("PART 5 — MinIO storage layout")
    try:
        from minio import Minio  # noqa: E402
    except ImportError:
        print("(minio client not installed — install via `pip install minio`)")
        print("Manual check: open http://localhost:9001 (MinIO console)")
        print("  Login: minioadmin / minioadmin")
        print("  Bucket: a-bucket  →  files/insert_log/, delta_log/, index_files/, stats_log/")
        return

    client = Minio(
        "milvus-minio:9000",
        access_key=os.getenv("MINIO_ACCESS_KEY", "minioadmin"),
        secret_key=os.getenv("MINIO_SECRET_KEY", "minioadmin"),
        secure=False,
    )
    bucket = "a-bucket"
    print(f"Bucket: {bucket}")

    counts: dict[str, int] = {}
    sample: dict[str, str] = {}
    for obj in client.list_objects(bucket, recursive=True):
        # First path segment categorizes file type (insert_log, delta_log, etc.)
        key = obj.object_name
        category = key.split("/")[1] if "/" in key else key
        counts[category] = counts.get(category, 0) + 1
        if category not in sample:
            sample[category] = key

    print(f"\n  {'category':20s} {'file_count':>10s}  example_path")
    print(f"  {'-' * 20} {'-' * 10}  {'-' * 40}")
    for cat, n in sorted(counts.items(), key=lambda x: -x[1]):
        ex = sample.get(cat, "")[:60]
        print(f"  {cat:20s} {n:>10d}  {ex}")


def main() -> int:
    """Run all 5 parts in sequence."""
    client = MilvusClient(uri=MILVUS_URI)
    if not client.has_collection(COLLECTION):
        print(f"ERROR: collection '{COLLECTION}' not found. Run embed_and_index.py first.")
        return 1
    client.load_collection(COLLECTION)
    try:
        part1_collection_info(client)
        part2_segments_loaded(client)
        part3_force_flush(client)
        part4_insert_and_observe(client)
        part5_minio_layout()
        print("\nDone.")
        return 0
    except Exception as exc:
        print(f"\nERROR: {exc}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
