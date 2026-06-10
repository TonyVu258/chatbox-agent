# Python Files Guide (for non-developers)

This document explains every Python file in the **chatbox** project in plain language. After reading it, you should be able to picture "who does what" when a user asks a question.

## The analogy: A smart library staffed by AI

Imagine this project as **a smart library** with the following staff:

- A **reception desk** that greets every visitor and accepts requests.
- A **head librarian** who decides whether to answer from memory or go look something up.
- A **research assistant** who runs into the stacks to find relevant books.
- **Two storage rooms**: one for **book contents** and one for **smart indexes** (so books can be found by meaning, not just by title).
- A **translator** who phones the **AI expert** (Ollama) when an answer needs to be written.
- A **quality inspection team** who periodically run scripted exam questions to check the whole library still works.

Each Python file corresponds to one of these "staff members".

```mermaid
flowchart LR
  Visitor["Visitor asks"] --> Reception["Reception desk<br/>main.py"]
  Reception --> Head["Head librarian<br/>agent_logic.py"]
  Head -->|"if a lookup is needed"| Research["Research assistant<br/>rag_service.py"]
  Research --> TS["Book-content room<br/>textstores/"]
  Research --> VS["Smart-index room<br/>vectorstores/"]
  Head -->|"ask AI to draft the reply"| Translator["Translator<br/>ollama_client.py"]
  Translator --> LLM["AI expert<br/>(Ollama, external)"]
  Head --> Visitor
```

---

## Part 1 — The path of a question (4 core files)

### `python-ai/main.py` — Reception desk

**Role:** The **only door** the outside world touches. When the chat UI sends a question to the Python server, it always passes through this file first.

**What it does:**

- Opens a few service windows (called **endpoints** in web speak):
  - `/health` — "Are you alive?" — basic up-check.
  - `/agent` — "Here is a question, please answer" — normal mode, returns the full reply once ready.
  - `/agent/stream` — "Answer word-by-word, don't make me wait" — streaming mode, shows tokens as the AI writes.
  - `/admin/ingest` — "Add these documents to the library."
  - `/rag/search` — "Find me books related to this question" — retrieval only, no AI draft.
  - `/debug/state` — "How many documents are currently in storage?" — for debugging.
- When the server starts up, it wakes both storage rooms (`textstore.ensure_ready()` + `vectorstore.ensure_ready()`) so the first visitor can be served immediately.

**Why this is one separate file:** The receptionist never answers questions herself; she just **routes** to the right staff member. Keeping the receptionist thin means we can change how answers are produced without touching the front door.

### `python-ai/agent_logic.py` — Head librarian

**Role:** The **brain** of the library. When a question arrives, the head librarian decides three things:

1. Do I need to look anything up, or do I already know the answer?
2. If a lookup is needed, which tool should I use? (Three tools available: calculator, clock, document search.)
3. Do I have enough information yet, or should I look up more?

**How it works (loop):**

```mermaid
flowchart LR
  Q["Question"] --> Step1["Ask the AI to think"]
  Step1 -->|"AI says: I need tool X"| Tool["Run tool X"]
  Tool -->|"Result"| Step1
  Step1 -->|"AI says: I have enough"| Ans["Reply to the visitor"]
```

The loop runs at most **5 steps** to prevent the AI from getting stuck. It also has **anti-loop protection**: if the AI calls the same tool with the same arguments twice, it stops and reports an error.

**The three tools the librarian can use:**

| Tool | When | Returns |
|------|------|---------|
| `calculator` | The question involves arithmetic | The numeric result |
| `getCurrentTime` | Asking for the current time | UTC time as a string |
| `ragSearch` | Asking about knowledge in the library | A list of relevant text snippets |

**Two flavours live in this file:**

- `run_agent(...)` — runs to completion in one shot, returns the final answer.
- `run_agent_stream(...)` — runs while broadcasting every step as **event messages** (think of a live radio commentary). This is the version the chat UI uses to display tokens as they come, and the version the inspection team listens to.

### `python-ai/ollama_client.py` — Translator

**Role:** Our library has **no AI built in**. The real AI is a separate service named **Ollama** running on a different machine (or a different container). This translator is the one who **places the phone call** to Ollama, uses the exact syntax Ollama understands, and brings the answer back.

**Three main functions:**

- `embeddings(text)` — sends Ollama a piece of text, gets back a **list of numbers** (called an embedding vector). That list is the "meaning fingerprint" of the text. Two texts whose fingerprints are close together have similar meaning. This is the key to semantic search.
- `chat(messages)` — sends the full conversation to Ollama and waits for the complete reply.
- `chat_stream(messages)` — sends the conversation and receives the reply **token by token** instead of waiting for the whole thing (just like watching ChatGPT type one character at a time).

**Configuration via environment variables:**

- `OLLAMA_BASE_URL` — Ollama's address (default `http://ollama:11434` when running under Docker).
- `OLLAMA_EMBED_MODEL` — model for fingerprints (default `nomic-embed-text`).
- `OLLAMA_CHAT_MODEL` — model for chatting (default `llama3.2`).
- `OLLAMA_TIMEOUT_S` — give up after this many seconds (default 30).

### `python-ai/rag_service.py` — Research assistant

**Role:** When the head librarian decides "this needs a lookup", this assistant runs off to find books. This is the **heart of RAG** (Retrieval-Augmented Generation = "answers grounded in retrieved context").

**The 5-step routine:**

1. Receive the question, clean it up (strip leading/trailing whitespace).
2. Ask the translator (`ollama_client.embeddings`) to convert the question into a **meaning fingerprint**.
3. Hand that fingerprint to the smart-index room (`vectorstore.query`) to find the **top-K closest book IDs** by meaning.
4. Take that list of IDs to the content room (`textstore.get_many`) to fetch the **actual text**.
5. Return two shapes of the result:
   - `results: list[str]` — text only, used by the head librarian to feed back to the AI.
   - `hits: list[dict]` — the rich shape with book ID, similarity score, and source tag. Used by the inspection team and any debug UI.

**Why two storage rooms?** The smart-index room (vector store) is only good at "find by meaning". The content room (text store) is only good at "look up by ID". Split responsibilities means each room can excel at its one job. If we ever swap the vector store (say, from FAISS to Qdrant), the content room is unaffected.

---

## Part 2 — The two storage rooms

### Book contents — `textstores/`

#### `textstores/base.py` — The blueprint

**Role:** This is not a real room. It is the **design blueprint** describing what compartments any content room **must** have:

- `ensure_ready()` — make the room ready (create the file if missing).
- `upsert(content, source, dedupe)` — put a book in, return its ID.
- `get_many(ids)` — fetch several books at once.
- `count()` — count total books.

This blueprint lets us **swap the real room** (say, SQLite to Postgres) without the rest of the library noticing.

#### `textstores/sqlite_store.py` — The paper-file cabinet

**Role:** The **real** content room, using **SQLite** — a very common "document cabinet" that stores everything in a single file (default `documents.db`).

**Layout:** A table named `documents` with three columns:

- `id` — the book's identifier (a UUID like `abc-123-def-...`).
- `content` — the book content (the text).
- `source` — where it came from (e.g. `seed`, `demo-jwt`).

**Special trick — `dedupe`:** When inserting a book, by default the room checks "is there already a book with exactly this content?". If yes, it returns the existing ID instead of creating a duplicate. Pass `dedupe=False` to disable this (useful when you intentionally want repeated demo loads).

#### `textstores/factory.py` — The room selector switch

**Role:** Decides **which type of content room to instantiate** based on the `TEXT_BACKEND` environment variable. Today only `sqlite` is implemented, but the structure makes it easy to add `postgres`, `mysql`... later without touching call sites.

### Smart indexes — `vectorstores/`

#### `vectorstores/base.py` — The vector blueprint

Same idea as `textstores/base.py`: a **blueprint** that any smart-index room must follow — `upsert`, `delete`, `query`, `ensure_ready`. Each `query` returns a list of `VectorHit` (ID + similarity score).

#### `vectorstores/faiss_persist_store.py` — Vector storage on disk

**Role:** Uses Facebook's **FAISS** library to store all the "meaning fingerprints" **on the hard drive** (the `index.bin` file).

**How it works:**

- On `upsert`, it normalises the incoming vector (rescales it to length 1), appends it to the FAISS index, and writes the index back to disk.
- On `query`, it normalises the query vector and asks FAISS for the top-K nearest neighbours (inner-product search = cosine similarity when both sides are normalised).
- `delete` removes a vector by rebuilding the index without it (FAISS doesn't support in-place deletion).

**Pros:** Fast, lightweight, runs in the same container as the API.  
**Cons:** Each update rewrites the whole index file — not ideal at massive scale.

#### `vectorstores/qdrant_store.py` — Purpose-built vector database

**Role:** An advanced alternative using **Qdrant** — a dedicated vector database service running in its own container.

**When to use:** When the dataset is large (millions of vectors), or you need parallel queries, or rich metadata filtering.

**How to switch:** Set `VECTOR_BACKEND=qdrant` in `.env`; the system automatically uses Qdrant instead of FAISS.

#### `vectorstores/factory.py` — The vector room selector switch

Mirrors `textstores/factory.py`: reads `VECTOR_BACKEND` and creates either a `FaissPersistStore` or a `QdrantStore`.

---

## Part 3 — Seeding initial knowledge

### `python-ai/seed_embeddings.py` — Loading the starter textbook

**Role:** When the library first opens its doors, the shelves are empty. This file contains **about 40 real knowledge snippets** about React, Next.js, JWT, Postgres, Docker... — the library's "intro textbook".

**When you run it** (`python -m seed_embeddings`), for each snippet it:

1. Asks Ollama to build a meaning fingerprint.
2. Puts the text into the content room, gets a book ID.
3. Puts the fingerprint into the index room, tied to the same ID.

Afterwards the library has enough vocabulary to answer the basic technical questions.

---

## Part 4 — The quality inspection team (`evals/`)

The folder `python-ai/evals/` contains **6 files** that form the AI quality-check system. Each time you run `npm run eval`, the inspection team writes an exam, asks the library, grades the answers, and reports.

### `evals/__init__.py` — The team nameplate

Just a file that marks "this is a sub-module". Minimal content.

### `evals/types.py` — The form templates

**Role:** Defines the **form types** the inspection team uses:

- `EvalCase` — the exam paper (one question + expected answer keywords).
- `AgentRunResult` — the observation sheet after running one exam (final answer, tools used, books retrieved, duration).
- `EvalResult` — the grade sheet (Pass/Fail + which keywords matched).
- `Summary` — the end-of-session aggregate report.

This file is **blank stationery**, no behaviour.

### `evals/dataset.py` — The sample exam papers

**Role:** A list of 5 exams to test the library:

| ID | Question | Expected |
|----|----------|----------|
| `rag-react-keys` | Why should React list keys be stable? | Contains `stable`, `reconcile` |
| `rag-jwt` | What is in a JWT payload and is it encrypted? | Contains `base64`, `not encrypted` |
| `tool-math` | What is 12 * (3 + 4)? | Contains `84` |
| `tool-time` | What is the current UTC time? | Contains `utc` |
| `chat-greet` | Say hello in one short sentence. | Contains `hello` |

The set is **intentionally spread**: 2 require document lookup (RAG), 2 require tools (calculator / time), 1 is pure chat.

### `evals/runner.py` — The exam invigilator

**Role:** For each exam paper, this staff member:

1. Starts a stopwatch.
2. Sends the question to the head librarian (`run_agent_stream`).
3. Listens to the **live radio commentary** of every step: which tool was used, which books were retrieved, what their similarity scores were, what the final reply is.
4. Stops the stopwatch.
5. Writes everything onto the observation sheet (`AgentRunResult`).

**Important property:** This invigilator **never breaks the session**. If the librarian crashes, the invigilator writes "error: ..." on the sheet and moves to the next exam — it never shouts and aborts the whole batch.

### `evals/evaluator.py` — The grader

**Role:** Takes the observation sheet and compares it to the exam paper:

- `judge(case, run)` — checks whether **all expected keywords** appear in the answer. All present → **Pass**, one missing → **Fail**.
- `summarize(results)` — counts passes, failures, percent rate, total duration.

**Note — strict grading by design:** The grader matches **literal substrings** (case-insensitive). Synonyms still count as Fail. This is intentional: every failure tells you **exactly which word is missing**, so it is easy to fix.

### `evals/run_evals.py` — The lead inspector

**Role:** Runs the whole inspection:

1. Set up both storage rooms.
2. Iterate over all 5 exams (sequentially, not in parallel — to avoid overloading Ollama).
3. After each exam: print a single `[PASS]` or `[FAIL]` line plus indented details.
4. At the end: print the summary line (`Total: 5 | Passed: 4 | Failed: 1 | Pass rate: 80.0%`).
5. Exit with code `0` if everything passed, `1` otherwise — so CI/CD systems can detect regressions.

**Command to run** from the terminal:

```bash
npm run eval
# or: docker compose exec python-ai python -m evals.run_evals
```

---

## Part 5 — The synthetic dataset script

### `scripts/generate_demo_rag.py` — The "needle in a haystack" generator

**Role:** Generates a fake dataset of **100 nonsense paragraphs** plus **one** paragraph carrying a secret code (`SECRET_CODE=BLUE-MANGO-7788`). The goal is to test whether RAG can really find "the needle" hidden among 99 pieces of "hay".

**How to use:**

```bash
python3 scripts/generate_demo_rag.py --n 100 --secret BLUE-MANGO-7788 --secret-index 42
```

Then use `scripts/ingest_demo_rag.sh` (a bash script, not Python) to POST the JSON to the library via `/admin/ingest`.

**Notes:**

- The "hay" paragraphs are **random gibberish** (e.g. `Zcspyyo ynrijogvn zzxbh...`) — intentionally meaningless so that retrieval has to lean on the only document that actually contains the needle.
- A `--dedupe` flag exists: turn it on if you want the API to skip duplicate inserts.

---

## One-page summary — Who does what

```mermaid
flowchart TB
  subgraph entry [Entry]
    Main["main.py — Reception desk"]
  end

  subgraph brain [Brain]
    Agent["agent_logic.py — Head librarian"]
    Ollama["ollama_client.py — Translator"]
    Rag["rag_service.py — Research assistant"]
  end

  subgraph rooms [Two storage rooms]
    TxtBase["textstores/base.py — Blueprint"]
    TxtImpl["sqlite_store.py — Paper-file cabinet"]
    TxtFactory["textstores/factory.py — Selector"]
    VecBase["vectorstores/base.py — Blueprint"]
    VecImpl1["faiss_persist_store.py — Disk vectors"]
    VecImpl2["qdrant_store.py — Vector DB"]
    VecFactory["vectorstores/factory.py — Selector"]
  end

  subgraph seed [Seeding]
    Seed["seed_embeddings.py — Starter textbook"]
    GenDemo["scripts/generate_demo_rag.py — Needle+hay"]
  end

  subgraph evalsg [Inspection team]
    EvType["types.py — Form templates"]
    EvData["dataset.py — Exam papers"]
    EvRun["runner.py — Invigilator"]
    EvJudge["evaluator.py — Grader"]
    EvEntry["run_evals.py — Lead inspector"]
  end

  entry --> brain
  brain --> rooms
  seed --> rooms
  evalsg -.audits.-> brain
```

## Quick-read rules

- To understand **where a question travels**: read `main.py` → `agent_logic.py` → (`rag_service.py` if a lookup is needed) → `ollama_client.py`.
- To understand **where data is stored**: read `textstores/sqlite_store.py` and `vectorstores/faiss_persist_store.py`.
- To **check quality**: run `npm run eval`, then read `evals/run_evals.py`.
- To **add knowledge**: append entries to `seed_embeddings.py` and re-run it, or POST to the `/admin/ingest` API.

## Environment variables to know

| Variable | Meaning | Default |
|----------|---------|---------|
| `OLLAMA_BASE_URL` | AI expert's address | `http://ollama:11434` |
| `OLLAMA_CHAT_MODEL` | Model used to chat | `llama3.2` |
| `OLLAMA_EMBED_MODEL` | Model used to build fingerprints | `nomic-embed-text` |
| `OLLAMA_CHAT_TEMPERATURE` | Sampling temperature (0 = deterministic, fully reproducible) | Ollama default (~0.8) |
| `OLLAMA_CHAT_SEED` | Integer RNG seed for reproducible runs | unset |
| `TEXT_BACKEND` | Content-room type | `sqlite` |
| `TEXT_DB_PATH` | SQLite file path | `/data/text/documents.db` |
| `VECTOR_BACKEND` | Index-room type | `faiss` |
| `FAISS_PATH` | FAISS file path | `/data/faiss/index.bin` |
| `VECTOR_DIM` | Fingerprint dimensions | `768` |
| `DEBUG_AGENT` | Turn on verbose librarian logs | `0` (off) |
