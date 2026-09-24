r"""Bandingkan 3 mode retrieval (vector, BM25, hybrid) untuk satu pertanyaan.

Alat bantu Module 19 Bagian 4 (dipakai lagi di Module 20-21). Dijalankan di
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
from app.vector_store import VectorStore

OPENSEARCH_BASE_URL = os.environ.get("OPENSEARCH_BASE_URL", "http://opensearch:9200")
OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://ollama:11434")
INDEX_NAME = "teddy-docs"

# Jumlah chunk yang benar-benar dikirim ke model oleh /chat/stream (app/main.py)
SENT_TO_MODEL = {"Vector": 6, "BM25": 6, "Hybrid": 3}
CANDIDATE_POOL = 20  # default search_hybrid(), sama dengan /chat/stream


def short_id(doc_id: str) -> str:
    name, _, chunk = doc_id.rpartition("-")
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    if len(stem) > 20:
        stem = stem[:19] + "~"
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
    hasil = {
        "Vector": store.search(query_embedding, top_k=total),
        "BM25": store.search_bm25(query, top_k=total),
        "Hybrid": store.search_hybrid(
            query, query_embedding, top_k=2 * CANDIDATE_POOL, candidate_pool=CANDIDATE_POOL
        ),
    }
    cocok = set()
    if potongan:
        for daftar in hasil.values():
            cocok.update(r["_id"] for r in daftar if potongan in r["text"])

    print(f"Pertanyaan : {query}")
    if potongan:
        print(f"Potongan   : {potongan}")
    print(f"Index      : {INDEX_NAME} ({total} chunk)\n")

    col = 28
    print(f"{'#':>3}  " + "".join(f"{m + ' (kirim ' + str(n) + ')':<{col}}" for m, n in SENT_TO_MODEL.items()))
    print("-" * (5 + col * 3))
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
        if rank + 1 == SENT_TO_MODEL["Hybrid"]:
            print(f"{'':>5}{'':<{col * 2}}{'^ batas dikirim (hybrid)'}")
        if rank + 1 == SENT_TO_MODEL["Vector"]:
            print(f"{'':>5}{'^ batas dikirim (vector, bm25)'}")
    print("\nSkor #0:  " + "   ".join(
        f"{m} {d[0]['rrf_score' if m == 'Hybrid' else 'score']:.4f}" for m, d in hasil.items() if d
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
            if pos is None:
                parts.append(f"{mode} di luar {CANDIDATE_POOL} kandidat")
            else:
                ok = "DIKIRIM" if pos < SENT_TO_MODEL[mode] else "tidak dikirim"
                parts.append(f"{mode} #{pos} ({ok})")
        print(f"  {doc_id}\n    " + " | ".join(parts))


main()
