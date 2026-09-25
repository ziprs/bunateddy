# CLAUDE.md — panduan sesi Claude untuk proyek TEDDY (BUNTED)

## Mesin baru / belum pernah dijalankan

Kalau `docker compose ps` kosong atau `.env` belum ada, jalankan **README.md → "Setup dari nol"**
langkah 0–7 berurutan, dan verifikasi tiap langkah sebelum lanjut (jangan hanya menjalankan perintah):

- `curl localhost:8000/health` → `{"status":"ok"}`
- `docker compose exec ollama ollama list` memuat `qwen3.5:9b` dan `nomic-embed-text`
- `curl localhost:9200/teddy-docs/_count` ± 256
- smoke test langkah 7: `rag` + sumber, `sql` (pending 5 dengan data demo), `blocked: true` untuk budi.umum

Cek dulu ada/tidaknya GPU NVIDIA (`nvidia-smi`); tanpa GPU pakai `docker-compose.cpu.yml` (README langkah 2).
Hal yang butuh tindakan pengguna: membuat akun & API key Langfuse (langkah 8) — tanyakan, jangan dikarang.

## Konteks proyek

- Proyek latihan pelatihan *Building Enterprise AI Chatbot with Private LLM & RAG*. Status: **Modul 1–29 selesai**;
  berikutnya Modul 30 (stress testing), 31, 32. Teks modul dari pengguna biasanya ditempel ke chat.
- Modul memakai nama **NALA** (`Nala/`, `nala-docs`, `nala_admin`, `nala123`, …). Di sini **selalu TEDDY**:
  index `teddy-docs`, db `teddy_operasional`, role `teddy_admin/_readonly/_writer/_app`, password demo `teddy123`,
  prefix Redis `teddy:`. UI & persona: "BUNTED" / "BUNA TEDDY".
- Semua data nasabah fiktif. Kode modul adalah acuan: sesuaikan dengan kode yang sudah ada, dan kalau
  instruksi modul keliru atau merusak (mis. reset volume database), sampaikan ke pengguna, jangan diam-diam diikuti.

## Konvensi

- **Satu commit per modul**: `Module N: ringkasan` (bahasa Indonesia). Push ke `origin main` hanya bila diminta.
- Akhir baris: `app/main.py`, `app/ingest.py`, `docker-compose.yml` **CRLF**; file lain LF. Pertahankan
  (`git config core.autocrlf false`). Edit file CRLF dengan cara yang tidak mengubah akhir baris.
- `api` & `worker` tidak bind-mount kode → setelah mengubah `app/`: `docker compose up -d --build api worker`.
- Ubah CSS/JS → naikkan versi aset `?v=...` di `app/templates/*.html`.
- Identitas & role hanya dari sesi (`get_current_user`), tidak pernah dari body request.
- Uji perubahan secara nyata (curl/browser/psql) sebelum menyatakan selesai; laporkan hasil apa adanya,
  termasuk yang gagal.
- Jangan commit `.env`, deck pelatih (`*.pptx`), atau logo brand.

## Pitfalls

- OpenSearch single-node: index `teddy-docs` harus `number_of_replicas: 0`; setelah hapus/re-ingest jalankan
  `_forcemerge?only_expunge_deletes=true`, kalau tidak k-NN mengembalikan < top_k.
- `seed.sql` hanya jalan pada volume kosong; perubahan skema di DB yang sudah ada dijalankan manual.
- Cache jawaban memuat role di key; dikosongkan setelah ingest (worker) dan setelah insert data operasional.
- Rate limit 20 chat/menit per user — uji beruntun bisa kena 429.
- Windows PowerShell 5.1: hindari `curl` dengan JSON; pakai Git Bash atau `Invoke-RestMethod`.
- Git Bash mengubah argumen berawalan `/` menjadi path Windows saat memanggil `docker` → pakai `bash -c '...'` atau `MSYS_NO_PATHCONV=1`.
