# Dipisah dari app/queue.py & app/main.py: worker mengimpor modul ini lewat path string,
# jadi tidak boleh ikut menyalakan FastAPI atau memuat reranker.
from app.cache import invalidate_answer_cache
from app.ingest import ingest_document


def ingest_document_job(file_path: str) -> dict:
    chunks = ingest_document(file_path)
    # Invalidasi SETELAH dokumen ter-index, bukan saat file disimpan: kalau dibalik,
    # pertanyaan di sela-selanya bisa menyimpan jawaban lama sebagai cache "segar".
    invalidated = invalidate_answer_cache()
    return {"file": file_path, "chunks": chunks, "cache_invalidated": invalidated}
