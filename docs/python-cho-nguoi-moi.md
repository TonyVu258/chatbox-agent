# Hướng dẫn các file Python trong dự án (cho người không chuyên IT)

Tài liệu này giải thích từng file Python của dự án **chatbox** theo ngôn ngữ đời thường. Mục tiêu: đọc xong, bạn hình dung được "ai làm việc gì" khi người dùng đặt một câu hỏi.

## Ví von xuyên suốt: Thư viện thông minh có nhân viên AI

Hãy tưởng tượng dự án này là **một thư viện thông minh** có:

- **Quầy lễ tân** nhận yêu cầu từ khách.
- **Một thủ thư trưởng** quyết định nên tự trả lời hay đi tra cứu sách.
- **Một trợ lý tra cứu** chạy vào kho tìm sách phù hợp.
- **Hai tủ kho**: tủ chứa **nội dung sách** và tủ chứa **chỉ mục thông minh** (giúp tìm sách nhanh theo ý nghĩa, không theo tiêu đề).
- **Một phiên dịch viên** gọi điện cho **chuyên gia AI** (Ollama) khi cần soạn câu trả lời.
- **Một đoàn thanh tra chất lượng** định kỳ ra đề thi để kiểm xem cả hệ thống có còn ổn không.

Mỗi file Python ứng với một "nhân viên" trong hình dung này.

```mermaid
flowchart LR
  KH["Khách hỏi"] --> LT["Quầy lễ tân<br/>main.py"]
  LT --> TT["Thủ thư trưởng<br/>agent_logic.py"]
  TT -->|"nếu cần tra cứu"| RA["Trợ lý tra cứu<br/>rag_service.py"]
  RA --> TS["Tủ nội dung sách<br/>textstores/"]
  RA --> VS["Tủ chỉ mục thông minh<br/>vectorstores/"]
  TT -->|"nhờ AI viết câu trả lời"| PD["Phiên dịch viên<br/>ollama_client.py"]
  PD --> LLM["Chuyên gia AI<br/>(Ollama bên ngoài)"]
  TT --> KH
```

---

## Phần 1 — Đường đi của một câu hỏi (4 file cốt lõi)

### `python-ai/main.py` — Quầy lễ tân

**Vai trò:** Đây là **cánh cửa duy nhất** mà bên ngoài chạm vào. Khi giao diện web (chatbox) gửi câu hỏi tới máy chủ Python, nó luôn đi qua file này trước.

**Nó làm gì:**

- Mở vài "ô cửa" tiếp khách (gọi là **endpoint** trong ngôn ngữ web):
  - `/health` — "Ông còn sống không?" — chỉ để kiểm tra xem máy chủ có chạy không.
  - `/agent` — "Đây là câu hỏi, trả lời giúp" — chế độ thường, đợi đến khi có câu trả lời đầy đủ.
  - `/agent/stream` — "Trả lời từng chữ một, đừng bắt tôi đợi" — chế độ stream, hiển thị từng từ trong khi AI đang viết.
  - `/admin/ingest` — "Cho thêm sách vào kho" — dùng để nhập dữ liệu.
  - `/rag/search` — "Tìm cho tôi sách liên quan đến câu này" — chỉ tra cứu, không nhờ AI viết câu trả lời.
  - `/debug/state` — "Kho hiện có bao nhiêu sách?" — để debug.
- Khi máy chủ vừa khởi động, nó gọi 2 tủ kho dậy sẵn (`textstore.ensure_ready()` + `vectorstore.ensure_ready()`) để khách đến là phục vụ được ngay.

**Lý do tách thành 1 file riêng:** Lễ tân không tự trả lời câu hỏi, chỉ **chuyển tiếp** đến đúng nhân viên trong thư viện. Giữ lễ tân "mỏng" giúp đổi cách trả lời không cần đổi cửa.

### `python-ai/agent_logic.py` — Thủ thư trưởng

**Vai trò:** Đây là **bộ não** của thư viện. Khi câu hỏi tới, thủ thư trưởng quyết định 3 việc:

1. Câu này có cần tra sách không, hay tôi tự biết câu trả lời?
2. Nếu cần tra, dùng công cụ nào? (Có 3 công cụ: máy tính, đồng hồ, tra cứu sách.)
3. Đã đủ thông tin để trả lời chưa, hay phải tra thêm?

**Cách hoạt động (vòng lặp):**

```mermaid
flowchart LR
  Q["Câu hỏi"] --> Step1["Nhờ AI suy nghĩ"]
  Step1 -->|"AI nói: 'tôi cần dùng công cụ X'"| Tool["Chạy công cụ X"]
  Tool -->|"Kết quả"| Step1
  Step1 -->|"AI nói: 'tôi đã đủ thông tin'"| Ans["Trả lời khách"]
```

Vòng lặp tối đa **5 bước** (để tránh AI bị treo gọi mãi). Có cơ chế **chống lặp**: nếu AI tra cùng một câu 2 lần với cùng tham số, dừng lại và báo lỗi.

**Ba "công cụ" thủ thư có thể dùng:**

| Công cụ | Khi nào dùng | Trả về gì |
|---------|--------------|-----------|
| `calculator` | Câu hỏi liên quan đến tính toán | Kết quả phép tính |
| `getCurrentTime` | Hỏi giờ hiện tại | Giờ UTC dạng chuỗi |
| `ragSearch` | Hỏi kiến thức trong kho sách | Danh sách đoạn văn liên quan |

**Có 2 phiên bản trong file:**

- `run_agent(...)` — chạy xong một lèo, trả về câu trả lời cuối cùng.
- `run_agent_stream(...)` — vừa chạy vừa tường thuật từng bước qua các "tin nhắn sự kiện" (kiểu radio trực tiếp). Đây là phiên bản giao diện chat dùng để hiển thị từng chữ + cho bộ thanh tra đọc.

### `python-ai/ollama_client.py` — Phiên dịch viên

**Vai trò:** Thư viện chúng ta **không có AI bên trong**. AI thật sự là một dịch vụ riêng tên **Ollama** chạy ở máy khác (hoặc container khác). Phiên dịch viên này là người **gọi điện** sang Ollama, nói đúng cú pháp Ollama hiểu, và đem câu trả lời về.

**Có 3 hàm chính:**

- `embeddings(text)` — đưa cho Ollama một đoạn text, lấy về một **dãy số** (gọi là vector embedding). Dãy số này là "dấu vân tay ý nghĩa" của text. Hai text có dãy số gần nhau = ý nghĩa tương tự nhau. Đây là chìa khoá của tìm kiếm theo ý nghĩa.
- `chat(messages)` — gửi hội thoại cho Ollama, đợi câu trả lời đầy đủ.
- `chat_stream(messages)` — gửi hội thoại, nhận câu trả lời **từng chữ một** thay vì đợi cả câu (như khi bạn xem ChatGPT gõ từng chữ).

**Cài đặt qua biến môi trường:**

- `OLLAMA_BASE_URL` — địa chỉ Ollama (mặc định `http://ollama:11434` khi chạy Docker).
- `OLLAMA_EMBED_MODEL` — model dùng cho "dấu vân tay" (mặc định `nomic-embed-text`).
- `OLLAMA_CHAT_MODEL` — model dùng để trò chuyện (mặc định `llama3.2`).
- `OLLAMA_TIMEOUT_S` — hết bao nhiêu giây thì bỏ cuộc (mặc định 30 giây).

### `python-ai/rag_service.py` — Trợ lý tra cứu

**Vai trò:** Khi thủ thư trưởng quyết định "câu này cần tra cứu", trợ lý này chạy đi tìm sách. Đây là **trái tim của RAG** (Retrieval-Augmented Generation = "Trả lời có dẫn nguồn").

**Quy trình 5 bước:**

1. Nhận câu hỏi, làm sạch (cắt khoảng trắng đầu cuối).
2. Nhờ phiên dịch viên (`ollama_client.embeddings`) biến câu hỏi thành **dãy số ý nghĩa**.
3. Đem dãy số đó vào tủ chỉ mục thông minh (`vectorstore.query`) để tìm **top K mã sách gần nhất** theo ý nghĩa.
4. Cầm danh sách mã sách sang tủ nội dung (`textstore.get_many`) để lấy **chữ thật**.
5. Trả về 2 dạng kết quả:
   - `results: list[str]` — chỉ là chữ, dùng cho thủ thư trưởng đưa lại cho AI.
   - `hits: list[dict]` — bản đầy đủ có mã sách, độ giống nhau, nguồn. Dùng cho đoàn thanh tra và giao diện debug.

**Tại sao tách 2 tủ?** Tủ chỉ mục thông minh (vector store) chỉ giỏi việc "tìm theo ý nghĩa", còn tủ nội dung (text store) chỉ giỏi việc "tra theo mã số". Tách ra để mỗi cái giỏi việc của nó. Nếu sau này muốn đổi vector store (FAISS sang Qdrant), tủ nội dung không bị ảnh hưởng.

---

## Phần 2 — Hai tủ kho (lưu trữ)

### Tủ nội dung sách — `textstores/`

#### `textstores/base.py` — Khuôn mẫu

**Vai trò:** Đây không phải tủ thật. Đây là **bản vẽ thiết kế** mô tả mọi tủ nội dung **phải có** các "ngăn" gì:

- `ensure_ready()` — chuẩn bị tủ sẵn sàng (tạo file nếu chưa có).
- `upsert(content, source, dedupe)` — bỏ sách vào tủ, trả về mã sách.
- `get_many(ids)` — lấy nhiều sách theo danh sách mã.
- `count()` — đếm tổng số sách.

Bản vẽ này cho phép **đổi tủ thật** (ví dụ từ SQLite sang Postgres) mà phần còn lại của thư viện không cần biết.

#### `textstores/sqlite_store.py` — Tủ hồ sơ giấy

**Vai trò:** Đây là tủ nội dung **thật sự**, sử dụng **SQLite** — một loại "tủ tài liệu" rất phổ biến, lưu trên 1 file duy nhất (mặc định `documents.db`).

**Cấu trúc tủ:** Một bảng tên `documents` có 3 cột:

- `id` — mã sách (UUID, dạng `abc-123-def-...`).
- `content` — nội dung sách (chữ).
- `source` — nguồn (ví dụ `seed`, `demo-jwt`).

**Nét đặc biệt — `dedupe`:** Khi bỏ sách vào, mặc định tủ sẽ kiểm tra "đã có sách trùng nội dung chưa?". Nếu trùng, nó dùng lại mã cũ thay vì tạo bản sao. Tham số `dedupe=False` tắt chế độ này (khi đang thử nghiệm cần load lặp lại).

#### `textstores/factory.py` — Công tắc chọn tủ

**Vai trò:** Quyết định **dùng tủ nội dung loại nào** dựa trên biến môi trường `TEXT_BACKEND`. Hiện tại chỉ có một loại (`sqlite`), nhưng cấu trúc này cho phép thêm `postgres`, `mysql`... sau này mà không cần đổi code chỗ khác.

### Tủ chỉ mục thông minh — `vectorstores/`

#### `vectorstores/base.py` — Khuôn mẫu vector

Tương tự `textstores/base.py`, đây là **bản vẽ** cho mọi tủ chỉ mục: phải có `upsert`, `delete`, `query`, `ensure_ready`. Mỗi lần `query` trả về một danh sách `VectorHit` (gồm mã sách + điểm giống nhau).

#### `vectorstores/faiss_persist_store.py` — Kho vector trên đĩa

**Vai trò:** Dùng thư viện **FAISS** của Facebook để lưu các "dãy số ý nghĩa" (vector embedding) **lên đĩa cứng** (file `index.bin`).

**Cách hoạt động:**

- Khi nhận một dãy số mới (`upsert`), nó chuẩn hoá dãy số (đưa về độ dài 1) rồi cất vào index FAISS, ghi luôn ra file.
- Khi tìm kiếm (`query`), nó chuẩn hoá dãy số câu hỏi, đem vào FAISS tìm top-K dãy số gần nhất (theo phép nhân vô hướng = cosine khi đã chuẩn hoá).
- Có cả hàm `delete` để xoá vector.

**Ưu điểm:** Nhanh, gọn nhẹ, chạy ngay trong cùng máy chủ.  
**Nhược điểm:** Khi update phải đọc lại cả file, không phù hợp khi dữ liệu cực lớn.

#### `vectorstores/qdrant_store.py` — Kho vector chuyên dụng

**Vai trò:** Phiên bản nâng cao dùng **Qdrant** — một dịch vụ cơ sở dữ liệu vector chuyên nghiệp, chạy riêng trong container khác.

**Khi nào dùng:** Khi dữ liệu lớn (hàng triệu vector), cần truy vấn song song, cần filter theo metadata phức tạp.

**Cách dùng:** Đặt `VECTOR_BACKEND=qdrant` trong file `.env`, hệ thống tự chuyển từ FAISS sang Qdrant.
Stream
#### `vectorstores/factory.py` — Công tắc chọn tủ vector

Tương tự `textstores/factory.py`: đọc `VECTOR_BACKEND` rồi tạo `FaissPersistStore` hoặc `QdrantStore`.

---

## Phần 3 — Đổ kiến thức ban đầu vào thư viện

### `python-ai/seed_embeddings.py` — Đổ sách giáo khoa nền

**Vai trò:** Khi thư viện vừa mới mở, kho hoàn toàn trống. File này có sẵn **khoảng 40 đoạn kiến thức thật** về React, Next.js, JWT, Postgres, Docker... — như "sách giáo khoa nhập môn" của thư viện.

**Khi chạy** (`python -m seed_embeddings`), nó lặp qua từng đoạn:

1. Nhờ Ollama tạo dấu vân tay ý nghĩa cho đoạn đó.
2. Bỏ chữ vào tủ nội dung, lấy mã sách.
3. Bỏ dấu vân tay vào tủ chỉ mục, gắn cùng mã sách.

Sau khi chạy xong, thư viện có "vốn kiến thức" để trả lời các câu kỹ thuật cơ bản.

---

## Phần 4 — Đoàn thanh tra chất lượng (`evals/`)

Thư mục `python-ai/evals/` chứa **6 file** tạo nên hệ thống kiểm tra chất lượng AI. Mỗi lần chạy `npm run eval`, đoàn thanh tra này ra đề thi, hỏi thư viện, chấm điểm rồi báo cáo.

### `evals/__init__.py` — Bảng tên đoàn thanh tra

Chỉ là file đánh dấu "đây là một bộ phận con". Nội dung tối thiểu.

### `evals/types.py` — Bộ biểu mẫu

**Vai trò:** Định nghĩa **các loại biểu mẫu** mà đoàn thanh tra dùng:

- `EvalCase` — phiếu đề thi (1 câu hỏi + đáp án mong đợi).
- `AgentRunResult` — phiếu thu hoạch sau khi chạy 1 đề (câu trả lời, công cụ đã dùng, sách đã tra, thời gian).
- `EvalResult` — phiếu chấm điểm (Đỗ/Trượt + những từ khoá khớp).
- `Summary` — báo cáo tổng kết cuối buổi.

File này chỉ là **giấy tờ trắng**, không làm gì cả.

### `evals/dataset.py` — Bộ đề thi mẫu

**Vai trò:** Danh sách 5 đề thi để kiểm thư viện:

| Mã đề | Câu hỏi | Mong đợi |
|-------|---------|----------|
| `rag-react-keys` | React keys nên ổn định vì sao? | Có từ `stable`, `reconcile` |
| `rag-jwt` | JWT payload chứa gì, có mã hoá không? | Có `base64`, `not encrypted` |
| `tool-math` | 12 * (3 + 4) bằng bao nhiêu? | Có `84` |
| `tool-time` | Giờ UTC hiện tại là gì? | Có `utc` |
| `chat-greet` | Chào tôi đi | Có `hello` |

Đề được chọn **cố ý** trải đều: 2 cần tra sách (RAG), 2 cần công cụ (calculator/time), 1 thuần chat.

### `evals/runner.py` — Cán bộ hỏi thi

**Vai trò:** Mỗi đề, cán bộ này:

1. Bấm đồng hồ bắt đầu.
2. Gửi câu hỏi cho thủ thư trưởng (`run_agent_stream`).
3. Ngồi nghe **tường thuật trực tiếp** từng bước: thủ thư đã dùng công cụ gì, tra được sách gì, độ giống nhau bao nhiêu, câu trả lời cuối là gì.
4. Bấm đồng hồ kết thúc.
5. Ghi tất cả vào phiếu thu hoạch (`AgentRunResult`).

**Nét đặc biệt:** Cán bộ này **không bao giờ làm hỏng cuộc thi**. Nếu thủ thư bị lỗi, cán bộ ghi "lỗi: ..." vào phiếu rồi chuyển sang đề tiếp theo, không la lên báo dừng.

### `evals/evaluator.py` — Cán bộ chấm điểm

**Vai trò:** Cầm phiếu thu hoạch về, đối chiếu với phiếu đề:

- `judge(case, run)` — kiểm tra **tất cả từ khoá** trong đáp án mong đợi có xuất hiện trong câu trả lời không. Nếu có đủ → **Đỗ**, thiếu 1 từ → **Trượt**.
- `summarize(results)` — tính số đỗ, số trượt, tỉ lệ phần trăm, tổng thời gian.

**Lưu ý — quy tắc chấm rất khắt khe:** Chỉ tìm chữ y chang (không phân biệt hoa thường). "Đồng nghĩa" cũng bị tính Trượt. Đây là cố ý: mỗi lần Trượt cho biết **chính xác từ nào thiếu**, dễ sửa.

### `evals/run_evals.py` — Trưởng đoàn

**Vai trò:** Điều hành cả buổi thanh tra:

1. Chuẩn bị 2 tủ kho.
2. Lặp qua 5 đề (lần lượt, không đồng thời — tránh quá tải Ollama).
3. Sau mỗi đề: in 1 dòng `[PASS]` hoặc `[FAIL]` + chi tiết.
4. Cuối buổi: in báo cáo tổng (`Total: 5 | Passed: 4 | Failed: 1 | Pass rate: 80.0%`).
5. Trả mã thoát `0` (toàn đỗ) hoặc `1` (có trượt) — để CI/CD sau này phát hiện được.

**Lệnh chạy** từ terminal:

```bash
npm run eval
# hoặc: docker compose exec python-ai python -m evals.run_evals
```

---

## Phần 5 — Kịch bản tạo dữ liệu giả

### `scripts/generate_demo_rag.py` — Người tạo "kim trong đống cỏ khô"

**Vai trò:** Tạo ra một file dữ liệu giả lập gồm **100 đoạn văn bản nhảm** + **1 đoạn duy nhất** chứa mã bí mật `SECRET_CODE=BLUE-MANGO-7788`. Mục đích: **kiểm xem RAG có thật sự tìm được "kim" khi giấu trong 99 cọng cỏ khô**.

**Cách dùng:**

```bash
python3 scripts/generate_demo_rag.py --n 100 --secret BLUE-MANGO-7788 --secret-index 42
```

Sau đó dùng `scripts/ingest_demo_rag.sh` (bash, không phải Python) để đẩy file JSON này vào thư viện qua endpoint `/admin/ingest`.

**Đặc điểm:**

- Văn bản "cỏ khô" là **chữ ngẫu nhiên** (kiểu `Zcspyyo ynrijogvn zzxbh...`) — cố ý vô nghĩa để buộc retrieval phải dựa vào đoạn duy nhất chứa kim.
- Có cờ `--dedupe`: bật nếu muốn API kiểm tra trùng nội dung trước khi insert.

---

## Tóm tắt 1 trang — Ai làm gì

```mermaid
flowchart TB
  subgraph cua [Cửa vào]
    Main["main.py — Quầy lễ tân"]
  end

  subgraph nao [Bộ não]
    Agent["agent_logic.py — Thủ thư trưởng"]
    Ollama["ollama_client.py — Phiên dịch viên"]
    Rag["rag_service.py — Trợ lý tra cứu"]
  end

  subgraph kho [Hai tủ kho]
    TxtBase["textstores/base.py — Khuôn mẫu"]
    TxtImpl["sqlite_store.py — Tủ hồ sơ"]
    TxtFactory["textstores/factory.py — Công tắc"]
    VecBase["vectorstores/base.py — Khuôn mẫu"]
    VecImpl1["faiss_persist_store.py — Tủ vector đĩa"]
    VecImpl2["qdrant_store.py — Tủ vector cloud-like"]
    VecFactory["vectorstores/factory.py — Công tắc"]
  end

  subgraph nap [Đổ kiến thức]
    Seed["seed_embeddings.py — Sách giáo khoa"]
    GenDemo["scripts/generate_demo_rag.py — Tạo kim+cỏ"]
  end

  subgraph evals [Đoàn thanh tra]
    EvType["types.py — Biểu mẫu"]
    EvData["dataset.py — Đề thi"]
    EvRun["runner.py — Cán bộ hỏi"]
    EvJudge["evaluator.py — Cán bộ chấm"]
    EvEntry["run_evals.py — Trưởng đoàn"]
  end

  cua --> nao
  nao --> kho
  nap --> kho
  evals -.kiểm tra.-> nao
```

## Quy tắc đọc nhanh

- Muốn hiểu **một câu hỏi đi qua đâu**: đọc `main.py` → `agent_logic.py` → (`rag_service.py` nếu cần tra) → `ollama_client.py`.
- Muốn hiểu **dữ liệu lưu ở đâu**: đọc `textstores/sqlite_store.py` + `vectorstores/faiss_persist_store.py`.
- Muốn **kiểm tra chất lượng**: chạy `npm run eval` rồi đọc `evals/run_evals.py`.
- Muốn **nạp thêm kiến thức**: thêm vào `seed_embeddings.py` rồi chạy lại, hoặc gọi API `/admin/ingest`.

## Bảng môi trường nên biết

| Biến môi trường | Ý nghĩa | Mặc định |
|------------------|---------|----------|
| `OLLAMA_BASE_URL` | Địa chỉ chuyên gia AI | `http://ollama:11434` |
| `OLLAMA_CHAT_MODEL` | Model để trò chuyện | `llama3.2` |
| `OLLAMA_EMBED_MODEL` | Model để tạo dấu vân tay | `nomic-embed-text` |
| `OLLAMA_CHAT_TEMPERATURE` | Độ "ngẫu nhiên" khi sinh câu trả lời (0 = luôn giống nhau) | mặc định Ollama (~0.8) |
| `OLLAMA_CHAT_SEED` | Số seed cho RNG, dùng để chạy lặp lại được | không đặt |
| `TEXT_BACKEND` | Loại tủ nội dung | `sqlite` |
| `TEXT_DB_PATH` | Đường dẫn file SQLite | `/data/text/documents.db` |
| `VECTOR_BACKEND` | Loại tủ vector | `faiss` |
| `FAISS_PATH` | Đường dẫn file FAISS | `/data/faiss/index.bin` |
| `VECTOR_DIM` | Số chiều của dấu vân tay | `768` |
| `DEBUG_AGENT` | Bật log chi tiết của thủ thư | `0` (tắt) |
