# BUNTED — Buna Teddy Assistant (proyek TEDDY)

Chatbot internal berbasis **LLM privat + RAG** untuk menjawab pertanyaan staf seputar SOP, kebijakan,
dan data operasional (pengajuan kredit & klaim asuransi, data fiktif). Semua komponen berjalan lokal
lewat Docker Compose — tidak ada data yang dikirim ke layanan LLM cloud.

Dibangun mengikuti pelatihan *Building Enterprise AI Chatbot with Private LLM & RAG*.
**Status: Modul 1–29 selesai** (satu commit per modul, lihat `git log`). Berikutnya: Modul 30 (stress testing),
31 (peta arsitektur RAG), 32 (etika & governance).

> Materi modul memakai nama proyek **NALA** (`Nala/`, `nala-docs`, `nala_admin`, …).
> Di repo ini semuanya **TEDDY**: index `teddy-docs`, database `teddy_operasional`, role `teddy_*`.

## Kemampuan

- **Chat dua mode** — *Agent* (LangGraph memilih tool dokumen SOP dan/atau data operasional) dan
  *Chat RAG* (streaming token demi token, metode pencarian bisa dipilih).
- **RAG** — ekstrak & chunk dokumen, embedding `nomic-embed-text` (768 dim), pencarian **hybrid**
  BM25 + vector (RRF) di OpenSearch, **rerank** `BAAI/bge-reranker-base`, jawaban menyebut sumber.
- **Agent** — tool `cari_dokumen_sop` + `query_data_operasional` (query builder aman, bukan SQL bebas),
  batas `MAX_TOOL_ROUNDS` + `force_answer`.
- **Keamanan** — login sesi, RBAC (data nasabah hanya Staff Finance & Supervisor), audit log append-only.
- **Operasional** — Redis (cache jawaban, antrean upload + worker, rate limit), Airflow (ingest batch),
  Langfuse (trace setiap jawaban), Adminer (GUI database).
- **UI** — tema gelap/terang, badge asal jawaban (Dokumen SOP / Data operasional / Dari cache /
  Akses ditolak / Tanpa tool), chip sumber dokumen, upload drag-and-drop dengan progres, responsif.

## Layanan (docker-compose.yml)

| Service | Port host | Fungsi |
|---|---|---|
| `api` (container `bunted-api`) | 8000 | FastAPI + UI + agent + reranker (CPU) |
| `worker` | – | RQ worker: ingest dokumen dari antrean |
| `ollama` | 11434 | LLM `qwen3.5:9b` + embedding `nomic-embed-text` |
| `opensearch` / `opensearch-dashboards` | 9200 / 5601 | Index `teddy-docs` (BM25 + k-NN) |
| `postgres` / `adminer` | 5432 / 8081 | Data operasional + `audit_log` / GUI database |
| `redis` | 6379 | Cache, antrean, rate limit |
| `airflow` | 8080 | DAG `ingest_documents` |
| `langfuse` / `langfuse-db` | 3000 / – | Observability |

## Prasyarat

- **Docker Desktop** (Compose v2.24+) dan **Git**.
- RAM **16 GB minimum** (stack ± 6 GB + model ± 6 GB); disk kosong **± 25 GB** (image + model).
- **GPU NVIDIA** disarankan (kelas: RTX 5060 Ti 16 GB, qwen3.5:9b 100% GPU). Tanpa GPU NVIDIA → pakai
  `docker-compose.cpu.yml` (lihat langkah 2); jawaban jauh lebih lambat.
- Internet untuk unduhan pertama (image Docker, model Ollama, model reranker dari Hugging Face).

---

## Setup dari nol (ikuti berurutan)

Perintah ditulis untuk **Git Bash / macOS / Linux**. Di PowerShell, lihat catatan di bagian *Pitfalls*.

### 0. Clone

```bash
git clone -c core.autocrlf=false https://github.com/ziprs/bunateddy.git TEDDY
cd TEDDY
```

`core.autocrlf=false` menjaga akhir baris persis seperti di repo (`app/main.py`, `app/ingest.py`,
`docker-compose.yml` sengaja CRLF; file lain LF).

### 1. Buat `.env`

```bash
cp .env.example .env
gen() { python -c "import secrets; print(secrets.token_urlsafe(48))"; }
sed -i "s|^LANGFUSE_NEXTAUTH_SECRET=.*|LANGFUSE_NEXTAUTH_SECRET=$(gen)|" .env
sed -i "s|^LANGFUSE_SALT=.*|LANGFUSE_SALT=$(gen)|" .env
sed -i "s|^POSTGRES_ADMIN_PASSWORD=.*|POSTGRES_ADMIN_PASSWORD=$(gen)|" .env
sed -i "s|^SESSION_SECRET=.*|SESSION_SECRET=$(gen)|" .env
# Key Langfuse dikosongkan dulu (tracing nonaktif); diisi di langkah 8.
sed -i "s|^LANGFUSE_PUBLIC_KEY=.*|LANGFUSE_PUBLIC_KEY=|; s|^LANGFUSE_SECRET_KEY=.*|LANGFUSE_SECRET_KEY=|" .env
```

`.env` tidak pernah di-commit. `POSTGRES_ADMIN_PASSWORD` hanya berlaku saat volume database pertama
kali dibuat — jangan diganti setelahnya.

### 2. Pilih mode GPU atau CPU

- **Ada GPU NVIDIA** (driver terpasang, Docker Desktop bisa akses GPU): tidak perlu apa-apa.
- **Tanpa GPU NVIDIA** (termasuk Mac): tambahkan ke `.env`
  ```bash
  echo 'COMPOSE_FILE=docker-compose.yml;docker-compose.cpu.yml' >> .env   # Windows
  # echo 'COMPOSE_FILE=docker-compose.yml:docker-compose.cpu.yml' >> .env # macOS/Linux
  ```
  Opsional: buka komentar blok `api` di `docker-compose.cpu.yml` untuk memakai `llama3.2:3b` (lebih cepat, kualitas turun).

Jika **Ollama desktop** berjalan di host, matikan dulu (port 11434 bentrok dengan container `ollama`).

### 3. Build & jalankan

```bash
docker compose up -d --build
docker compose ps
```

Build pertama lama (image `api` ± 1,9 GB karena torch CPU + sentence-transformers). Pertama kali `api`
start, model reranker `BAAI/bge-reranker-base` (± 1 GB) diunduh ke volume `hf_cache` — tunggu sampai:

```bash
until curl -sf localhost:8000/health; do sleep 5; done; echo " api siap"
```

### 4. Unduh model Ollama

```bash
docker compose exec ollama ollama pull qwen3.5:9b
docker compose exec ollama ollama pull nomic-embed-text
docker compose exec ollama ollama pull llama3.2:3b   # opsional: rollback / mode CPU
```

### 5. Data operasional demo (opsional, disarankan)

`db/seed.sql` otomatis membuat tabel, role, dan `audit_log`, tapi hanya 2 pengajuan + 1 klaim.
Untuk menyamakan dengan data kelas (13 pengajuan + 12 klaim, fiktif):

```bash
docker compose exec -T postgres psql -U teddy_admin -d teddy_operasional < db/demo_data.sql
```

### 6. Index knowledge base

Dokumen ada di `knowledge-base/` (6 file). Ingest semuanya, lalu set replica 0 (OpenSearch single-node):

```bash
docker compose exec api python -c "from app.ingest import ingest_documents; print(ingest_documents('/app/knowledge-base'), 'chunk')"
curl -s -XPUT localhost:9200/teddy-docs/_settings -H 'Content-Type: application/json' -d '{"index":{"number_of_replicas":0}}'
curl -s localhost:9200/teddy-docs/_count
```

Hasil yang diharapkan ± **256 chunk**. Alternatif: trigger DAG `ingest_documents` di Airflow, atau unggah lewat halaman Knowledge Base.

### 7. Verifikasi (smoke test)

```bash
curl -s -c /tmp/sari.txt -o /dev/null -w "login sari %{http_code}\n" -X POST localhost:8000/login -d 'username=sari.finance&password=teddy123'
curl -s -c /tmp/budi.txt -o /dev/null -w "login budi %{http_code}\n" -X POST localhost:8000/login -d 'username=budi.umum&password=teddy123'
ask() { curl -s -b "/tmp/$1.txt" -X POST localhost:8000/chat -H 'Content-Type: application/json' -d "{\"message\": \"$2\"}"; echo; }
ask sari "Apa saja syarat pengajuan kredit untuk nasabah perorangan?"   # tool_used=rag, sources berisi file SOP
ask sari "Berapa banyak pengajuan kredit yang statusnya pending?"       # tool_used=sql, jawaban 5 (dengan data demo)
ask budi "Berapa banyak pengajuan kredit yang statusnya pending?"       # blocked=true, tidak ada angka
docker compose exec postgres psql -U teddy_admin -d teddy_operasional -c "SELECT user_id, tool_dipanggil, akses_diizinkan FROM audit_log ORDER BY id DESC LIMIT 3;"
```

Harapan: login `303`, pertanyaan pertama `rag` + sumber, kedua `sql`, ketiga `blocked: true`,
dan tiga baris baru di `audit_log` (baris budi `f`). Lalu buka http://localhost:8000 di browser.

### 8. Langfuse (opsional — tracing)

1. Buka http://localhost:3000 → *Sign up* (akun lokal) → buat organisasi & project.
2. *Settings → API Keys → Create* → salin ke `.env` (`LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`).
3. `docker compose up -d api` (container dibuat ulang dengan env baru). Trace muncul setiap kali chat.

---

## Akun & URL

| Apa | URL | Login |
|---|---|---|
| Aplikasi BUNTED | http://localhost:8000 | `budi.umum` (Staff Umum), `sari.finance` (Staff Finance), `andi.super` (Supervisor) — password `teddy123` |
| Adminer | http://localhost:8081 | System **PostgreSQL**, server `postgres`, db `teddy_operasional`; `teddy_app` / `app_dev_only` (hanya audit_log) atau `teddy_admin` / nilai `POSTGRES_ADMIN_PASSWORD` |
| Airflow | http://localhost:8080 | `admin` / `docker compose exec airflow bash -c 'cat /opt/airflow/standalone_admin_password.txt'` |
| Langfuse | http://localhost:3000 | akun yang dibuat di langkah 8 |
| OpenSearch Dashboards | http://localhost:5601 | tanpa login |

Semua password di atas **dev-only** (demo kelas), jangan dipakai di produksi.

## Perintah sehari-hari

```bash
docker compose up -d                       # setelah PC restart (opensearch/airflow sering Exited)
docker compose up -d --build api worker    # WAJIB setelah mengubah kode di app/ (api tidak bind-mount)
docker compose logs -f api                 # log aplikasi
docker compose logs -f worker              # progres ingest dari upload
docker compose exec ollama ollama ps       # model termuat & GPU/CPU
docker compose exec redis redis-cli --scan --pattern 'teddy:*'   # isi cache & rate limit
```

Alat evaluasi (dijalankan di container `api`, tanpa rebuild):

```bash
docker compose exec -T api python - "pertanyaan" "potongan teks target" < scripts/cari_posisi.py   # posisi chunk per metode
docker compose exec -T api python - < scripts/eval_reranker.py                                      # Hit@3/MRR per reranker
docker compose exec api python -m app.run_evaluation                                                 # evaluasi RAG Modul 21
```

## Struktur & peta modul

```
app/
  main.py            FastAPI: halaman, /chat (agent), /chat/stream (RAG), /upload, /data-operasional
  ollama_client.py   klien Ollama (chat, stream, tools, temperature, think)
  system_prompt.py   prompt TEDDY (RAG, tanpa konteks, RAG mati, agent)
  ingest.py          extract_text, chunk_text/chunk_markdown, ingest_document(s)
  embeddings.py      embed_text (nomic-embed-text)
  vector_store.py    OpenSearch: search (vector), search_bm25, search_hybrid (RRF)
  reranker.py        cross-encoder
  agent.py           LangGraph: call_model / call_tool (RBAC) / force_answer
  tools/             rag_tool.py, sql_tool.py
  db.py, audit.py    koneksi PostgreSQL per role, log_audit
  auth.py            user demo, sesi
  cache.py, queue.py, jobs.py, rate_limit.py   Redis
  evaluation.py, eval_testset.py, run_evaluation.py, llm_judge.py
  templates/, static/   UI (Jinja2 + CSS/JS tanpa framework)
airflow/dags/        ingest_documents_dag.py
db/                  seed.sql (tabel, role, audit_log), demo_data.sql (data demo fiktif)
knowledge-base/      dokumen sumber RAG
scripts/             cari_posisi.py, eval_reranker.py
```

| Modul | Topik | File utama |
|---|---|---|
| 1–8 | Fondasi: LLM, prompt, Ollama, Docker Compose, FastAPI, UI chat + streaming | `main.py`, `ollama_client.py`, `templates/` |
| 9–10 | Konsep RAG, knowledge base, ekstraksi teks | `knowledge-base/`, `ingest.py` |
| 11–13 | Embedding, OpenSearch, vector store | `embeddings.py`, `vector_store.py` |
| 14–15 | RAG di `/chat/stream`, chunking | `ingest.py`, `system_prompt.py` |
| 16–17 | Upload dokumen, Airflow | `main.py`, `airflow/dags/` |
| 18–20 | BM25, hybrid RRF, reranking | `vector_store.py`, `reranker.py`, `scripts/` |
| 21–22 | Evaluasi RAG, Langfuse | `evaluation.py` dkk., `main.py` |
| 23–26 | PostgreSQL, agent LangGraph, tool SQL, batas putaran | `db/`, `agent.py`, `tools/` |
| 27 | Login, RBAC, audit log | `auth.py`, `audit.py`, `agent.py` |
| 28 | Redis: cache, antrean, rate limit | `cache.py`, `queue.py`, `jobs.py`, `rate_limit.py` |
| 29 | Frontend baru | `templates/`, `static/` |

## Pitfalls yang sudah ditemui

- **Kode berubah tapi perilaku tidak** → `api`/`worker` tidak bind-mount `./app`; rebuild (`up -d --build api worker`).
  Setelah ubah CSS/JS, naikkan `?v=` di template agar browser tidak memakai cache lama.
- **OpenSearch mengembalikan lebih sedikit dari top_k setelah re-ingest** → set `number_of_replicas: 0`,
  lalu `POST teddy-docs/_forcemerge?only_expunge_deletes=true`.
- **Tabel/role baru di `seed.sql` tidak muncul** → seed hanya jalan saat volume `postgres_data` masih kosong.
  Jalankan SQL-nya manual; reset volume menghapus data.
- **Container `ollama` gagal start "could not select device driver nvidia"** → pakai `docker-compose.cpu.yml`.
- **PowerShell 5.1**: `curl` adalah alias `Invoke-WebRequest`; JSON berspasi di `curl.exe -d` rusak → pakai Git Bash,
  `Invoke-RestMethod`, atau `curl.exe --%`. Skrip `scripts/*.py` lewat `Get-Content -Raw file | docker compose exec -T api python - ...`.
- **Git Bash (Windows) mengubah argumen berawalan `/`** jadi path Windows (`/opt/x` → `C:/Program Files/Git/opt/x`)
  sebelum sampai ke container → bungkus dengan `bash -c '...'` atau awali perintah dengan `MSYS_NO_PATHCONV=1`.
- **Rate limit 429 saat uji beruntun** → batas 20 chat/menit per user; tunggu menit berikutnya.

## Batasan yang diketahui (belum produksi)

1. Di percakapan lanjutan model kadang menjawab angka tanpa memanggil tool (badge "Tanpa tool" menandainya).
2. Staff Umum masih bisa membuka halaman Data Operasional (RBAC baru di chat agent).
3. Sesi berbasis cookie: salinan cookie tetap berlaku ≤ 8 jam setelah logout.
4. Akun demo hardcoded dengan password plaintext.
5. Redis tanpa password & port terbuka; rate limit fail-open, fixed window.
6. Ingest lewat Airflow tidak mengosongkan cache jawaban.
