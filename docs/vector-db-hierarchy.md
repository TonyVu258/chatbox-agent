# Vector DB Hierarchy — Từ FAISS đến Milvus

> Tài liệu này được build **theo từng todo** trong plan `vector-db-hierarchy-milvus`.
> Mỗi section ngắn được thêm sau khi 1 chunk code tương ứng đã hoạt động thật trong project.

## TL;DR

Project hiện hỗ trợ 3 vector DB backends, đại diện 3 tiers khác nhau. Switch qua `VECTOR_BACKEND`.

```mermaid
flowchart LR
    Tier1["Tier 1<br/>Library<br/>FAISS, Annoy"]
    Tier2["Tier 2<br/>Server DB<br/>Qdrant, Weaviate, Chroma"]
    Tier3["Tier 3<br/>Distributed<br/>Milvus, Vespa"]
    Tier4["Tier 4<br/>Managed Cloud<br/>Pinecone, Zilliz"]

    Tier1 -->|"+ network<br/>+ auth"| Tier2
    Tier2 -->|"+ scale-out<br/>+ decouple"| Tier3
    Tier3 -->|"+ ops-free<br/>+ pay"| Tier4

    InProject1["faiss_persist_store.py"] -.- Tier1
    InProject2["qdrant_store.py"] -.- Tier2
    InProject3["milvus_store.py"] -.- Tier3
```

Bench thực tế trên 40 docs (Section 9): cùng pass-rate 92.3%, **latency lệch 3000x** giữa FAISS và Milvus → đó là cost của distributed-readiness.

---

## 1. Tại sao có "hierarchy"?

Vector database không phải 1 sản phẩm duy nhất — đó là **một họ công cụ** giải quyết bài toán
"tìm K vector gần nhất với query vector" ở các **scale rất khác nhau**:

| Số vectors | Use case điển hình | Tier phù hợp |
|------------|--------------------|--------------|
| < 10K | Demo, RAG cá nhân, thử nghiệm | Tier 1 (Library) |
| 10K – 1M | RAG cho startup, chatbot công ty | Tier 1 hoặc Tier 2 |
| 1M – 100M | App SaaS, search engine nhỏ | Tier 2 (Server DB) |
| 100M – 10B | Multi-tenant SaaS, e-commerce search | Tier 3 (Distributed) |
| > 10B | Hyperscale (Google/Amazon-class) | Tier 3 hoặc Tier 4 (Managed) |

Chọn nhầm tier sẽ trả giá:
- Quá nhỏ (Tier 1 cho 100M vectors) → out of memory, query chậm.
- Quá lớn (Tier 3 cho 5K vectors) → tốn 6 services, ops phức tạp, không có lợi ích.

---

## 2. Bốn tiers — overview

### Tier 1 — Library (in-process)
- **Ví dụ**: FAISS, Annoy, ScaNN, hnswlib
- **Đặc trưng**: Là **thư viện code**, chạy **chung process** với app. Không có service riêng.
- **Persistence**: tự dump file ra đĩa (FAISS dùng `.faiss` + sidecar map).
- **Pros**: Latency thấp nhất (no network), zero ops, đơn giản.
- **Cons**: Không share giữa nhiều process/máy. Không có auth, ACL, replication.
- **Project có**: [`python-ai/vectorstores/faiss_persist_store.py`](../python-ai/vectorstores/faiss_persist_store.py)

### Tier 2 — Server DB (single-service)
- **Ví dụ**: Qdrant, Weaviate, Chroma, pgvector (Postgres extension)
- **Đặc trưng**: 1 service standalone, expose REST/gRPC. Batteries-included (auth, snapshot, filter).
- **Persistence**: tự lo qua disk volume.
- **Pros**: Multi-client, auth, payload filtering, snapshots. Setup vẫn đơn giản (1 container).
- **Cons**: Chỉ chạy trên 1 máy → bottleneck khi >100M vectors.
- **Project có**: [`python-ai/vectorstores/qdrant_store.py`](../python-ai/vectorstores/qdrant_store.py)

### Tier 3 — Distributed (multi-service cluster)
- **Ví dụ**: Milvus, Vespa
- **Đặc trưng**: Chia trách nhiệm thành **nhiều services**: storage, metadata, query nodes, data nodes...
- **Persistence**: object storage (S3/MinIO) cho data, etcd cho metadata.
- **Pros**: Scale ngang bằng cách thêm node. Tách rõ compute / storage. Phù hợp cloud-native.
- **Cons**: Setup phức tạp (3-10 services), ops nặng, overkill cho dataset nhỏ.
- **Project có**: [`python-ai/vectorstores/milvus_store.py`](../python-ai/vectorstores/milvus_store.py) (Milvus standalone — 3 services)

### Tier 4 — Managed Cloud (SaaS)
- **Ví dụ**: Pinecone, Zilliz Cloud (Milvus managed), Weaviate Cloud
- **Đặc trưng**: Đăng ký account, gọi API, không quản lý server.
- **Pros**: Zero ops, auto-scale, SLA.
- **Cons**: Pay-per-use (đắt khi data lớn), data ra ngoài cloud bên thứ 3, vendor lock-in.
- **Project không cover** — cần credit card, không phù hợp learning môi trường local.

---

## 3. Hierarchy của project này

```mermaid
flowchart TB
    App["chatbox app<br/>(python-ai service)"] --> Factory["vectorstores/factory.py<br/>(reads VECTOR_BACKEND env)"]
    Factory -->|"faiss"| F["FaissPersistStore<br/>(0 service, file disk)"]
    Factory -->|"qdrant"| Q["QdrantStore<br/>(1 service, gRPC :6333)"]
    Factory -->|"milvus"| M["MilvusStore<br/>(3 services, gRPC :19530)"]
```

Switch giữa 3 backends qua biến môi trường `VECTOR_BACKEND` ở [`.env`](../.env):
- `VECTOR_BACKEND=faiss` (default)
- `VECTOR_BACKEND=qdrant`
- `VECTOR_BACKEND=milvus`

Cùng 1 abstraction `VectorStore` ở [`python-ai/vectorstores/base.py`](../python-ai/vectorstores/base.py) → 4 method: `ensure_ready`, `upsert`, `delete`, `query`.

---

## 4. Vì sao Milvus standalone cần **3 services**?

Đây là điểm gây "wow" lớn nhất khi mới nhìn `docker-compose.yml`:

> Qdrant chỉ 1 service. Sao Milvus tận **3 service** mới chạy được?

Câu trả lời nằm ở **triết lý Tier-3**: tách rõ 3 trách nhiệm để mỗi cái scale độc lập.

```mermaid
flowchart TB
    Client["python-ai<br/>(pymilvus client)"]
    Client -->|"gRPC :19530"| Milvus["milvus<br/>compute: build index + run query"]
    Milvus -->|metadata| Etcd["milvus-etcd<br/>collections, schemas, configs"]
    Milvus -->|"object storage"| Minio["milvus-minio<br/>vectors, index files, segments"]
```

| Service | Role | Tại sao tách ra? |
|---------|------|------------------|
| `milvus` | Engine compute: build index, run query | Stateless → có thể scale ngang nhiều replicas |
| `milvus-etcd` | Metadata + service discovery | Cần consensus (Raft) → DB chuyên dụng làm tốt hơn |
| `milvus-minio` | Object storage cho vectors + index files | Cheap & nearly-infinite (cloud thay được bằng S3 thật) |

### So sánh trực quan

| | Qdrant (Tier-2) | Milvus (Tier-3) |
|---|---|---|
| Số services | 1 | 3 (standalone) hoặc 6-10 (distributed) |
| Compute / storage | **Coupled** trong 1 process | **Decoupled** qua etcd + S3 |
| Scale ngang | Khó (cần sharding thủ công) | Dễ (thêm query node, data node...) |
| Setup | Đơn giản (1 container) | Phức tạp (đồng bộ healthcheck) |
| Phù hợp | Scale 1M-100M vectors, 1-2 máy | Scale 100M-10B vectors, cluster |

### Điều bạn sẽ thấy trong project

[`docker-compose.yml`](../docker-compose.yml) có thêm 4 services:
- `milvus-etcd` (port nội bộ 2379)
- `milvus-minio` (port 9000 S3, 9001 web console)
- `milvus` (port 19530 gRPC, 9091 healthz)
- `attu` (web admin GUI) — sẽ dùng ở Section 8

Tất cả mount data vào `${CHATBOX_DATA_DIR}/milvus/{etcd,minio,data}` để persist.

Khi `npm run docker:up`, lần đầu Milvus tốn **~60-90s** start vì:
1. etcd chờ healthy (~5s)
2. minio chờ healthy (~3s)
3. milvus init schema, connect etcd + minio, register itself (~30-60s)

Đây là cost của Tier-3: phức tạp hơn, nhưng đổi lại được kiến trúc cloud-native scale được.

---

## 5. pymilvus SDK — gRPC, REST, và async story

### gRPC vs REST

Milvus expose **2 protocol** ở 2 port khác nhau:

| Protocol | Port | Use case |
|----------|------|----------|
| **gRPC** | 19530 | Production (low latency, binary, streaming) — pymilvus dùng cái này |
| **HTTP/REST** | 9091 (healthz/metrics), 19121 (RESTful API mới) | Debug, curl, monitoring |

Project dùng `MILVUS_URI=http://milvus:19530` — pymilvus tự nhận biết và mở connection gRPC.
"http://" ở đây chỉ là syntax URI, không phải HTTP thật.

### Hai API style của pymilvus

```python
# Style 1: Low-level (giống raw gRPC, nhiều tham số)
from pymilvus import connections, Collection, FieldSchema, CollectionSchema, DataType
connections.connect("default", host="milvus", port="19530")
schema = CollectionSchema([...])
col = Collection("documents", schema)

# Style 2: High-level MilvusClient (giống Qdrant client) ← dùng trong project
from pymilvus import MilvusClient
client = MilvusClient(uri="http://milvus:19530")
client.create_collection(...)
client.insert(...)
client.search(...)
```

`MilvusClient` được Milvus 2.4+ giới thiệu, ergonomic hơn nhiều — đó là lý do project chọn nó.

### Async support — tin xấu

pymilvus **chưa native async** (tới v2.4.x). Tất cả method là sync. Nghĩa là:

```python
async def query(self, vector, top_k=3):
    # Sync call bên trong async function → block event loop
    return self._client.search(...)
```

Tạm chấp nhận giống Qdrant đã làm — vì:
- Project chỉ chạy 1-2 query đồng thời (không phải web scale)
- Block ngắn (~50ms cho 40 docs)

Nếu sau này cần scale: wrap qua `asyncio.to_thread(self._client.search, ...)`.

### Dependency

[`python-ai/requirements.txt`](../python-ai/requirements.txt) thêm:
```
pymilvus
```
Build image: `docker compose build python-ai`. pymilvus nặng ~30MB (kéo theo grpcio).

---

## 6. Collection schema + Index types

### Schema của project

[`python-ai/vectorstores/milvus_store.py`](../python-ai/vectorstores/milvus_store.py) khai báo:

```
documents (collection)
├── doc_id    VARCHAR(64)        ← primary key (UUID từ SQLite)
├── vector    FLOAT_VECTOR(768)  ← embedding từ nomic-embed-text
└── *         dynamic field       ← payload tuỳ ý (title, category, ...)
```

`enable_dynamic_field=True` rất tiện cho RAG: payload có thể có nhiều key khác nhau
giữa các doc, không cần migrate schema.

### Index types — đây là khái niệm quan trọng nhất của vector DB

Vector search KHÔNG bao giờ scan full table (quá chậm khi >1M vectors). Phải dùng
**ANN (Approximate Nearest Neighbor) index**. Mỗi index trade-off khác nhau giữa
**recall, latency, memory**:

| Index | Cấu trúc | Recall | Latency | Memory | Khi nào dùng |
|-------|----------|--------|---------|--------|--------------|
| `FLAT` | Brute force (scan tất cả) | **100%** | Chậm với big data | Cao | <100K vectors, demo |
| `IVF_FLAT` | Phân cụm K-means + scan trong cụm | ~90-95% | Trung bình | Trung bình | Memory hạn chế, recall ưu tiên |
| `IVF_PQ` | IVF + Product Quantization (nén) | ~80-90% | Nhanh | **Thấp nhất** | Vài tỷ vectors, RAM ít |
| `HNSW` | Graph layered (small-world graph) | **~95-99%** | **Nhanh nhất** | Cao | **Production go-to**, low latency |
| `DiskANN` | Graph trên disk (Microsoft) | ~95-99% | Nhanh | Disk-friendly | Vectors lớn không vừa RAM |

Project chọn **HNSW** với `metric_type=IP`:
- `metric_type=IP` (Inner Product) — embedding đã normalized → IP = cosine similarity
- `M=16` — bậc của graph node (cao = recall tốt + memory tốn)
- `efConstruction=200` — số neighbor xét khi build (cao = build chậm + recall tốt)
- `ef=64` (search time) — số neighbor xét khi search (cao = chậm + recall tốt)

### So sánh với 2 backends khác trong project

| Backend | Index hiện dùng | Configurable? |
|---------|----------------|---------------|
| FAISS ([`faiss_persist_store.py`](../python-ai/vectorstores/faiss_persist_store.py)) | `IndexFlatIP` (brute force) | Có, đổi sang IVF/HNSW dễ |
| Qdrant ([`qdrant_store.py`](../python-ai/vectorstores/qdrant_store.py)) | HNSW (default ẩn bên trong) | Có, qua API |
| Milvus ([`milvus_store.py`](../python-ai/vectorstores/milvus_store.py)) | HNSW (declared explicit) | Có, qua schema |

→ Bài học: **cùng dataset có thể cho recall/latency rất khác nhau** chỉ vì index type khác. Section 9 có bench cụ thể.

---

## 7. Cách switch backend

Toàn bộ phụ thuộc vào 1 biến môi trường ở [`.env`](../.env):

```env
VECTOR_BACKEND=faiss   # hoặc qdrant, milvus
```

Sau đó restart `python-ai`:
```bash
docker compose restart python-ai
```

Cơ chế ở [`python-ai/vectorstores/factory.py`](../python-ai/vectorstores/factory.py):

```
create_vectorstore() đọc VECTOR_BACKEND →
   "faiss"  → FaissPersistStore()
   "qdrant" → QdrantStore()
   "milvus" → MilvusStore()
```

**Chú ý quan trọng**: dữ liệu **không** auto-migrate giữa backends. Mỗi lần đổi
backend lần đầu, phải chạy lại seed:

```bash
docker compose exec -T python-ai python -m seed_embeddings
```

Lý do: mỗi backend lưu vector ở format/storage riêng. FAISS = file `.faiss`,
Qdrant = collection trong `qdrant/storage`, Milvus = MinIO objects + etcd metadata.

### Biến môi trường liên quan

| Biến | Default | Thuộc backend |
|------|---------|---------------|
| `VECTOR_BACKEND` | `faiss` | router |
| `VECTOR_DIM` | `768` | tất cả (phải match embedding model) |
| `FAISS_PATH` | `/data/faiss/index.bin` | faiss |
| `QDRANT_URL` | `http://qdrant:6333` | qdrant |
| `QDRANT_COLLECTION` | `documents` | qdrant |
| `MILVUS_URI` | `http://milvus:19530` | milvus |
| `MILVUS_COLLECTION` | `documents` | milvus |

---

## 8. Verify checklist + Attu admin GUI

### 8.1 Verify Milvus stack

```bash
# Bước 1: container healthy?
docker compose ps milvus milvus-etcd milvus-minio
# Cả 3 phải Up + healthy. Lần đầu start, milvus mất ~60-90s mới healthy.

# Bước 2: pymilvus connect được?
docker compose exec -T python-ai python -c "
from pymilvus import MilvusClient
print(MilvusClient(uri='http://milvus:19530').list_collections())"
# Output: [] (chưa có collection) hoặc ['documents'] (đã seed)

# Bước 3: seed 40 docs
docker compose exec -T -e VECTOR_BACKEND=milvus python-ai python -m seed_embeddings

# Bước 4: count rows trong collection
docker compose exec -T python-ai python -c "
from pymilvus import MilvusClient
c = MilvusClient(uri='http://milvus:19530')
c.flush('documents')
print(c.get_collection_stats('documents'))"
# Output: {'row_count': 40}
```

### 8.2 Bug đã gặp: vectors KHÔNG normalize → score sai

`metric_type=IP` (Inner Product) chỉ bằng cosine similarity **khi vectors đã được L2-normalize**.
Ban đầu MilvusStore không normalize → scores trả về ~316 (raw IP) thay vì 0.6-0.7 (cosine).

Fix ở [`milvus_store.py`](../python-ai/vectorstores/milvus_store.py):

```python
def _normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vec)) or 1e-12
    return [x / norm for x in vec]
```

Áp dụng cho cả `upsert` và `query`. Sau khi fix, Milvus + FAISS trả **score giống hệt nhau**
trên cùng query → chứng tỏ implementation đúng.

> Bài học: với IP metric, **luôn** normalize. Hoặc dùng `metric_type=COSINE` (Milvus 2.4+ hỗ trợ
> trực tiếp, sẽ tự normalize bên trong) — project chọn IP để khớp pattern FAISS.

### 8.3 Attu — admin UI cho Milvus

Truy cập **http://localhost:8000** (đã expose trong [`docker-compose.yml`](../docker-compose.yml)).

Tính năng dùng nhiều:
- **Collections**: xem schema, số rows, index config từng collection
- **Data Explorer**: query trực tiếp bằng vector hoặc filter expression (không cần code)
- **Index**: xem index đang dùng (HNSW), params (M, efConstruction)
- **System View**: cluster topology — sẽ thấy 1 standalone node (vì là Milvus standalone, không phải distributed)

Khác với pgAdmin của Postgres: Attu hiểu vector + similarity search, có UI dán vector vào search.

---

## 9. Bench thật — 3 backends trên cùng dataset

### 9.1 Setup bench

- **Dataset**: 40 docs giống nhau (seed từ [`python-ai/seed_embeddings.py`](../python-ai/seed_embeddings.py))
- **Embedding**: `nomic-embed-text` qua Ollama (768-dim)
- **Eval set**: 13 cases handwritten ở [`python-ai/evals/dataset.py`](../python-ai/evals/dataset.py)
- **Determinism**: `OLLAMA_CHAT_TEMPERATURE=0`, `OLLAMA_CHAT_SEED=42`
- **Hardware**: GPU NVIDIA cho Ollama, các vector DB chạy CPU-only

### 9.2 Pass rate (chất lượng)

| Backend | Total | Passed | Failed | Pass rate | Total time |
|---------|-------|--------|--------|-----------|------------|
| FAISS   | 13    | 12     | 1      | **92.3%** | 13.6s |
| Qdrant  | 13    | 12     | 1      | **92.3%** | 12.5s |
| Milvus  | 13    | 12     | 1      | **92.3%** | 13.2s |

**Cùng 1 case fail trên cả 3** — `OAuth vs JWT`. Chứng tỏ failure là **embedding quality issue**
(model `nomic-embed-text` không phân biệt được OAuth khỏi HTTP context), KHÔNG phải vector DB issue.

### 9.3 Pure retrieval latency (không tính LLM)

Bench: 30 queries cùng vector, top_k=5, sau warm-up:

| Backend | Avg | p50 | p95 | Architecture cost |
|---------|------|------|------|---|
| **FAISS**  | **0.08ms** | 0.08ms | 0.09ms | In-process, không network |
| **Qdrant** | **6.39ms** | 6.17ms | 8.77ms | 1 hop gRPC → 1 service |
| **Milvus** | **293.18ms** | 202.14ms | 401.70ms | gRPC → milvus → etcd + minio (consistency=Strong) |

**Khoảng cách 3000x** giữa FAISS và Milvus. Đây không phải Milvus "chậm" — là **cost của distributed**:
- Mỗi query phải tham chiếu metadata ở etcd
- Consistency level `Strong` chờ flush từ growing segment
- HNSW có thêm graph traversal overhead

Đổi `consistency_level="Bounded"` (default) hoặc bỏ luôn → Milvus xuống ~50-100ms. Nhưng có thể trả result hơi stale.

### 9.4 Bug đã phát hiện trong khi bench

**Qdrant**: `qdrant-client 1.18.0` đã **bỏ method `search()`**, thay bằng `query_points()`.
Code cũ ở [`qdrant_store.py`](../python-ai/vectorstores/qdrant_store.py) raise `AttributeError`,
nhưng eval pipeline catch exception → vẫn báo PASS/FAIL nhưng search trả về **rỗng** → agent
loop "Repeat tool call" → fail.

Fix: đổi sang `query_points(query=vector, ...)`. Sau fix, pass rate Qdrant từ 76.9% lên 92.3%.

> Bài học: phép so sánh chỉ có ý nghĩa khi **cả 3 backends đều hoạt động đúng**.
> Bench là cách tốt để phát hiện regression API.

---

## 10. Khi nào dùng tier nào? — Decision tree

```mermaid
flowchart TD
    Start{"Có bao nhiêu vectors?"}
    Start -->|"< 100K"| Q1{"Cần share giữa nhiều process/máy?"}
    Q1 -->|Không| FAISS["Tier 1: FAISS / Annoy<br/>(in-process)"]
    Q1 -->|Có| Tier2{"Cần auth, snapshot, multi-tenant?"}

    Start -->|"100K - 100M"| Tier2
    Tier2 -->|Không| FAISS
    Tier2 -->|Có| Q2{"Đã quen Postgres?"}
    Q2 -->|"Có, muốn tích hợp"| pgvector["pgvector (Postgres ext)"]
    Q2 -->|Không| QdrantW["Tier 2: Qdrant / Weaviate / Chroma<br/>(server DB)"]

    Start -->|"> 100M"| Q3{"Có team ops/SRE?"}
    Q3 -->|Có| Milvus["Tier 3: Milvus / Vespa<br/>(self-host distributed)"]
    Q3 -->|Không, muốn ops-free| Pinecone["Tier 4: Pinecone / Zilliz Cloud<br/>(managed SaaS)"]
```

### Quy tắc ngón cái (rules of thumb)

| Tình huống | Lựa chọn | Lý do |
|------------|----------|-------|
| Demo, hackathon, RAG cá nhân | FAISS | Setup 0 phút, đủ tốt |
| MVP, startup early stage | Qdrant hoặc pgvector | Auth + persistence, không tốn ops |
| App SaaS production, team có DevOps | Qdrant cluster hoặc Weaviate | Snapshots, scale ngang được |
| Hyperscale, multi-tenant | Milvus distributed hoặc Pinecone | Tier-3/4 mới đáp ứng nổi |
| Học cloud-native architecture | Milvus standalone | Thấy etcd + S3 + compute layers |
| Đã ký hợp đồng AWS/GCP | Managed (Pinecone, Vertex AI Vector Search) | Tích hợp tốt với ecosystem |

### Anti-patterns (đừng làm)

- **Chọn FAISS cho production multi-tenant**: 1 process crash = mất index, không có ACL
- **Chọn Milvus cho 5K vectors**: 3 services + 90s startup = lãng phí
- **Tự build distributed bằng FAISS + Redis**: đã có Milvus/Vespa làm tốt hơn
- **Trộn 2 backends song song trong cùng 1 collection**: data drift không thể đồng bộ

---

## 11. References

- Milvus docs: https://milvus.io/docs
- Qdrant docs: https://qdrant.tech/documentation
- FAISS wiki: https://github.com/facebookresearch/faiss/wiki
- HNSW paper: https://arxiv.org/abs/1603.09320
- ANN benchmarks: http://ann-benchmarks.com — so sánh recall/QPS của tất cả index types
- Pinecone learning center: https://www.pinecone.io/learn — kiến thức tổng quát chất lượng cao

### Code trong project

- [`python-ai/vectorstores/base.py`](../python-ai/vectorstores/base.py) — interface chung
- [`python-ai/vectorstores/faiss_persist_store.py`](../python-ai/vectorstores/faiss_persist_store.py) — Tier 1
- [`python-ai/vectorstores/qdrant_store.py`](../python-ai/vectorstores/qdrant_store.py) — Tier 2
- [`python-ai/vectorstores/milvus_store.py`](../python-ai/vectorstores/milvus_store.py) — Tier 3
- [`python-ai/vectorstores/factory.py`](../python-ai/vectorstores/factory.py) — backend router
- [`docker-compose.yml`](../docker-compose.yml) — services definition
