r"""Bandingkan mode retrieval (vector, BM25, hybrid, hybrid+rerank) untuk satu pertanyaan.

Alat bantu Module 19 Bagian 4, diperluas di Module 20 dengan kolom rerank. Dijalankan di
dalam container api lewat stdin, jadi tidak perlu rebuild image:

  Git Bash:
    docker compose exec -T api python - "pertanyaan" "potongan teks" < scripts/cari_posisi.py
  PowerShell:
    Get-Content -Raw scripts\cari_posisi.py | docker compose exec -T api python - "pertanyaan" "potongan teks"

Argumen:
  pertanyaan     query yang dicari (seperti yang diketik user di chat)
  potongan teks  (opsional) sepotong ISI dokumen yang diharapkan muncul -
                 bukan pertanyaannya lagi. Tanpa ini, hanya tabel peringkat.
  --top N        jumlah baris tabel (default 10)

File ini sengaja ASCII saja: pipe PowerShell 5.1 merusak huruf non-ASCII.
"""
import os
import sys

import httpx

from app.embeddings import embed_text
from app.reranker import Reranker
from app.vector_store import VectorStore

OPENSEARCH_BASE_URL = os.environ.get("OPENSEARCH_BASE_URL", "http://opensearch:9200")
OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://ollama:11434")
INDEX_NAME = "teddy-docs"
# Sama dengan app/main.py: model reranker diatur lewat env di docker-compose.yml
RERANK_MODEL = os.environ.get("RERANK_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2")

# Jumlah chunk yang benar-benar dikirim ke model oleh /chat/stream (app/main.py).
# Tiga kolom pertama = use_reranking=false; "Hyb+Rerank" = default /chat/stream.
SENT_TO_MODEL = {"Vector": 6, "BM25": 6, "Hybrid": 3, "Hyb+Rerank": 3}
CANDIDATE_POOL = 20  # default search_hybrid(), sama dengan /chat/stream


def short_id(doc_id: str) -> str:
    name, _, chunk = doc_id.rpartition("-")
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    if len(stem) > 17:
        stem = stem[:16] + "~"
    return f"{stem}.{ext}#{chunk}" if ext else f"{stem}#{chunk}"


def parse_args(argv: list[str]) -> tuple[str, str | None, int]:
    top = 10
    if "--top" in argv:
        i = argv.index("--top")
        top = int(argv[i + 1])
        argv = argv[:i] + argv[i + 2:]
    if not argv:
        sys.exit('Pakai: python - "pertanyaan" ["potongan teks"] [--top N]')
    return argv[0], (argv[1] if len(argv) > 1 else None), top


def main() -> None:
    query, potongan, top = parse_args(sys.argv[1:])
    store = VectorStore(base_url=OPENSEARCH_BASE_URL, index_name=INDEX_NAME)
    total = httpx.get(f"{OPENSEARCH_BASE_URL}/{INDEX_NAME}/_count").json()["count"]
    query_embedding = embed_text(query, base_url=OLLAMA_BASE_URL)

    # Vector & BM25 diambil sedalam seluruh index supaya posisi pasti selalu ketemu.
    # Hybrid memakai candidate_pool=20 seperti /chat/stream: chunk yang tidak masuk
    # 20 besar di BM25 maupun vector memang tidak pernah punya skor RRF.
    hybrid = store.search_hybrid(
        query, query_embedding, top_k=CANDIDATE_POOL, candidate_pool=CANDIDATE_POOL
    )
    hasil = {
        "Vector": store.search(query_embedding, top_k=total),
        "BM25": store.search_bm25(query, top_k=total),
        "Hybrid": hybrid,
        # Sama seperti /chat/stream: 20 kandidat hybrid disortir ulang cross-encoder
        "Hyb+Rerank": Reranker(RERANK_MODEL).rerank(query, hybrid, top_k=CANDIDATE_POOL),
    }
    cocok = set()
    if potongan:
        for daftar in hasil.values():
            cocok.update(r["_id"] for r in daftar if potongan in r["text"])

    print(f"Pertanyaan : {query}")
    if potongan:
        print(f"Potongan   : {potongan}")
    print(f"Index      : {INDEX_NAME} ({total} chunk)\n")

    col = 27
    print(f"{'#':>3}  " + "".join(f"{m + ' (kirim ' + str(n) + ')':<{col}}" for m, n in SENT_TO_MODEL.items()))
    print("-" * (5 + col * len(SENT_TO_MODEL)))
    for rank in range(top):
        cells = []
        for mode, daftar in hasil.items():
            if rank >= len(daftar):
                cells.append(f"{'':<{col}}")
                continue
            doc_id = daftar[rank]["_id"]
            mark = "*" if doc_id in cocok else " "
            cells.append(f"{mark}{short_id(doc_id):<{col - 1}}")
        print(f"{rank:>3}  " + "".join(cells))
        batas = [n == rank + 1 for n in SENT_TO_MODEL.values()]
        if any(batas):
            print(f"{'':>5}" + "".join(f"{'^ batas dikirim' if b else '':<{col}}" for b in batas))
    skor_key = {"Hybrid": "rrf_score", "Hyb+Rerank": "rerank_score"}
    print("\nSkor #0:  " + "   ".join(
        f"{m} {d[0][skor_key.get(m, 'score')]:.4f}" for m, d in hasil.items() if d
    ))

    if not potongan:
        return
    print(f"\nPosisi chunk berisi potongan ({len(cocok)} chunk, ditandai * di tabel):")
    if not cocok:
        print("  Tidak ada chunk yang memuat potongan itu. Cek ejaan/spasi, atau apakah")
        print("  argumen kedua tertukar dengan pertanyaan (harus ISI dokumen).")
        return
    for doc_id in sorted(cocok):
        parts = []
        for mode, daftar in hasil.items():
            pos = next((i for i, r in enumerate(daftar) if r["_id"] == doc_id), None)
            if pos is None and mode == "BM25":
                parts.append("BM25 tidak ada kata yang cocok")
            elif pos is None:
                parts.append(f"{mode} di luar {CANDIDATE_POOL} kandidat")
            else:
                ok = "DIKIRIM" if pos < SENT_TO_MODEL[mode] else "tidak dikirim"
                parts.append(f"{mode} #{pos} ({ok})")
        print(f"  {doc_id}\n    " + " | ".join(parts))


main()
