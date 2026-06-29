# Data Pipeline — From Raw Data to LLM

> End-to-end guide for RAG and agent systems: what happens to data before it reaches the LLM.
> Mapped to the **chatbox** project where code exists. For project-wide context see [project-recap.md](project-recap.md).
>
> **Interactive version**: open [data-pipeline.canvas.tsx](/home/tonyv/.cursor/projects/mnt-data-VSCode-Agents-chatbox/canvases/data-pipeline.canvas.tsx) beside this doc in Cursor.

---

## TL;DR

Every RAG system follows the same spine:

```
Raw Data → Ingestion → Cleaning → Transformation → Chunking
         → Metadata Enrichment → Embedding → Storage
         → Retrieval → Prompt Construction → LLM
```

**6 raw-data categories**, **11 pipeline stages**, **~15+ formats** — but only **one unified schema** matters downstream.

In chatbox: ~1,200 docs from 5 crawlers → 6,917 chunks → Milvus → agent `ragSearch` → `llama3.2`.

```mermaid
flowchart LR
    RawData[RawData] --> Ingestion
    Ingestion --> Cleaning
    Cleaning --> Transformation
    Transformation --> Chunking
    Chunking --> Metadata[MetadataEnrichment]
    Metadata --> Embedding
    Embedding --> Storage
    Storage --> Retrieval
    Retrieval --> Prompt[PromptConstruction]
    Prompt --> LLM
```



---

## Part A — The 11 Pipeline Stages

Each stage uses the same template: **What / Why / How / When / In chatbox**.

---

### Stage 0: Raw Data

**What** — The source artifact before any processing: bytes on disk, HTTP response body, DB row, API payload.

**Why** — Format determines which tools you need. Treating PDF like plain text silently destroys quality.

**How** — Classify into one of 6 categories (see Part B). Never skip classification.

**When** — Always the starting point. No exceptions.

**In chatbox** — 5 sources: Weaviate `llms.txt`, Milvus docs tarball, HF blog HTML, Pinecone HTML, Viblo HTML.

---

### Stage 1: Ingestion

**What** — Fetch or read raw bytes from the source into your system (download, crawl, DB export, file upload).

**Why** — Without reliable ingestion, the pipeline never runs. Failures here (timeouts, rate limits, auth) block everything downstream.

**How**


| Pattern         | Tools                              | Notes                                          |
| --------------- | ---------------------------------- | ---------------------------------------------- |
| Single HTTP GET | `httpx`, `requests`                | Set timeouts, User-Agent, `raise_for_status()` |
| Paginated crawl | `httpx` + loop + `time.sleep()`    | Respect `robots.txt`, dedupe URLs              |
| Sitemap-driven  | `xml.etree.ElementTree`            | Discover URLs without guessing paths           |
| GitHub tarball  | `httpx` + `tarfile` + `io.BytesIO` | One call, no git binary, no API rate limit     |
| DB export       | SQLAlchemy, `psql \copy`, pandas   | Batch by cursor for large tables               |
| File upload     | FastAPI `UploadFile`, S3 SDK       | Stream large files, don't load all into RAM    |


**When** — Batch (nightly crawl) for static corpora; streaming/real-time for chat logs and live feeds.

**In chatbox**


| Crawler                                                                            | Pattern                       |
| ---------------------------------------------------------------------------------- | ----------------------------- |
| `[fetch_weaviate.py](../python-ai/scripts/crawl_articles/fetch_weaviate.py)`       | Single GET → `llms.txt`       |
| `[clone_milvus_docs.py](../python-ai/scripts/crawl_articles/clone_milvus_docs.py)` | Tarball download + extract    |
| `[crawl_hf_blog.py](../python-ai/scripts/crawl_articles/crawl_hf_blog.py)`         | Sitemap → article URLs        |
| `[crawl_pinecone.py](../python-ai/scripts/crawl_articles/crawl_pinecone.py)`       | HTML pagination               |
| `[crawl_viblo.py](../python-ai/scripts/crawl_articles/crawl_viblo.py)`             | Multi-tag pagination + dedupe |


---

### Stage 2: Cleaning

**What** — Remove noise: HTML boilerplate, spam, encoding errors, empty pages, duplicate content.

**Why** — Garbage in = garbage out. Nav bars and cookie banners in embeddings pollute retrieval ("best cookie policy near Milvus docs").

**How**


| Technique            | Tool                           | Use for                           |
| -------------------- | ------------------------------ | --------------------------------- |
| Main-text extraction | `trafilatura`                  | HTML articles (best default)      |
| DOM parsing          | `BeautifulSoup` + `lxml`       | Custom selectors, link extraction |
| Min length filter    | `len(content) < N`             | Drop stub pages                   |
| Spam keyword filter  | string match                   | Defense-in-depth on crawled HTML  |
| Encoding fix         | `response.encoding`, `chardet` | Mixed EN/VN content               |
| Dedupe               | `set(urls)` or content hash    | Multi-tag / multi-source overlap  |
| Normalize whitespace | `re.sub(r'\s+', ' ', text)`    | PDF/OCR output                    |


**When** — Always for web/HTML. Optional for clean markdown/JSON. Critical for OCR/PDF.

**In chatbox** — Viblo: `SPAM_KEYWORDS`, `MIN_ARTICLE_CHARS=500`. HF/Pinecone: `trafilatura.extract()`. Milvus: filter by path prefix `site/en/`.

---

### Stage 3: Transformation

**What** — Convert heterogeneous inputs into **one unified document schema** every downstream step understands.

**Why** — Chunking, embedding, and storage assume a consistent shape. Without a contract, each crawler becomes a special case.

**How** — Define a canonical record:

```json
{
  "doc_id": "viblo_042",
  "source_tag": "viblo",
  "url": "https://viblo.asia/p/...",
  "title": "RAG là gì?",
  "lang": "vi",
  "content": "plain text body only"
}
```


| Source type                 | Transform step                                   |
| --------------------------- | ------------------------------------------------ |
| Markdown + YAML frontmatter | Parse `---` block → metadata dict + body         |
| HTML                        | trafilatura → plain `content` string             |
| CSV row                     | `f"{col_a}: {col_b}\n{col_c}"` → synthetic prose |
| PDF page                    | Extract text per page → concatenate              |
| Chat log                    | `Role: message\n` lines → single transcript      |


**When** — Always. This is the contract between ingestion and chunking.

**In chatbox** — All 5 crawlers write `raw_*.json` with identical `documents[]` shape under `/data/articles/`.

---

### Stage 4: Chunking

**What** — Split long documents into smaller units that fit the embedding model context and improve retrieval precision.

**Why** — A 10,000-char article embedded as one vector loses detail. A query about "HNSW parameters" may not match a doc about "Milvus architecture" if they're averaged into one vector.

**How**


| Strategy                      | Pros                                              | Cons                    |
| ----------------------------- | ------------------------------------------------- | ----------------------- |
| **Fixed-size char** (chatbox) | Simple, predictable, works EN+VN                  | May cut mid-sentence    |
| Sentence-based                | Respects boundaries                               | Variable chunk sizes    |
| Recursive (LangChain)         | Splits by `\n\n`, then `\n`, then space           | More complex            |
| Semantic                      | Embed sentences, merge by similarity              | Slow, needs extra model |
| Parent-child                  | Small chunks for search, large parent for context | Two-level storage       |


**Overlap** — 10% overlap (50 chars on 500) preserves context at boundaries. Without overlap, a concept split across two chunks may miss both.

**When** — Any document longer than ~500 tokens. Skip for already-short Q&A pairs.

**In chatbox** — `[chunk_articles.py](../python-ai/scripts/crawl_articles/chunk_articles.py)`: `CHUNK_SIZE=500`, `OVERLAP=50` → 6,917 chunks.

---

### Stage 5: Metadata Enrichment

**What** — Attach filterable, attributable fields beyond raw `content`: source, language, date, author, tenant, ACL.

**Why** — Retrieval without metadata = search entire corpus every time. Filters (`lang == "vi"`, `source_tag == "viblo"`) cut search space and improve relevance.

**How**


| Field                        | Purpose                       | Example                               |
| ---------------------------- | ----------------------------- | ------------------------------------- |
| `source_tag`                 | Filter by origin              | `viblo`, `milvus_docs`                |
| `lang`                       | Multilingual routing          | `vi`, `en`                            |
| `parent_doc_id`              | Link chunk → original doc     | `viblo_042_c003` → `viblo_042`        |
| `chunk_idx` / `total_chunks` | Reconstruct or expand context | 3 of 12                               |
| `url`, `title`               | Attribution in LLM answer     | "Source: RAG là gì? — viblo.asia/..." |
| `published_at`               | Recency boost                 | ISO 8601                              |
| `tenant_id`                  | Multi-tenant isolation        | Production SaaS                       |


**When** — Always attach at least `source` + `doc_id`. Add `lang` for multilingual. Add ACL fields before production multi-tenant.

**In chatbox** — Partial: `source_tag`, `lang`, `url`, `title`, `parent_doc_id`, `chunk_idx`. Missing: `author`, `published_at`, ACL.

---

### Stage 6: Embedding

**What** — Convert text chunk → dense float vector (e.g. 768 dimensions) that captures semantic meaning.

**Why** — Vector DB search compares meaning (direction in space), not keywords. "What is RAG?" matches "Retrieval-Augmented Generation" even without shared words.

**How**


| Decision            | Guidance                                                                                  |
| ------------------- | ----------------------------------------------------------------------------------------- |
| Model               | Match domain: `nomic-embed-text` for general text; `bge-`* for retrieval; CLIP for images |
| Metric              | Read model card: COSINE for nomic; IP if vectors pre-normalized                           |
| Batch vs sequential | Ollama serializes — parallel doesn't help locally                                         |
| Dimension           | Must match collection schema (`VECTOR_DIM=768`)                                           |
| Normalize?          | Check magnitude: nomic outputs ~23, NOT unit length → use COSINE not raw IP               |


**When** — Every chunk before storage. Re-embed entire collection when switching models.

**In chatbox** — `[embed_and_index.py](../python-ai/scripts/crawl_articles/embed_and_index.py)` + `[ollama_client.py](../python-ai/ollama_client.py)`: `nomic-embed-text`, 768-dim, COSINE.

---

### Stage 7: Storage

**What** — Persist vectors + metadata in a vector database (or library) for fast similarity search.

**Why** — In-memory lists don't scale. Production needs indexing (HNSW), durability, filtering, and concurrent reads.

**How**


| Backend | Tier        | When                          |
| ------- | ----------- | ----------------------------- |
| FAISS   | Library     | < 10K vectors, single process |
| Qdrant  | Server      | 10K – 1M, REST API            |
| Milvus  | Distributed | 1M+, multi-tenant, partitions |


**Key design**: co-locate vector + payload (Milvus dynamic fields) so retrieval doesn't need a second DB roundtrip.

**When** — After embedding. Choose backend by scale (see [vector-db-hierarchy.md](vector-db-hierarchy.md)).

**In chatbox** — Milvus collection `documents`: `doc_id` PK, `vector` FLOAT_VECTOR 768d, dynamic fields for content/title/url/lang. Also FAISS + Qdrant via `VECTOR_BACKEND`.

---

### Stage 8: Retrieval

**What** — Given a user query, embed it, search vector DB, return top-K most similar chunks.

**Why** — LLM context window is limited. Retrieval injects only relevant passages instead of the entire corpus.

**How**


| Parameter         | Typical value        | Trade-off                               |
| ----------------- | -------------------- | --------------------------------------- |
| `top_k`           | 3–10                 | More context vs noise + latency         |
| `metric_type`     | COSINE (match index) | Wrong metric = silent bad results       |
| `filters`         | `lang == "vi"`       | Pre-filter vs post-filter               |
| `score threshold` | e.g. > 0.7           | Drop low-confidence hits                |
| Hybrid            | dense + BM25 sparse  | Better keyword + semantic (Milvus 2.4+) |


**When** — Every RAG query. Tune `top_k` and filters per use case.

**In chatbox** — `[rag_service.py](../python-ai/rag_service.py)`: embed query → `vectorstore.query(top_k=3)` → resolve content from Milvus payload.

---

### Stage 9: Prompt Construction

**What** — Format retrieved passages into a structure the LLM can synthesize from (not just list).

**Why** — Raw JSON tool results confuse small LLMs — they latch onto short `title` fields and ignore `content`. Format matters as much as retrieval quality.

**How**

```
Tool result: Found 3 passage(s). Synthesize them to answer the user.

[1] (viblo, score=0.85)
<passage content>

Source: RAG là gì? — https://viblo.asia/p/...
---
```


| Rule                   | Reason                                          |
| ---------------------- | ----------------------------------------------- |
| Content before title   | LLM reads what matters first                    |
| Truncate long passages | Stay within context budget (~600 chars/passage) |
| Explicit instruction   | "Synthesize, do not list titles"                |
| Attribution            | Reduces hallucination, enables citations        |


**When** — Always between retrieval and LLM. Never dump raw JSON to small models.

**In chatbox** — `[agent_logic.py](../python-ai/agent_logic.py)` `_format_rag_result()` + `[prompts.py](../python-ai/prompts.py)` synthesis rule.

---

### Stage 10: LLM

**What** — Large language model reads system prompt + user query + retrieved context → generates answer.

**Why** — Retrieval alone doesn't answer questions — it only finds relevant text. The LLM synthesizes, summarizes, and responds in natural language.

**How**


| Concern        | Guidance                                                   |
| -------------- | ---------------------------------------------------------- |
| Model size     | 3B (llama3.2) OK for simple RAG; 7B+ for complex synthesis |
| Context window | Fit passages + history + system prompt                     |
| Temperature    | Low (0.1–0.3) for factual RAG; higher for creative         |
| Agent loop     | Tool call → result → second LLM pass for final answer      |


**When** — Final step. Everything upstream exists to make this step accurate.

**In chatbox** — Ollama `llama3.2:latest`, agent loop in `agent_logic.py`, max a few tool-call iterations.

---

## Part B — 6 Raw Data Categories

### 1. Plain Text — Easy


| Format    | Examples              | Ingestion         | Cleaning                   | Notes                            |
| --------- | --------------------- | ----------------- | -------------------------- | -------------------------------- |
| `.txt`    | README, notes         | `open()`          | Minimal                    | UTF-8 encoding                   |
| `.md`     | Docs, blogs           | `open()` or HTTP  | Strip frontmatter optional | Milvus docs use YAML frontmatter |
| Chat logs | Slack export, Discord | JSON lines or CSV | Filter system messages     | One session = one doc            |
| App logs  | `access.log`          | Tail / batch read | Parse timestamp + message  | Usually not for RAG              |


**Python stack**: `pathlib`, `open(encoding="utf-8")`

**In chatbox**: Weaviate `llms.txt` (markdown bundle), Milvus `.md` files from tarball.

---

### 2. Structured Data — Medium


| Format     | Examples               | Ingestion               | Transformation               |
| ---------- | ---------------------- | ----------------------- | ---------------------------- |
| JSON       | API responses, exports | `json.load()`           | Map keys → unified schema    |
| CSV        | Product catalog, FAQs  | `pandas.read_csv()`     | Row → synthetic prose string |
| DB records | PostgreSQL rows        | SQLAlchemy cursor       | `SELECT` → JSON records      |
| Parquet    | Analytics tables       | `pandas.read_parquet()` | Column selection + stringify |


**Python stack**: `pandas`, `json`, `SQLAlchemy`, `pyarrow`

**Pitfall**: Embedding raw JSON `{"id": 1, "name": "foo"}` is worse than `"Product: foo (id=1)"` — always stringify to natural language before embedding.

**In chatbox**: Not built. Crawlers output JSON, but source data is not CSV/DB.

---

### 3. Semi-Structured — Medium


| Format           | Examples                 | Ingestion         | Cleaning                    |
| ---------------- | ------------------------ | ----------------- | --------------------------- |
| HTML             | Blog posts, docs         | HTTP GET          | trafilatura / BeautifulSoup |
| XML              | Sitemaps, RSS, SOAP      | `ElementTree`     | XPath / tag selection       |
| YAML frontmatter | Jekyll, Hugo, Docusaurus | Regex `---...---` | Parse metadata + body split |


**Python stack**: `trafilatura`, `BeautifulSoup`, `lxml`, `xml.etree.ElementTree`, `PyYAML`

**Pitfall**: `response.text` vs `response.content` — always know your encoding. JavaScript-rendered SPAs need Playwright, not httpx alone.

**In chatbox**: HTML (Viblo, HF, Pinecone), YAML frontmatter (Milvus docs), XML sitemaps (HF blog).

---

### 4. Unstructured — Hard


| Format | Examples                 | Ingestion               | Cleaning                         |
| ------ | ------------------------ | ----------------------- | -------------------------------- |
| PDF    | Reports, papers, manuals | `PyMuPDF`, `pdfplumber` | OCR if scanned; fix column order |
| DOCX   | Word documents           | `python-docx`           | Strip headers/footers            |
| PPTX   | Slides                   | `python-pptx`           | One slide = one chunk candidate  |


**Python stack**: `PyMuPDF (fitz)`, `pdfplumber`, `python-docx`, `unstructured.io` (all-in-one)

**Pitfalls**:

- Scanned PDF = image → needs OCR (Tesseract, Azure DI)
- Tables in PDF → lose structure without specialized parsers
- Multi-column layout → text order scrambled

**In chatbox**: Not built.

---

### 5. Multimedia — Very Hard


| Format | Pipeline difference              | Embedding model               |
| ------ | -------------------------------- | ----------------------------- |
| Image  | Extract / caption first          | CLIP, SigLIP, LLaVA           |
| Audio  | Transcribe first                 | Whisper → text embed          |
| Video  | Sample frames + transcribe audio | CLIP frames + Whisper + merge |


**Flow for multimodal RAG**:

```
Image → CLIP vector (512/768d)     → image collection
Audio → Whisper → text → embed   → text collection (or separate)
Video → frames + transcript      → dual index or fused embedding
```

**Python stack**: `openai-whisper`, `transformers` (CLIP), `ffmpeg-python`

**In chatbox**: Not built. Text-only RAG.

---

### 6. Web Content — Medium to Hard

Web is not just HTML — it's a family of acquisition patterns:


| Pattern              | Example in chatbox     | Tools                          |
| -------------------- | ---------------------- | ------------------------------ |
| Single AI-ready file | Weaviate `llms.txt`    | `httpx.get()`                  |
| GitHub tarball       | Milvus docs repo       | `httpx` + `tarfile`            |
| Sitemap crawl        | HuggingFace blog       | `ElementTree` + article scrape |
| Tag pagination       | Viblo 8 tags × 3 pages | `BeautifulSoup` + dedupe       |
| HTML pagination      | Pinecone learn         | Link following                 |
| RSS/Atom             | Not built              | `feedparser`                   |
| REST API             | Not built              | `httpx` + auth headers         |


**Production concerns**: rate limiting (`time.sleep(2)`), User-Agent, `robots.txt`, retries, idempotent writes, TLS blocks (Medium.com dropped for this reason).

**In chatbox**: 5 of 7 patterns implemented.

---

## Part C — Visual Paths by Data Type

### Tony's path (Viblo article — built end-to-end)

```mermaid
flowchart LR
    A[Viblo HTML page] --> B[httpx GET]
    B --> C[trafilatura extract]
    C --> D[raw_viblo.json]
    D --> E[chunk 500/50]
    E --> F[nomic-embed-text]
    F --> G[Milvus documents]
    G --> H[ragSearch top_k=3]
    H --> I[plain-text passages]
    I --> J[llama3.2 answer]
```



### PDF path (theory — not built)

```mermaid
flowchart LR
    A[PDF file] --> B[PyMuPDF extract]
    B --> C[OCR if scanned]
    C --> D[page text cleanup]
    D --> E[unified JSON schema]
    E --> F[semantic or fixed chunk]
    F --> G[embed + store]
    G --> H[retrieve + prompt + LLM]
```



### Multimedia path (theory — not built)

```mermaid
flowchart LR
    A[Video file] --> B[ffmpeg frames]
    A --> C[Whisper transcript]
    B --> D[CLIP embed frames]
    C --> E[text embed transcript]
    D --> F[multimodal index]
    E --> F
    F --> G[fused retrieval]
    G --> H[LLM with image+text context]
```



---

## Part D — Type × Stage Difficulty Matrix

Legend: **E** = Easy, **M** = Medium, **H** = Hard, **VH** = Very Hard, **—** = N/A


| Stage          | Plain | Structured | Semi-struct | Unstructured | Multimedia | Web |
| -------------- | ----- | ---------- | ----------- | ------------ | ---------- | --- |
| Ingestion      | E     | M          | M           | H            | VH         | M–H |
| Cleaning       | E     | M          | M           | H            | VH         | M   |
| Transformation | E     | M          | M           | H            | H          | M   |
| Chunking       | E     | M          | M           | H            | H          | M   |
| Metadata       | E     | E          | M           | M            | H          | M   |
| Embedding      | E     | E          | E           | E            | H          | E   |
| Storage        | E     | E          | E           | E            | H          | E   |
| Retrieval      | E     | E          | E           | E            | H          | E   |
| Prompt         | E     | E          | E           | E            | H          | E   |
| LLM            | E     | E          | E           | E            | H          | E   |


Complexity usually enters at **Ingestion + Cleaning** for hard types. Stages 6–10 are similar once you have clean text (or specialized multimodal embeddings).

---

## Part E — Learning Sequence (4 sessions × ~30 min)

### Session 1 — Pipeline overview

- Read this doc Part A (11 stages)
- Open the Canvas, click each pipeline node
- Map stages to files in `python-ai/scripts/crawl_articles/`

### Session 2 — What you built (plain + semi-structured + web)

- Trace one Viblo article through all 11 stages
- Compare `fetch_weaviate.py` (easiest) vs `crawl_viblo.py` (hardest)
- Run: `chunk_articles.py` → inspect `chunked.json` structure

### Session 3 — Structured + unstructured (theory)

- Study Part B sections 2 and 4
- Understand why CSV rows must become prose before embedding
- Learn PDF pitfalls (OCR, tables, column order)
- Tools: pandas, PyMuPDF, unstructured.io

### Session 4 — Multimedia + production

- Study Part B section 5 and multimodal flow diagram
- Understand when text-only RAG is enough vs when you need CLIP/Whisper
- Review metadata gaps (author, date, ACL) for production readiness

---

## Part F — Interview Cheat Sheet

### "Walk me through a RAG data pipeline"

> I built a full pipeline in a Dockerized chatbox project. Five crawlers ingest ~1,200 documents from Weaviate, Milvus docs, HuggingFace blog, Pinecone learn, and Viblo (Vietnamese). Each crawler normalizes to a unified JSON schema with doc_id, title, url, lang, and content. A chunking step splits docs into 500-character windows with 50-char overlap, producing 6,917 chunks. Each chunk is embedded with nomic-embed-text (768-dim, COSINE) via Ollama and stored in Milvus with metadata as dynamic fields. At query time, the agent embeds the user question, retrieves top-3 chunks, formats them as plain-text passages (not JSON — small LLMs list titles if you give them JSON), and passes them to llama3.2 for synthesis.

### "How do you handle PDF vs HTML?"


|               | HTML (web)                  | PDF                               |
| ------------- | --------------------------- | --------------------------------- |
| Extraction    | trafilatura / BeautifulSoup | PyMuPDF / pdfplumber              |
| Main risk     | Boilerplate nav/footer      | Scanned pages need OCR            |
| Cleaning      | Main-text extraction        | Fix reading order, table handling |
| Chunking      | Fixed or semantic           | Often page-based first            |
| Embedding     | Same text model             | Same text model (after extract)   |
| Extra tooling | httpx, rate limits          | OCR, unstructured.io              |


### "What would you add for production?"

- PDF + CSV loaders for internal docs
- `published_at` and `author` metadata for recency ranking
- Semantic chunking for long technical docs
- Hybrid dense + sparse (BM25) search in Milvus 2.4+
- Eval pipeline (already have DeepEval skeleton) with faithfulness metrics
- Normalize vectors or stick with COSINE if using nomic-embed-text (magnitude ≈ 23, not unit length)

---

## Built vs Not Built (chatbox)


| Category                           | Status    | Files                                                     |
| ---------------------------------- | --------- | --------------------------------------------------------- |
| Plain text (md, llms.txt)          | Built     | `fetch_weaviate.py`, `clone_milvus_docs.py`               |
| Semi-structured (HTML, YAML)       | Built     | `crawl_viblo.py`, `crawl_hf_blog.py`, `crawl_pinecone.py` |
| Web (sitemap, tarball, pagination) | Built     | All crawlers                                              |
| Structured (CSV, DB)               | Not built | —                                                         |
| Unstructured (PDF, DOCX)           | Not built | —                                                         |
| Multimedia (image, audio, video)   | Not built | —                                                         |
| Chunk → Embed → Store              | Built     | `chunk_articles.py`, `embed_and_index.py`                 |
| Retrieve → Prompt → LLM            | Built     | `rag_service.py`, `agent_logic.py`                        |


---

> Last updated: 15 Jun 2026.
> Companion: [project-recap.md](project-recap.md) | Interactive: [data-pipeline.canvas.tsx](/home/tonyv/.cursor/projects/mnt-data-VSCode-Agents-chatbox/canvases/data-pipeline.canvas.tsx)

