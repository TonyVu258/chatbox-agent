from __future__ import annotations

import os
import sqlite3
import uuid
from pathlib import Path

from textstores.base import TextDocument, TextStore


class SqliteTextStore(TextStore):
    def __init__(self) -> None:
        self._path = Path(os.getenv("TEXT_DB_PATH", "/data/text/documents.db"))

    def ensure_ready(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(str(self._path)) as conn:
            conn.execute(
                """
                create table if not exists documents (
                  id text primary key,
                  content text not null,
                  source text
                )
                """
            )

    def upsert(self, content: str, source: str | None = None, *, dedupe: bool = True) -> str:
        self.ensure_ready()
        content = str(content)
        with sqlite3.connect(str(self._path)) as conn:
            if dedupe:
                row = conn.execute(
                    "select id from documents where content = ?",
                    (content,),
                ).fetchone()
                if row and row[0]:
                    return str(row[0])
            doc_id = str(uuid.uuid4())
            conn.execute(
                "insert into documents (id, content, source) values (?,?,?)",
                (doc_id, content, source),
            )
            conn.commit()
            return doc_id

    def get_many(self, doc_ids: list[str]) -> dict[str, TextDocument]:
        self.ensure_ready()
        if not doc_ids:
            return {}
        placeholders = ",".join("?" for _ in doc_ids)
        sql = f"select id, content, source from documents where id in ({placeholders})"
        with sqlite3.connect(str(self._path)) as conn:
            rows = conn.execute(sql, tuple(doc_ids)).fetchall()
        out: dict[str, TextDocument] = {}
        for doc_id, content, source in rows:
            out[str(doc_id)] = TextDocument(doc_id=str(doc_id), content=str(content), source=source)
        return out

    def count(self) -> int:
        self.ensure_ready()
        with sqlite3.connect(str(self._path)) as conn:
            row = conn.execute("select count(1) from documents").fetchone()
        return int(row[0] if row else 0)

