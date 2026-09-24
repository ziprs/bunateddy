import os
from typing import Literal

import httpx
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from app.embeddings import embed_text
from app.ingest import ingest_document
from app.ollama_client import OllamaClient
from app.reranker import Reranker
from app.system_prompt import (
    TEDDY_SYSTEM_PROMPT,
    TEDDY_SYSTEM_PROMPT_NO_CONTEXT,
    TEDDY_SYSTEM_PROMPT_RAG_OFF,
)
from app.vector_store import VectorStore

app = FastAPI(title="BUNTED")
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")

OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")

ollama_client = OllamaClient(
    base_url=OLLAMA_BASE_URL,
    model=os.environ.get("OLLAMA_MODEL", "llama3.2:3b"),
    temperature=(
        float(os.environ["OLLAMA_TEMPERATURE"]) if os.environ.get("OLLAMA_TEMPERATURE") else None
    ),
)

KNOWLEDGE_BASE_PATH = os.environ.get("KNOWLEDGE_BASE_PATH", "/app/knowledge-base")
OPENSEARCH_BASE_URL = os.environ.get("OPENSEARCH_BASE_URL", "http://localhost:9200")
vector_store = VectorStore(base_url=OPENSEARCH_BASE_URL, index_name="teddy-docs")

RERANK_ENABLED = os.environ.get("RERANK_ENABLED", "true").lower() == "true"
RERANK_MODEL = os.environ.get("RERANK_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2")
reranker = Reranker(RERANK_MODEL) if RERANK_ENABLED else None

SUPPORTED_EXTENSIONS = (".md", ".txt", ".pdf")


def list_knowledge_base_documents() -> list[str]:
    if not os.path.isdir(KNOWLEDGE_BASE_PATH):
        return []
    return sorted(
        f for f in os.listdir(KNOWLEDGE_BASE_PATH)
        if f.endswith(SUPPORTED_EXTENSIONS)
    )


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatStreamRequest(BaseModel):
    messages: list[ChatMessage]
    use_rag: bool = True
    search_method: Literal["vector", "bm25", "hybrid"] = "hybrid"
    use_reranking: bool = True


HISTORY_WINDOW = 10


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.post("/chat/stream")
def chat_stream(request: ChatStreamRequest) -> StreamingResponse:
    if not request.messages or request.messages[-1].role != "user":
        raise HTTPException(
            status_code=400,
            detail="messages harus non-kosong dan elemen terakhir harus role 'user'",
        )

    recent = request.messages[-HISTORY_WINDOW:]
    last_user_message = recent[-1].content

    if request.use_rag:
        try:
            do_rerank = request.use_reranking and reranker is not None
            pool_size = 20 if do_rerank else (3 if request.search_method == "hybrid" else 6)

            if request.search_method == "bm25":
                candidates = vector_store.search_bm25(last_user_message, top_k=pool_size)
            elif request.search_method == "hybrid":
                query_embedding = embed_text(last_user_message, base_url=OLLAMA_BASE_URL)
                candidates = vector_store.search_hybrid(
                    query_text=last_user_message,
                    query_embedding=query_embedding,
                    top_k=pool_size,
                )
            else:
                query_embedding = embed_text(last_user_message, base_url=OLLAMA_BASE_URL)
                candidates = vector_store.search(query_embedding, top_k=pool_size)

            results = reranker.rerank(last_user_message, candidates, top_k=3) if do_rerank else candidates
        except httpx.HTTPError:
            results = []
    else:
        results = []

    if request.use_rag and results:
        context = "\n\n".join(
            f"[{r['metadata']['source']}]\n{r['text']}" for r in results
        )
        system_prompt = TEDDY_SYSTEM_PROMPT
        grounded_content = f"Konteks:\n{context}\n\nPertanyaan: {last_user_message}"
    elif request.use_rag:
        system_prompt = TEDDY_SYSTEM_PROMPT_NO_CONTEXT
        grounded_content = last_user_message
    else:
        system_prompt = TEDDY_SYSTEM_PROMPT_RAG_OFF
        grounded_content = last_user_message

    ollama_messages = [{"role": "system", "content": system_prompt}]
    ollama_messages += [{"role": m.role, "content": m.content} for m in recent[:-1]]
    ollama_messages.append({"role": "user", "content": grounded_content})

    return StreamingResponse(
        ollama_client.chat_stream(ollama_messages), media_type="text/plain"
    )


@app.get("/", response_class=HTMLResponse)
def chat_page(request: Request):
    return templates.TemplateResponse(request, "chat.html")


@app.get("/upload", response_class=HTMLResponse)
def upload_page(request: Request):
    return templates.TemplateResponse(
        request,
        "upload.html",
        {"message": None, "documents": list_knowledge_base_documents()},
    )


@app.post("/upload", response_class=HTMLResponse)
def upload_document(request: Request, file: UploadFile = File(...)):
    # basename(): cegah nama file berisi path (mis. "../../x") keluar dari folder knowledge base
    filename = os.path.basename(file.filename or "")
    if not filename.endswith(SUPPORTED_EXTENSIONS):
        message = f"Format '{filename}' tidak didukung. Gunakan salah satu: .md, .txt, .pdf"
        return templates.TemplateResponse(
            request,
            "upload.html",
            {"message": message, "documents": list_knowledge_base_documents()},
            status_code=400,
        )

    os.makedirs(KNOWLEDGE_BASE_PATH, exist_ok=True)
    dest_path = os.path.join(KNOWLEDGE_BASE_PATH, filename)
    with open(dest_path, "wb") as f:
        f.write(file.file.read())

    try:
        count = ingest_document(dest_path)
        message = f"Dokumen '{filename}' berhasil diunggah dan di-index ({count} chunk)."
    except httpx.HTTPError:
        message = (
            f"Dokumen '{filename}' berhasil disimpan, tapi belum sempat di-index "
            "(OpenSearch belum terjangkau) — akan otomatis diproses begitu pipeline-nya berjalan."
        )
    return templates.TemplateResponse(
        request,
        "upload.html",
        {"message": message, "documents": list_knowledge_base_documents()},
    )
