from __future__ import annotations

import os

from textstores.base import TextStore


def create_textstore() -> TextStore:
    backend = (os.getenv("TEXT_BACKEND") or "sqlite").strip().lower()
    if backend == "sqlite":
        from textstores.sqlite_store import SqliteTextStore

        return SqliteTextStore()
    raise ValueError(f"Unsupported TEXT_BACKEND={backend!r}")

