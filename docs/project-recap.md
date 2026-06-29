# Project Recap — Chatbox AI Engineer Learning Path

> Summary of everything Tony has built and learned in the `chatbox` project as of **15 Jun 2026**.
> Use this as a map for interview prep, onboarding new contributors, or refreshing memory after a break.

---

## TL;DR

The project started as a Next.js chat UI calling a local Ollama LLM. It has since grown into a **full-stack AI Engineer playground**:

- **3 vector DB backends** (FAISS / Qdrant / Milvus) selectable via env var
- **5 web crawlers** that collected ~1,200 docs from Weaviate, Milvus, HuggingFace, Pinecone, Viblo
- **Data pipeline**: chunk → embed → index → 6,917 chunks indexed in Milvus
- **Agent loop** with 3 tools (calculator, time, ragSearch)
- **Eval framework** built on DeepEval for LLM-as-judge benchmarks
- **3 deep-dive labs** into Milvus internals (segments, indexes, consistency)
- **2 admin UIs**: Attu (Milvus) and Open WebUI (Ollama chat)

```mermaid
flowchart LR
    subgraph User
        UI[Next.js UI<br/>:3300]
        OWUI[Open WebUI<br/>:8082]
        ATTU[Attu<br/>:8080]
    end

    subgraph Backend
        NEXT[Next.js API]
        PY[python-ai<br/>FastAPI :8001]
    end

    subgraph LLM
        OL[Ollama<br/>llama3.2 + nomic-embed]
    end

    subgraph Vectors
        FAISS[FAISS local]
        QD[Qdrant :6333]
        MV[Milvus Standalone<br/>:19530<br/>+ etcd + MinIO]
    end

    UI --> NEXT --> PY --> OL
    OWUI --> OL
    ATTU --> MV
    PY --> FAISS
    PY --> QD
    PY --> MV
```

---

## 1. Infrastructure (Docker Compose)

**9 services** run in parallel, defined in `docker-compose.yml`:

| Service | Port | Role |
|---|---|---|
| `nextjs` | 3300 | Chat UI (React) |
| `python-ai` | 8001 | FastAPI backend (RAG + agent loop) |
| `ollama` | 11434 | Local LLM serving (GPU passthrough) |
| `qdrant` | 6333 | Tier-2 vector DB |
| `milvus-etcd` | 2379 | Milvus metadata store |
| `milvus-minio` | 9000/9001 | Milvus blob storage (S3-compatible) |
| `milvus` | 19530 | Tier-3 distributed vector DB |
| `attu` | 8080 | Milvus admin web UI |
| `open-webui` | 8082 | ChatGPT-like UI for Ollama |

**Volumes** — persistent data lives outside the repo, overridable by env:
- `CHATBOX_DATA_DIR=/mnt/data/chatbox` → faiss/, qdrant/, milvus/, open-webui/, text/
- `OLLAMA_DATA_DIR=/mnt/data/ollama` → models + state

**Resilience**: all services have `restart: unless-stopped` so they auto-recover after reboot.

---

## 2. Data Pipeline (`python-ai/scripts/crawl_articles/`)

Tony built the RAG pipeline from scratch (**no LangChain**) to truly understand each step:

```mermaid
flowchart LR
    A[5 Crawlers] --> B[raw_*.json<br/>~1,200 docs]
    B --> C[chunk_articles.py<br/>500 chars/50 overlap]
    C --> D[chunked.json<br/>6,917 chunks]
    D --> E[embed_and_index.py<br/>Ollama nomic-embed-text]
    E --> F[Milvus<br/>FLOAT_VECTOR 768d<br/>AUTOINDEX + COSINE]
```

### 5 crawlers + data sources

| File | Source | Docs | Format | Language |
|---|---|---|---|---|
| `fetch_weaviate.py` | weaviate.io `llms.txt` | ~50 | Markdown bundle | EN |
| `clone_milvus_docs.py` | milvus.io GitHub tarball | ~500 | MD with YAML frontmatter | EN |
| `crawl_hf_blog.py` | huggingface.co/blog sitemap | 100 | HTML → trafilatura extract | EN |
| `crawl_pinecone.py` | pinecone.io/learn | 50 | HTML scraping | EN |
| `crawl_viblo.py` | viblo.asia tag-paginated | 150 | HTML scraping | **VN** |

**Unified output schema** — every crawler emits the same JSON shape:
```json
{
  "source": "viblo",
  "scraped_at": "2026-06-10T...",
  "documents": [
    {
      "doc_id": "viblo_001",
      "source_tag": "viblo",
      "url": "...",
      "title": "...",
      "lang": "vi",
      "content": "..."
    }
  ]
}
```

### Chunk + Embed

- `chunk_articles.py`: fixed-size 500 chars + 50 overlap → 6,917 chunks
- `embed_and_index.py`: sequential embedding via Ollama (~10 min), batched inserts of 100 rows into Milvus
- Metric: **COSINE** (recommended for nomic-embed-text)
- Index: **AUTOINDEX** (resolves to HNSW under the hood for FLOAT_VECTOR in Standalone)

---

## 3. Vector DB Hierarchy

Code in `python-ai/vectorstores/` implements **3 tiers** behind a single `VectorStore` interface:

| Tier | Backend | File | When to use |
|---|---|---|---|
| **1: Library** | FAISS | `faiss_persist_store.py` | < 10K vectors, demo |
| **2: Server DB** | Qdrant | `qdrant_store.py` | 10K – 1M vectors |
| **3: Distributed** | Milvus | `milvus_store.py` | 1M+ vectors, multi-tenant |

Switch backends via the `VECTOR_BACKEND` env var, dispatched in `factory.py`. Full breakdown in `docs/vector-db-hierarchy.md`.

**TextStore** companion (`textstores/sqlite_store.py`): stores raw content for FAISS/Qdrant (since those backends don't store full payloads like Milvus does).

---

## 4. RAG Agent (`python-ai/`)

### Components

| File | Role |
|---|---|
| `main.py` | FastAPI entrypoint, REST endpoints `/chat`, `/rag/search` |
| `agent_logic.py` | Agent loop: call LLM → parse tool call → execute → feed result back |
| `rag_service.py` | Embed query → search vectors → resolve content from payload or textstore |
| `ollama_client.py` | Async client for Ollama `/api/chat` and `/api/embeddings` |
| `prompts.py` | System prompts for the agent (EN + VN) |

### 3 tools the agent can call

1. `calculator` — evaluate a math expression
2. `getCurrentTime` — UTC timestamp
3. `ragSearch` — semantic search on Milvus → return passages

### Tool result format (lesson learned)

Initially returned raw JSON, which made the LLM "lazy" — it just listed titles. Fix: format as plain-text content-first:
```
Tool result: Found 3 passage(s). Synthesize them to answer the user.

[1] (viblo, score=0.85)
<content>

Source: <title> — <url>
---
```

→ LLM now actually synthesizes an answer instead of listing.

---

## 5. Eval Framework (`python-ai/evals/`)

DeepEval integration to benchmark RAG quality:

| File | Role |
|---|---|
| `dataset.py` | Load benchmark questions |
| `evaluator.py` | Run the RAG pipeline against the test set |
| `deepeval/judge.py` | LLM-as-judge scoring (faithfulness, answer relevancy) |
| `deepeval/relevancy.py` | Context relevancy metric |
| `runner.py` | Orchestrate a full eval run |
| `run_evals.py` | CLI entrypoint |

→ Lets us measure whether the RAG system actually answers correctly, not just whether it retrieves the right docs.

---

## 6. Milvus Deep-Dive Labs (`python-ai/labs/milvus/`)

3 hands-built labs to understand Milvus internals — **not tutorials, real benchmarks against Tony's own data**.

### Lab 3A — Segments (`01_segments.py`)

Learn the **storage lifecycle**:
- Growing (in-memory) → Sealed (flushed to MinIO) → Indexed
- Force flush, observe state transitions
- MinIO storage layout: `insert_log/`, `delta_log/`, `stats_log/`, `index_files/`
- Tombstone delete behavior

### Lab 3B — Consistency Levels (`03_consistency.py`)

Benchmark all 4 consistency levels:

```
                immediate    +1s wait    +flush    hits
Strong          454.8ms      385.8ms     381.3ms   200/200
Session           3.8ms        3.3ms       3.6ms   200/200
Bounded           2.9ms        3.1ms       3.1ms   200/200  ← default
Eventually        2.7ms        2.5ms       2.6ms   200/200
```

**Insights**:
- Strong is ~130× slower (timestamp sync round-trip)
- On Standalone, all 4 levels behave nearly the same (single-process)
- Only true distributed Milvus shows clear divergence

### Lab 3C — Index Comparison (`02_indexes.py`)

FLAT vs HNSW on **two datasets**:

| Dataset | Build | Search | Recall |
|---|---|---|---|
| Random 5K | FLAT 4.7s, HNSW 4.5s | FLAT 4ms, HNSW 2ms | HNSW **31%** ⚠️ |
| Real 4.9K embeddings | FLAT 3.9s, HNSW 4.6s | FLAT 3.6ms, HNSW **5.6ms** | HNSW **100%** |

**Counterintuitive insights**:
- HNSW recall collapses on random data (no semantic clusters to navigate)
- HNSW is actually **slower** than FLAT when N < 10K (cache locality beats graph traversal)
- AUTOINDEX = HNSW = only shines at scale (> 100K vectors)

---

## 7. Existing Docs (`docs/`)

| File | Contents |
|---|---|
| `python-cho-nguoi-moi.md` | Python from scratch (VN) |
| `python-for-beginners.md` | Python from scratch (EN) |
| `vector-db-hierarchy.md` | 3 vector DB tiers + comparison benchmarks |
| `data-pipeline.md` | Raw data → LLM pipeline (11 stages, 6 categories) + interactive Canvas |
| `project-recap.md` | ← you are reading this |

---

## 8. Key Infrastructure Decisions (lessons learned)

| Decision | Reason |
|---|---|
| **AUTOINDEX** instead of explicit HNSW | Future-proof as data scales, Milvus picks the best option |
| **COSINE** everywhere | nomic-embed-text recommends it; safe default |
| **`restart: unless-stopped`** on all services | Auto-recovery after reboot |
| **`CHATBOX_DATA_DIR` outside the repo** | Persistent data doesn't pollute git |
| **Explicit MinIO `command:`** | Anonymous Docker volume bug had wiped data once |
| **Bounded consistency** (default) | Fast enough for RAG, no need for Strong |
| **Sequential embedding** (not parallel) | Ollama serializes internally; parallel doesn't help |
| **Plain-text tool result** (not JSON) | Small LLMs handle nested JSON poorly |

---

## 9. Bugs Hunted Down

| Bug | Root cause | Fix |
|---|---|---|
| `python-ai` crash at startup | `MilvusClient` eagerly connects, fails when Milvus is down | Restart policy + manual start of dependencies |
| Crawler script not found | `./scripts:/scripts:ro` mount was duplicated | Remove the redundant mount |
| MinIO data wiped after reboot | Missing `command:` → anonymous volume instead of the bind mount | Add `minio server /minio_data` directive |
| RAG returned empty results | `rag_service` read textstore, but the Milvus path never wrote to it | Read content directly from Milvus dynamic field payload |
| Agent "lazy" after ragSearch | JSON tool result confused small LLMs | Plain-text format + explicit prompt rule |
| Attu reported "Milvus not ready" | Pre-flight health check too strict | Disable "Check Health" in the Attu form |
| Medium.com scraping failed | Cloudflare TLS handshake block | Drop Medium, use HuggingFace blog instead |
| `gemma4:e2b` never responded | Broken model | Switch to `llama3.2:latest` |

---

## 10. Tech Stack (dependencies)

### Frontend
- Next.js 15 + React + TypeScript
- Tailwind CSS

### Backend (`python-ai/requirements.txt`)
```
fastapi, uvicorn[standard]
httpx, pydantic, numpy
faiss-cpu, qdrant-client, pymilvus
deepeval
trafilatura, beautifulsoup4, lxml
minio
```

### Infrastructure
- Docker + Docker Compose
- NVIDIA Container Toolkit (Ollama GPU)

### Models
- LLM: `llama3.2:latest` (chat)
- Embedding: `nomic-embed-text` (768-dim, **NOT** auto-normalized — magnitude ≈ 23)

---

## 11. Pending / Backlog

- [ ] **Lab 3D**: Partitions (logical sharding for filter performance)
- [ ] **`docs/milvus-deep-dive.md`**: consolidate 3A/3B/3C/3D into a master document
- [ ] **`docs/milvus-gotchas.md`**: capture the Docker volume bug and other pitfalls
- [ ] **Lazy init** for `MilvusStore` (deferred, low priority)
- [ ] **Hybrid search** (dense + sparse BM25 — Milvus 2.4+ feature)
- [ ] **Quantization lab** (BFLOAT16, FLOAT16, IVF-PQ) for memory optimization

---

## 12. Interview Talking Points

After building this project, Tony can answer in depth:

**RAG Engineering**:
- Full pipeline: crawl → chunk → embed → index → retrieve → synthesize
- Chunk size trade-off (why 500/50 overlap was chosen)
- Why plain-text beats JSON for tool results

**Vector DB Internals**:
- 3 tiers (library / server / distributed) and when to use each
- HNSW: hierarchical graph, M / efConstruction / ef parameters, O(log N) search
- FLAT vs HNSW: cache locality wins under 10K vectors
- Recall depends on data structure (random → 31%, real → 100%)

**Milvus-specific**:
- Architecture: etcd (metadata) + MinIO (blob) + Milvus (compute)
- Segment lifecycle: Growing → Sealed → Indexed
- Consistency levels: Strong (130× slower) vs Bounded (default)
- Metric types: L2 / IP / COSINE relationship when vectors are normalized

**Production Wisdom**:
- Docker volume gotchas (anonymous vs bind mount)
- Why benchmarks must use REAL embeddings (random data is misleading)
- Why AUTOINDEX is the right default (future-proof)
- LLM-as-judge eval with DeepEval

---

> Last updated: 15 Jun 2026.
> Next major milestone: finish Lab 3D and write `milvus-deep-dive.md` to wrap up the Milvus chapter.
