import httpx

from app.embeddings import embed_text
from app.vector_store import VectorStore

RAG_TOOL_SCHEMA = {
    "type": "function",
    "function": {
        "name": "cari_dokumen_sop",
        "description": (
            "Mencari jawaban di dokumen SOP dan kebijakan internal: syarat, dokumen, "
            "biaya, dan prosedur pengajuan kredit (Multiguna, KKB, KUR, Modal Kerja), "
            "sanksi pelanggaran pengajuan kredit, dan peraturan OJK. Gunakan untuk "
            "pertanyaan tentang ATURAN atau PROSEDUR, bukan untuk angka/status transaksi "
            "spesifik milik nasabah tertentu (untuk itu ada tool lain)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Pertanyaan atau topik yang ingin dicari di dokumen",
                },
            },
            "required": ["query"],
        },
    },
}


def rag_search(
    query: str, vector_store: VectorStore, ollama_base_url: str, reranker=None
) -> tuple[str, list[str]]:
    """Return (konteks berlabel sumber untuk LLM, daftar nama file sumber unik untuk UI)."""
    try:
        query_embedding = embed_text(query, base_url=ollama_base_url)
        candidates = vector_store.search_hybrid(
            query_text=query, query_embedding=query_embedding, top_k=20
        )
        results = reranker.rerank(query, candidates, top_k=3) if reranker else candidates[:3]
    except httpx.HTTPError:
        return "Tidak dapat mengakses knowledge base dokumen saat ini.", []

    if not results:
        return "Tidak ditemukan dokumen relevan di knowledge base untuk pertanyaan ini.", []

    # .get(): dokumen uji lama yang dimasukkan manual bisa tidak punya metadata.source
    labels = [r.get("metadata", {}).get("source", "(tanpa nama)") for r in results]
    # dict.fromkeys = dedup yang mempertahankan urutan (tiga chunk bisa dari satu file)
    sumber = list(dict.fromkeys(labels))
    # Label sumber sama seperti konteks /chat/stream, supaya jawaban agent bisa menyebut sumber
    context = "\n\n".join(f"[{label}]\n{r['text']}" for label, r in zip(labels, results))
    return context, sumber
