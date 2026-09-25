import json
import os
from typing import Literal
from urllib.parse import quote

import httpx
import psycopg
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from langfuse import Langfuse
from psycopg.rows import dict_row
from pydantic import BaseModel
from redis import RedisError
from rq.exceptions import NoSuchJobError
from rq.job import Job
from starlette.middleware.sessions import SessionMiddleware

from app.agent import build_agent
from app.audit import log_audit
from app.auth import get_current_user, verify_user
from app.cache import get_cached_answer, invalidate_answer_cache, set_cached_answer
from app.db import get_connection, get_write_connection
from app.embeddings import embed_text
from app.ollama_client import OllamaClient
from app.queue import ingest_queue, redis_conn
from app.rate_limit import check_rate_limit
from app.reranker import Reranker
from app.system_prompt import (
    TEDDY_SYSTEM_PROMPT,
    TEDDY_SYSTEM_PROMPT_AGENT,
    TEDDY_SYSTEM_PROMPT_NO_CONTEXT,
    TEDDY_SYSTEM_PROMPT_RAG_OFF,
)
from app.vector_store import VectorStore

app = FastAPI(title="BUNTED")
# Module 27: SessionMiddleware menandatangani cookie sesi (via itsdangerous) sehingga
# isinya (user_id, role) tidak bisa dipalsu client. Secret asli di .env (SESSION_SECRET).
app.add_middleware(
    SessionMiddleware,
    secret_key=os.environ.get("SESSION_SECRET", "teddy-dev-session-secret-change-me"),
    max_age=8 * 60 * 60,  # 8 jam
)
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")

OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")

ollama_client = OllamaClient(
    base_url=OLLAMA_BASE_URL,
    model=os.environ.get("OLLAMA_MODEL", "llama3.2:3b"),
    temperature=(
        float(os.environ["OLLAMA_TEMPERATURE"]) if os.environ.get("OLLAMA_TEMPERATURE") else None
    ),
    # "true"/"false" untuk model penalaran (qwen3.5); kosong = tidak dikirim ke Ollama
    think=(
        os.environ["OLLAMA_THINK"].lower() == "true" if os.environ.get("OLLAMA_THINK") else None
    ),
)

KNOWLEDGE_BASE_PATH = os.environ.get("KNOWLEDGE_BASE_PATH", "/app/knowledge-base")
OPENSEARCH_BASE_URL = os.environ.get("OPENSEARCH_BASE_URL", "http://localhost:9200")
vector_store = VectorStore(base_url=OPENSEARCH_BASE_URL, index_name="teddy-docs")

RERANK_ENABLED = os.environ.get("RERANK_ENABLED", "true").lower() == "true"
RERANK_MODEL = os.environ.get("RERANK_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2")
reranker = Reranker(RERANK_MODEL) if RERANK_ENABLED else None

langfuse_client = Langfuse(
    public_key=os.environ.get("LANGFUSE_PUBLIC_KEY"),
    secret_key=os.environ.get("LANGFUSE_SECRET_KEY"),
    host=os.environ.get("LANGFUSE_HOST", "http://localhost:3000"),
)

SUPPORTED_EXTENSIONS = (".md", ".txt", ".pdf")


def list_knowledge_base_documents() -> list[str]:
    if not os.path.isdir(KNOWLEDGE_BASE_PATH):
        return []
    return sorted(
        f for f in os.listdir(KNOWLEDGE_BASE_PATH)
        if f.endswith(SUPPORTED_EXTENSIONS)
    )


def chunk_counts_per_source() -> dict[str, int] | None:
    """Jumlah chunk ter-index per nama file. None kalau OpenSearch tidak terjangkau."""
    try:
        response = httpx.post(
            f"{OPENSEARCH_BASE_URL}/teddy-docs/_search",
            json={"size": 0, "aggs": {"src": {"terms": {"field": "metadata.source.keyword", "size": 1000}}}},
            timeout=3,
        )
        response.raise_for_status()
        buckets = response.json()["aggregations"]["src"]["buckets"]
        return {b["key"]: b["doc_count"] for b in buckets}
    except (httpx.HTTPError, KeyError, ValueError):
        return None


def describe_knowledge_base_documents() -> dict:
    """Daftar dokumen untuk halaman Knowledge Base (Module 29): ukuran + jumlah chunk ter-index."""
    counts = chunk_counts_per_source()
    documents = []
    for name in list_knowledge_base_documents():
        size = os.path.getsize(os.path.join(KNOWLEDGE_BASE_PATH, name))
        documents.append({
            "name": name,
            "ext": name.rsplit(".", 1)[-1].lower(),
            "size_kb": round(size / 1024, 1),
            "chunks": None if counts is None else counts.get(name, 0),
        })
    return {
        "documents": documents,
        "index_online": counts is not None,
        "total_chunks": sum(counts.values()) if counts else 0,
    }


def wants_json(request: Request) -> bool:
    return "application/json" in request.headers.get("accept", "")


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatStreamRequest(BaseModel):
    messages: list[ChatMessage]
    use_rag: bool = True
    search_method: Literal["vector", "bm25", "hybrid"] = "hybrid"
    use_reranking: bool = True


class ChatRequest(BaseModel):
    message: str
    history: list[ChatMessage] = []


class ChatResponse(BaseModel):
    reply: str
    # "rag" | "sql" | "mixed" | "none", atau "cache" kalau jawaban diambil dari Redis (Module 28)
    tool_used: str = "none"
    # Module 29: nama file dokumen yang benar-benar dibaca agent (hanya tool yang diizinkan)
    sources: list[str] = []
    # Module 29: True kalau RBAC menolak setidaknya satu percobaan tool (Module 27)
    blocked: bool = False
    # Module 29: untuk cache hit, tool asli yang dulu menghasilkan jawaban ini
    source_tool: str | None = None


def summarize_called_tools(called_tools: list[dict]) -> tuple[str, list[str], bool]:
    """Turunkan (tool_used, sources, blocked) dari called_tools agent untuk badge UI."""
    used = {entry["tool"] for entry in called_tools if entry["diizinkan"]}
    if "query_data_operasional" in used and "cari_dokumen_sop" in used:
        tool_used = "mixed"  # dua tool untuk satu jawaban = multi-hop (Module 25)
    elif "query_data_operasional" in used:
        tool_used = "sql"
    elif "cari_dokumen_sop" in used:
        tool_used = "rag"
    else:
        tool_used = "none"

    sources: list[str] = []
    for entry in called_tools:
        if entry["diizinkan"]:
            sources.extend(entry.get("sumber", []))
    blocked = any(not entry["diizinkan"] for entry in called_tools)
    return tool_used, list(dict.fromkeys(sources)), blocked


HISTORY_WINDOW = 10


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    if get_current_user(request):
        return RedirectResponse("/", status_code=303)
    return templates.TemplateResponse(request, "login.html", {"error": None})


@app.post("/login")
def login_submit(request: Request, username: str = Form(...), password: str = Form(...)):
    user = verify_user(username, password)
    if not user:
        return templates.TemplateResponse(
            request, "login.html", {"error": "Username atau password salah."}, status_code=401
        )
    request.session["user_id"] = user["user_id"]
    request.session["role"] = user["role"]
    request.session["nama"] = user["nama"]
    return RedirectResponse("/", status_code=303)


@app.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)


@app.post("/chat", response_model=ChatResponse)
def chat(http_request: Request, request: ChatRequest) -> ChatResponse:
    # Module 27: role & user_id HANYA dari sesi login, tidak pernah dari body request.
    user = get_current_user(http_request)
    if not user:
        raise HTTPException(status_code=401, detail="Belum login")
    check_rate_limit(http_request, bucket="chat")

    # Module 28: cache-aside. Key memuat role (dari sesi) supaya jawaban tidak bocor antar role.
    # Percakapan multi-turn tidak di-cache: jawabannya bergantung pada riwayat, bukan cuma pesan ini.
    cacheable = not request.history
    if cacheable:
        cached = get_cached_answer(request.message, user["role"], "hybrid", True)
        if cached is not None:
            try:
                # Module 29: cache menyimpan JSON (reply + tool + sumber), bukan cuma teks
                payload = json.loads(cached)
            except ValueError:
                payload = {"reply": cached}  # entri lama (teks polos) dari Module 28
            # Cache hit tetap dicatat audit: pertanyaannya tetap terjadi (keputusan sadar)
            log_audit(
                user_id=user["user_id"],
                role=user["role"],
                pertanyaan=request.message,
                tool_dipanggil="cache",
                akses_diizinkan=True,
            )
            return ChatResponse(
                reply=payload.get("reply", ""),
                tool_used="cache",
                sources=payload.get("sources", []),
                blocked=payload.get("blocked", False),
                source_tool=payload.get("tool_used"),
            )

    trace = langfuse_client.trace(
        name="chat_agent",
        input={"message": request.message},
        user_id=user["user_id"],
        metadata={"role": user["role"]},
    )

    agent = build_agent(
        ollama_client=ollama_client,
        vector_store=vector_store,
        ollama_base_url=OLLAMA_BASE_URL,
        reranker=reranker,
        trace=trace,
        model_name=os.environ.get("OLLAMA_MODEL", "llama3.2:3b"),
    )

    history_messages = [{"role": m.role, "content": m.content} for m in request.history]
    recent_history = (history_messages + [{"role": "user", "content": request.message}])[-HISTORY_WINDOW:]

    initial_state = {
        "messages": [
            {"role": "system", "content": TEDDY_SYSTEM_PROMPT_AGENT},
            *recent_history,
        ],
        "role": user["role"],  # dari sesi, bukan body
        "called_tools": [],
    }
    final_state = agent.invoke(initial_state)
    reply = final_state["messages"][-1]["content"]

    trace.update(output={"reply": reply, "message_count": len(final_state["messages"])})
    langfuse_client.flush()

    # Audit dicatat SETELAH reply didapat; log_audit() menelan error DB-nya sendiri,
    # jadi kegagalan audit tidak menggagalkan jawaban ke user.
    called_tools = final_state.get("called_tools", [])
    if called_tools:
        for entry in called_tools:
            log_audit(
                user_id=user["user_id"],
                role=user["role"],
                pertanyaan=request.message,
                tool_dipanggil=entry["tool"],
                akses_diizinkan=entry["diizinkan"],
            )
    else:
        log_audit(
            user_id=user["user_id"],
            role=user["role"],
            pertanyaan=request.message,
            tool_dipanggil=None,
            akses_diizinkan=True,
        )

    tool_used, sources, blocked = summarize_called_tools(called_tools)

    if cacheable:
        set_cached_answer(
            request.message,
            user["role"],
            "hybrid",
            True,
            json.dumps({"reply": reply, "tool_used": tool_used, "sources": sources, "blocked": blocked}),
        )
    return ChatResponse(reply=reply, tool_used=tool_used, sources=sources, blocked=blocked)


def traced_chat_stream(trace, ollama_messages: list[dict]):
    generation = trace.generation(
        name="llm_generate_stream",
        model=os.environ.get("OLLAMA_MODEL", "llama3.2:3b"),
        model_parameters=ollama_client.options,
        input=ollama_messages,
    )
    accumulated = ""
    try:
        for token in ollama_client.chat_stream(ollama_messages):
            accumulated += token
            yield token
    finally:
        generation.end(output=accumulated)
        trace.update(output={"reply": accumulated})
        langfuse_client.flush()


@app.post("/chat/stream")
def chat_stream(http_request: Request, request: ChatStreamRequest) -> StreamingResponse:
    user = get_current_user(http_request)
    if not user:
        raise HTTPException(status_code=401, detail="Belum login")
    check_rate_limit(http_request, bucket="chat")

    if not request.messages or request.messages[-1].role != "user":
        raise HTTPException(
            status_code=400,
            detail="messages harus non-kosong dan elemen terakhir harus role 'user'",
        )

    recent = request.messages[-HISTORY_WINDOW:]
    last_user_message = recent[-1].content

    trace = langfuse_client.trace(
        name="chat_stream",
        input={"message": last_user_message},
        user_id=user["user_id"],
        metadata={
            "role": user["role"],
            "use_rag": request.use_rag,
            "search_method": request.search_method,
            "use_reranking": request.use_reranking,
            "rerank_model": RERANK_MODEL if reranker is not None else None,
        },
    )

    retrieval_status = "off"
    if request.use_rag:
        retrieval_span = trace.span(
            name="retrieval",
            input={"query": last_user_message, "method": request.search_method},
        )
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
            retrieval_span.end(
                output={
                    "candidate_count": len(candidates),
                    "candidate_ids": [c["_id"] for c in candidates],
                }
            )

            if do_rerank:
                rerank_span = trace.span(name="rerank", input={"candidate_count": len(candidates)})
                results = reranker.rerank(last_user_message, candidates, top_k=3)
                rerank_span.end(
                    output={
                        "top_chunks": [r["text"][:100] for r in results],
                        "top_ids": [r["_id"] for r in results],
                        "rerank_scores": [round(r["rerank_score"], 3) for r in results],
                    }
                )
            else:
                results = candidates
            retrieval_status = "ok" if results else "empty"
        except httpx.HTTPError as exc:
            results = []
            retrieval_status = "error"
            retrieval_span.end(level="ERROR", status_message=f"retrieval_failed: {exc}")
            # Trace v2 tidak punya field level dan output-nya nanti ditimpa reply di
            # traced_chat_stream(); tag inilah yang membuat trace gagal bisa difilter di UI.
            trace.update(output={"error": f"retrieval_failed: {exc}"}, tags=["retrieval_error"])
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

    # Module 29: nama file sumber dikirim lewat header, karena retrieval selesai SEBELUM
    # token pertama; body tetap teks polos (tidak perlu protokol pembingkai di stream).
    sources = list(dict.fromkeys(r.get("metadata", {}).get("source", "(tanpa nama)") for r in results))
    return StreamingResponse(
        traced_chat_stream(trace, ollama_messages),
        media_type="text/plain",
        headers={
            "X-Sources": quote(json.dumps(sources)),
            "X-Retrieval": retrieval_status,
            "Cache-Control": "no-store",
        },
    )


@app.get("/", response_class=HTMLResponse)
def chat_page(request: Request):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)
    return templates.TemplateResponse(request, "chat.html", {"user": user})


@app.get("/upload", response_class=HTMLResponse)
def upload_page(request: Request):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)
    return templates.TemplateResponse(
        request,
        "upload.html",
        {"message": None, "user": user, **describe_knowledge_base_documents()},
    )


@app.get("/upload/documents")
def upload_documents_json(request: Request):
    if not get_current_user(request):
        return JSONResponse({"detail": "Belum login"}, status_code=401)
    return describe_knowledge_base_documents()


@app.get("/upload/status/{job_id}")
def upload_status(request: Request, job_id: str):
    """Status job ingest (Module 28) untuk progres di halaman Knowledge Base."""
    if not get_current_user(request):
        return JSONResponse({"detail": "Belum login"}, status_code=401)
    try:
        job = Job.fetch(job_id, connection=redis_conn)
    except NoSuchJobError:
        return JSONResponse({"status": "unknown"}, status_code=404)
    except RedisError:
        return JSONResponse({"status": "unavailable"}, status_code=503)

    status = job.get_status(refresh=True)
    body = {"status": getattr(status, "value", str(status))}
    if body["status"] == "finished":
        result = job.return_value() or {}
        body["chunks"] = result.get("chunks")
    elif body["status"] == "failed":
        lines = (job.exc_info or "").strip().splitlines()
        body["error"] = lines[-1] if lines else "Job gagal"
    return body


@app.post("/upload", response_class=HTMLResponse)
def upload_document(request: Request, file: UploadFile = File(...)):
    user = get_current_user(request)
    if not user:
        if wants_json(request):
            return JSONResponse({"detail": "Belum login"}, status_code=401)
        return RedirectResponse("/login", status_code=303)
    check_rate_limit(request, bucket="upload", max_requests=5)
    # basename(): cegah nama file berisi path (mis. "../../x") keluar dari folder knowledge base
    filename = os.path.basename(file.filename or "")
    if not filename.endswith(SUPPORTED_EXTENSIONS):
        message = f"Format '{filename}' tidak didukung. Gunakan salah satu: .md, .txt, .pdf"
        if wants_json(request):
            return JSONResponse({"detail": message}, status_code=400)
        return templates.TemplateResponse(
            request,
            "upload.html",
            {"message": message, "user": user, **describe_knowledge_base_documents()},
            status_code=400,
        )

    os.makedirs(KNOWLEDGE_BASE_PATH, exist_ok=True)
    dest_path = os.path.join(KNOWLEDGE_BASE_PATH, filename)
    with open(dest_path, "wb") as f:
        f.write(file.file.read())

    # Module 28: embedding dipindah ke service worker; /upload langsung membalas.
    # Konsekuensinya jumlah chunk belum diketahui saat membalas (lihat log worker).
    job_id = None
    try:
        job = ingest_queue.enqueue("app.jobs.ingest_document_job", dest_path)
        job_id = job.id
        message = (
            f"Dokumen '{filename}' berhasil diunggah dan sedang diproses di background "
            f"(job {job.id}). Chunk-nya bisa dicari begitu proses selesai."
        )
    except RedisError:
        message = (
            f"Dokumen '{filename}' berhasil disimpan, tapi antrian proses (Redis) tidak terjangkau — "
            "jalankan DAG Airflow ingest_documents untuk meng-index-nya."
        )
    if wants_json(request):
        # Dipakai upload drag-and-drop (Module 29) untuk memantau progres job
        return JSONResponse({"message": message, "job_id": job_id, "filename": filename})
    return templates.TemplateResponse(
        request,
        "upload.html",
        {"message": message, "user": user, **describe_knowledge_base_documents()},
    )


def fetch_pengajuan_kredit() -> list[dict]:
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT nasabah_id, nama_nasabah, jumlah_pengajuan, status, tanggal_pengajuan, alasan_penolakan "
                "FROM pengajuan_kredit ORDER BY id DESC"
            )
            return cur.fetchall()


def fetch_klaim_asuransi() -> list[dict]:
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT nasabah_id, nama_nasabah, jenis_klaim, jumlah_klaim, status, tanggal_klaim "
                "FROM klaim_asuransi ORDER BY id DESC"
            )
            return cur.fetchall()


def render_data_operasional(
    request: Request,
    message: str | None = None,
    error: str | None = None,
    status_code: int = 200,
    active_tab: str = "kredit",
) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "data_operasional.html",
        {
            "message": message,
            "error": error,
            "pengajuan_kredit": fetch_pengajuan_kredit(),
            "klaim_asuransi": fetch_klaim_asuransi(),
            "user": get_current_user(request),
            "active_tab": active_tab,
        },
        status_code=status_code,
    )


@app.get("/data-operasional", response_class=HTMLResponse)
def data_operasional_page(request: Request, tab: str = "kredit"):
    if not get_current_user(request):
        return RedirectResponse("/login", status_code=303)
    # Pesan sukses dari POST sebelumnya (Post/Redirect/Get: refresh tidak mengirim ulang form)
    message = request.session.pop("flash", None)
    return render_data_operasional(
        request, message=message, active_tab="klaim" if tab == "klaim" else "kredit"
    )


@app.post("/data-operasional/pengajuan-kredit", response_class=HTMLResponse)
def add_pengajuan_kredit(
    request: Request,
    nasabah_id: str = Form(...),
    nama_nasabah: str = Form(...),
    jumlah_pengajuan: float = Form(...),
    status: str = Form(...),
    tanggal_pengajuan: str = Form(...),
    alasan_penolakan: str = Form(""),
):
    if not get_current_user(request):
        return RedirectResponse("/login", status_code=303)
    check_rate_limit(request, bucket="data-operasional", max_requests=10)
    try:
        with get_write_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO pengajuan_kredit "
                    "(nasabah_id, nama_nasabah, jumlah_pengajuan, status, tanggal_pengajuan, alasan_penolakan) "
                    "VALUES (%s, %s, %s, %s, %s, %s)",
                    (nasabah_id, nama_nasabah, jumlah_pengajuan, status, tanggal_pengajuan, alasan_penolakan or None),
                )
            conn.commit()
        invalidate_answer_cache()  # jawaban data operasional di cache jadi basi
    except psycopg.Error as exc:
        # Mis. status di luar CHECK atau ID lebih dari 10 karakter: tampilkan, jangan 500
        return render_data_operasional(
            request,
            error=f"Gagal menyimpan pengajuan kredit: {exc.diag.message_primary or exc}",
            status_code=400,
            active_tab="kredit",
        )

    request.session["flash"] = f"Pengajuan kredit untuk nasabah '{nasabah_id}' berhasil ditambahkan."
    return RedirectResponse("/data-operasional?tab=kredit", status_code=303)


@app.post("/data-operasional/klaim-asuransi", response_class=HTMLResponse)
def add_klaim_asuransi(
    request: Request,
    nasabah_id: str = Form(...),
    nama_nasabah: str = Form(...),
    jenis_klaim: str = Form(...),
    jumlah_klaim: float = Form(...),
    status: str = Form(...),
    tanggal_klaim: str = Form(...),
):
    if not get_current_user(request):
        return RedirectResponse("/login", status_code=303)
    check_rate_limit(request, bucket="data-operasional", max_requests=10)
    try:
        with get_write_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO klaim_asuransi "
                    "(nasabah_id, nama_nasabah, jenis_klaim, jumlah_klaim, status, tanggal_klaim) "
                    "VALUES (%s, %s, %s, %s, %s, %s)",
                    (nasabah_id, nama_nasabah, jenis_klaim, jumlah_klaim, status, tanggal_klaim),
                )
            conn.commit()
        invalidate_answer_cache()  # jawaban data operasional di cache jadi basi
    except psycopg.Error as exc:
        return render_data_operasional(
            request,
            error=f"Gagal menyimpan klaim asuransi: {exc.diag.message_primary or exc}",
            status_code=400,
            active_tab="klaim",
        )

    request.session["flash"] = f"Klaim asuransi untuk nasabah '{nasabah_id}' berhasil ditambahkan."
    return RedirectResponse("/data-operasional?tab=klaim", status_code=303)
