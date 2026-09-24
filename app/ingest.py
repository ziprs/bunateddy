# app/ingest.py
import os
import re

from pypdf import PdfReader

from app.embeddings import embed_text
from app.vector_store import VectorStore

OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")
OPENSEARCH_BASE_URL = os.environ.get("OPENSEARCH_BASE_URL", "http://localhost:9200")


def _fix_letter_spacing(line: str) -> str:
    """Rapikan baris PDF yang hurufnya terpisah spasi: 'K R E D I T  M U L T I' -> 'KREDIT MULTI'."""
    tokens = [t for t in line.split(" ") if t]
    if len(tokens) < 3 or any(len(t) > 1 for t in tokens):
        return line
    return " ".join(word.replace(" ", "") for word in line.split("  ") if word.strip())


def extract_text(file_path: str) -> str:
    if file_path.endswith(".pdf"):
        reader = PdfReader(file_path)
        pages = []
        for page in reader.pages:
            text = page.extract_text() or ""
            pages.append("\n".join(_fix_letter_spacing(line) for line in text.splitlines()))
        return "\n".join(pages)
    with open(file_path, "r", encoding="utf-8") as f:
        return f.read()


def chunk_text(text: str, chunk_size: int = 500, overlap: int = 50) -> list[str]:
    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunks.append(text[start:end])
        if end >= len(text):
            break
        start = end - overlap
    return chunks


def chunk_markdown(text: str, chunk_size: int = 500, overlap: int = 50) -> list[str]:
    sections = re.split(r"\n(?=#{1,6} )", text)
    chunks = []
    for section in sections:
        section = section.strip()
        if not section:
            continue
        if len(section) <= chunk_size:
            chunks.append(section)
        else:
            chunks.extend(chunk_text(section, chunk_size=chunk_size, overlap=overlap))
    return chunks


def ingest_document(file_path: str) -> int:
    store = VectorStore(base_url=OPENSEARCH_BASE_URL, index_name="teddy-docs")
    store.ensure_index()

    filename = os.path.basename(file_path)
    content = extract_text(file_path)
    chunks = chunk_markdown(content) if filename.endswith(".md") else chunk_text(content)

    for i, chunk in enumerate(chunks):
        embedding = embed_text(chunk, base_url=OLLAMA_BASE_URL)
        store.index_document(
            doc_id=f"{filename}-{i}",
            text=chunk,
            embedding=embedding,
            metadata={"source": filename},
        )

    return len(chunks)


def ingest_documents(folder_path: str) -> int:
    total_chunks = 0
    for filename in sorted(os.listdir(folder_path)):
        if not filename.endswith((".md", ".txt", ".pdf")):
            continue
        total_chunks += ingest_document(os.path.join(folder_path, filename))

    return total_chunks
