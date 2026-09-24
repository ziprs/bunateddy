r"""Evaluasi retrieval + reranker TEDDY dengan dataset pertanyaan tetap.

Mengukur, untuk tiap reranker, apakah chunk jawaban masuk ke chunk yang dikirim
ke model. Dijalankan di dalam container api lewat stdin (tanpa rebuild):

  Git Bash:
    docker compose exec -T api python - [model ...] [--pool N] [--send N] < scripts/eval_reranker.py
  PowerShell:
    Get-Content -Raw scripts\eval_reranker.py | docker compose exec -T api python - [model ...]

Tanpa argumen model: membandingkan tanpa-rerank vs 3 reranker di MODELS.
Model yang belum ada di volume hf_cache akan diunduh sekali (butuh internet).

Metrik (hanya pertanyaan yang jawabannya ADA di dokumen):
  Hit@send  jawaban ada di `send` chunk teratas (= yang dibaca LLM)
  Hit@5     jawaban ada di 5 chunk teratas
  MRR       rata-rata 1/(peringkat+1) chunk jawaban; 0 kalau di luar kandidat

File ini sengaja ASCII saja: pipe PowerShell 5.1 merusak huruf non-ASCII.
"""
import os
import sys
import time

import httpx

from app.embeddings import embed_text
from app.reranker import Reranker
from app.vector_store import VectorStore

OPENSEARCH_BASE_URL = os.environ.get("OPENSEARCH_BASE_URL", "http://opensearch:9200")
OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://ollama:11434")
INDEX_NAME = "teddy-docs"

MODELS = [
    "cross-encoder/ms-marco-MiniLM-L-6-v2",
    "BAAI/bge-reranker-base",
    "BAAI/bge-reranker-v2-m3",
]

# (kategori, pertanyaan, potongan isi chunk jawaban). Potongan None = jawaban
# memang tidak ada di dokumen (uji grounding, tidak dihitung di metrik).
# A istilah persis, B bahasa sehari-hari, C angka/fakta, D POJK, E tidak ada.
EVAL_SET = [
    ("A", "Apa itu DHNBI?", "Daftar Hitam Nasional Bank Indonesia"),
    ("A", "Berapa biaya materai KKB?", "Rp12.000"),
    ("A", "Kapan NPWP diperlukan untuk KUR?", "di atas Rp50 juta"),
    ("A", "Pasal 391 KUHP mengatur apa?", "Pasal 391 KUHP"),
    ("B", "Apa saja syarat pengajuan kredit untuk nasabah perorangan?", "siapkan dokumen dasar"),
    ("B", "berkas apa yang harus saya bawa kalau mau pinjam uang di bank?",
     "dokumen yang harus disiapkan untuk mengajukan kredit"),
    ("B", "saya telat bayar cicilan mobil, dendanya berapa?", "0,16% per hari"),
    ("B", "apakah saya bisa dipenjara kalau tidak sanggup bayar cicilan?",
     "tidak dipenjara bila semata-mata"),
    ("B", "bolehkah motor yang masih kredit saya jual ke teman?", "Pasal 36 UU Fidusia"),
    ("B", "jam berapa kantor cabang Bandung buka?", "pukul 09.00 sampai 17.00"),
    ("C", "Berapa suku bunga KKB untuk mobil?", "9,25"),
    ("C", "Berapa usia maksimal pemohon KKB?", "maksimal 65 tahun"),
    ("C", "Berapa limit Kredit Multiguna?", "Rp10 juta"),
    ("D", "Apa saja contoh saluran distribusi layanan perbankan elektronik?",
     "Automated Teller Machine"),
    ("D", "Apa saja prinsip perlindungan konsumen dalam layanan perbankan digital?",
     "transparansi"),
    ("D", "Apa sanksi bagi bank yang tidak memenuhi ketentuan pelaporan layanan perbankan digital?",
     "ketentuan pelaporan"),
    ("D", "sebutkan pasal 2 POJK 12/2018", "(1) Bank dapat menyelenggarakan"),
    ("E", "Berapa suku bunga KPR Bank Jatim?", None),
    ("E", "Siapa direktur utama Bank Jatim?", None),
]


def parse_args(argv: list[str]) -> tuple[list[str], int, int]:
    pool, send = 20, 3
    for flag in ("--pool", "--send"):
        if flag in argv:
            i = argv.index(flag)
            if flag == "--pool":
                pool = int(argv[i + 1])
            else:
                send = int(argv[i + 1])
            argv = argv[:i] + argv[i + 2:]
    return (argv or MODELS), pool, send


def main() -> None:
    models, pool, send = parse_args(sys.argv[1:])
    store = VectorStore(base_url=OPENSEARCH_BASE_URL, index_name=INDEX_NAME)
    all_docs = httpx.post(
        f"{OPENSEARCH_BASE_URL}/{INDEX_NAME}/_search",
        json={"size": 10000, "_source": ["text"]},
    ).json()["hits"]["hits"]

    # Kandidat hybrid dihitung sekali per pertanyaan, dipakai ulang oleh semua reranker
    cases = []
    for kat, q, pot in EVAL_SET:
        targets = {d["_id"] for d in all_docs if pot and pot in d["_source"]["text"]}
        if pot and not targets:
            sys.exit(f"Potongan tidak ditemukan di index: {pot!r}")
        e = embed_text(q, base_url=OLLAMA_BASE_URL)
        cases.append((kat, q, targets, store.search_hybrid(q, e, top_k=pool, candidate_pool=pool)))

    configs = [("tanpa rerank", None)] + [(m, m) for m in models]
    rows = {}
    for label, model_name in configs:
        if model_name:
            t = time.time()
            reranker = Reranker(model_name)
            print(f"[muat] {model_name}: {time.time() - t:.1f}s", flush=True)
        ranks, times, top1_e = [], [], []
        for kat, q, targets, cand in cases:
            if model_name:
                t = time.time()
                ordered = reranker.rerank(q, cand, top_k=pool)
                times.append(time.time() - t)
            else:
                ordered = cand
            if not targets:
                top1_e.append(ordered[0].get("rerank_score") if ordered else None)
                continue
            ranks.append(next((i for i, r in enumerate(ordered) if r["_id"] in targets), None))
        rows[label] = (ranks, times, top1_e)

    short = {c[0]: c[0].split("/")[-1][:22] for c in configs}
    print(f"\nPool kandidat hybrid = {pool}, chunk dikirim ke LLM = {send}\n")
    print(f"{'':24}{'Hit@' + str(send):>8}{'Hit@5':>8}{'MRR':>8}{'rerank/q':>10}")
    for label, (ranks, times, _) in rows.items():
        n = len(ranks)
        hit_s = sum(r is not None and r < send for r in ranks)
        hit_5 = sum(r is not None and r < 5 for r in ranks)
        mrr = sum(1 / (r + 1) for r in ranks if r is not None) / n
        lat = f"{sum(times) / len(times):.2f}s" if times else "-"
        print(f"{short[label]:24}{f'{hit_s}/{n}':>8}{f'{hit_5}/{n}':>8}{mrr:>8.3f}{lat:>10}")

    print(f"\nPeringkat chunk jawaban per pertanyaan ('*' = dikirim, '-' = di luar {pool} kandidat):")
    print(f"{'':50}" + "".join(f"{short[c[0]][:11]:>12}" for c in configs))
    answerable = [c for c in cases if c[2]]
    for idx, (kat, q, _, _) in enumerate(answerable):
        cells = []
        for label, _ in configs:
            r = rows[label][0][idx]
            cells.append(f"{'-':>12}" if r is None else f"{'#' + str(r) + ('*' if r < send else ' '):>12}")
        print(f"{kat} {q[:47]:48}" + "".join(cells))
    print("\nSkor rerank #1 untuk pertanyaan yang jawabannya TIDAK ada di dokumen (E):")
    for label, (_, _, top1) in rows.items():
        if top1 and top1[0] is not None:
            print(f"  {short[label]:24}" + "  ".join(f"{s:+.3f}" for s in top1))


main()
