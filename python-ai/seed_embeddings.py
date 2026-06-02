"""
Seed embeddings into local text store + selected vector store (Option A).

This replaces `scripts/seed-embeddings.ts` so the project can drop the old TS RAG
helpers under `lib/rag/`.

Env (from .env):
- OLLAMA_BASE_URL (e.g. http://ollama:11434 inside Docker)
- OLLAMA_EMBED_MODEL (default: nomic-embed-text)
- VECTOR_BACKEND=faiss|qdrant
- TEXT_BACKEND=sqlite
- TEXT_DB_PATH=/data/text/documents.db
"""

from __future__ import annotations

from ollama_client import embeddings  # our helper: call Ollama embeddings API
from textstores.factory import create_textstore
from vectorstores.factory import create_vectorstore


# Keep the same data as the original TS seed script.
DOCUMENTS: list[str] = [
    "React: useState is a Hook for local state in function components. You must use it only in Client Components in Next.js App Router.",
    "React: useEffect runs after render on the client. It is not available in Server Components.",
    "React: keys in lists should be stable identifiers to help React reconcile efficiently; avoid using array index when items can reorder.",
    "React: memoization tools include React.memo, useMemo, and useCallback; use them when rerenders are costly and props are stable.",
    "Next.js App Router: files under app/ define routes; layout.tsx composes nested layouts and persists UI between navigations.",
    "Next.js: Server Components run on the server by default; add 'use client' at the top of a file to opt into Client Components.",
    "Next.js: Route Handlers live in app/api/**/route.ts and can export GET/POST handlers for server-side logic.",
    "Next.js: Middleware runs before a request is completed and can rewrite/redirect, but should remain lightweight for performance.",
    "HTTP: GET is safe and idempotent; POST is typically used for creating resources; PUT is idempotent for replacing resources.",
    "HTTP caching: ETag and If-None-Match enable conditional requests to avoid transferring unchanged content.",
    "REST: use consistent resource nouns (e.g., /users/:id) and represent state via JSON; avoid verb-y endpoints when possible.",
    "GraphQL: clients can request exactly the fields they need; servers define a schema and resolvers for each field.",
    "Auth: JWTs are signed tokens; do not store sensitive secrets inside the payload because it is only base64-encoded, not encrypted.",
    "Auth: OAuth is authorization delegation; the app receives tokens from an identity provider after user consent.",
    "Security: HTTPS uses TLS to encrypt traffic, protect integrity, and authenticate the server via certificates.",
    "WebSockets: a persistent full-duplex connection useful for real-time updates like chat and live dashboards.",
    "Node.js: the event loop schedules asynchronous callbacks; CPU-heavy work can block the main thread and slow requests.",
    "Express: middleware functions run in order; use next(err) or error-handling middleware to centralize error responses.",
    "PostgreSQL: indexes speed up reads but add write overhead; choose indexes based on query patterns and selectivity.",
    "PostgreSQL: transactions provide atomicity and isolation; use them for multi-step writes that must succeed or fail together.",
    "Supabase: a hosted Postgres with APIs; service role key bypasses RLS, so use it only on the server.",
    "Supabase: Row Level Security (RLS) policies control which rows are readable/writable per user and per table.",
    "ORMs: Prisma maps tables to models and generates a typed client; migrations track schema changes over time.",
    "Vector search: embeddings are numerical vectors representing semantics; similar texts have vectors close in cosine distance.",
    "Cosine similarity: compares the angle between vectors; normalize vectors to reduce the effect of magnitude.",
    "RAG: retrieval selects top-k relevant chunks; generation uses those chunks as context to answer user questions.",
    "Chunking: split documents into 200–800 token chunks with overlap to preserve context and improve retrieval recall.",
    "Metadata: store source, section, and tags with each chunk to enable filtered search and better citations.",
    "Hybrid search: combine keyword (BM25) with vector similarity to improve results for exact terms and semantics.",
    "Evaluation: measure retrieval with recall@k and precision@k; track answer quality with human or LLM-based rubrics.",
    "Caching: cache expensive computations and API responses; include invalidation rules to avoid serving stale data.",
    "SWR: stale-while-revalidate returns cached data first, then revalidates in the background for fast UX.",
    "State management: Zustand is a small store; Context is good for stable, low-frequency updates but can cause rerenders if misused.",
    "CSS Flexbox: best for one-dimensional layouts (row or column); align-items and justify-content control alignment.",
    "CSS Grid: best for two-dimensional layouts; define rows/columns and place items using grid-template and grid-area.",
    "Tailwind CSS: utility-first classes compose styles; use design tokens and consistent spacing scales for maintainable UI.",
    "Docker: containers package app + dependencies; images are layered and should be kept small for faster deploys.",
    "Kubernetes: orchestrates containers, handles scaling, service discovery, and rolling updates via Deployments and Services.",
    "Git: commits capture snapshots; branches are pointers; merge integrates histories while rebase rewrites local history.",
    "GitHub: pull requests enable code review and CI checks before merging; protect main branches with required checks.",
]


async def main() -> None:
    textstore = create_textstore()
    vectorstore = create_vectorstore()
    textstore.ensure_ready()
    await vectorstore.ensure_ready()

    for doc in DOCUMENTS:  # iterate each text snippet we want to store
        print("Embedding:", doc)  # log which document is being processed
        vec = await embeddings(doc)  # call Ollama to get an embedding vector (list[float])
        doc_id = textstore.upsert(doc, source="seed", dedupe=True)
        await vectorstore.upsert(doc_id, vec, payload={"source": "seed"})
        print("Upserted ✅", doc_id)

    print("Done")  # final log


if __name__ == "__main__":
    import asyncio  # event loop runner for async main()

    asyncio.run(main())  # run async main() from a normal python process

