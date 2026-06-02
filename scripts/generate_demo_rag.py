#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import random
import string


def _random_topic(i: int) -> str:
    topics = [
        "networking",
        "databases",
        "frontend",
        "backend",
        "security",
        "devops",
        "testing",
        "monitoring",
        "ai",
        "rag",
    ]
    return topics[i % len(topics)]


def _random_sentence(seed: int) -> str:
    rnd = random.Random(seed)
    words = []
    for _ in range(rnd.randint(10, 18)):
        wlen = rnd.randint(3, 10)
        words.append("".join(rnd.choice(string.ascii_lowercase) for _ in range(wlen)))
    return " ".join(words).capitalize() + "."


def build_items(n: int, secret_code: str, secret_index: int) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    for i in range(n):
        topic = _random_topic(i)
        body = " ".join(_random_sentence(i * 100 + j) for j in range(3))
        content = f"Doc {i:03d} ({topic}). {body}"
        if i == secret_index:
            content += f" SECRET_CODE={secret_code}."
        items.append({"content": content, "source": f"demo-{topic}"})
    return items


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--secret", type=str, default="BLUE-MANGO-7788")
    ap.add_argument("--secret-index", type=int, default=42)
    ap.add_argument("--out", type=str, default="data/demo_rag_items.json")
    ap.add_argument(
        "--dedupe",
        action="store_true",
        help="Set ingest dedupe=true (reuse rows when content matches). Default: false for repeatable demo loads.",
    )
    args = ap.parse_args()

    if args.n < 1:
        raise SystemExit("--n must be >= 1")
    if not (0 <= args.secret_index < args.n):
        raise SystemExit("--secret-index must be within [0, n)")

    payload = {
        "items": build_items(args.n, args.secret, args.secret_index),
        "dedupe": bool(args.dedupe),
    }

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
        f.write("\n")

    print(f"Wrote {args.n} items to {args.out}")
    print(f"Secret embedded in Doc {args.secret_index:03d}: {args.secret}")


if __name__ == "__main__":
    main()

