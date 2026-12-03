"""Local ARCA Document Studio API. Local disk persistence and bounded background processing."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import logging
import hashlib
import os
import sys
from threading import RLock, Event
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
import asyncio
import time
from uuid import uuid4, UUID

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import Literal
from .summarizer import summarize
from .reports import Report, create_report, render_docx, render_html, render_pdf

from .rag_core import RetrievalIndex, extract_chunks, make_prompt, detect_intent, PROMPT_RULES, ProcessingCancelled, MAX_EXTRACTED_CHARS, MAX_CHUNKS
from . import coverage
from .jobs import FILE_LIMIT, TOTAL_LIMIT, HEAVY, UploadGuard
from . import storage
from . import library

MAX_FILE_BYTES = FILE_LIMIT
MAX_TOTAL_BYTES = TOTAL_LIMIT
MAX_FILES = 20
MAX_ACTIVE_SESSIONS = 2
ALLOWED_EXTENSIONS = {"pdf", "docx", "txt", "md"}

app = FastAPI(title="ARCA Document Studio", version="3.0.0", docs_url=None, redoc_url=None)
# Geliştirme arayüzü ve eklenti kökenleri. Eklentinin kökeni ARCA_ADDIN_ORIGINS ile verilir (virgülle).
_ORIGINS = ["http://localhost:4200", "http://127.0.0.1:4200"] + [
    o.strip() for o in os.environ.get("ARCA_ADDIN_ORIGINS", "https://localhost:3000").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_ORIGINS,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "Authorization"],
)


@dataclass
class IndexedSession:
    index: RetrievalIndex
    documents: list[dict]
    warnings: list[str]
    failed: list[str]
    structures: dict = field(default_factory=dict)  # Section structure per document selection.


_sessions: dict[str, IndexedSession] = {}
_sessions_lock = RLock()


class SearchRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=80)
    question: str = Field(min_length=1, max_length=4000)
    top_k: int = Field(default=8, ge=3, le=20)
    context_limit: int = Field(default=26000, ge=8000, le=60000)
    prepare_prompt: bool = True  # Compatibility for existing API consumers.
    documents: list[str] | None = Field(default=None, max_length=20)
    # auto: a request for a general summary of the whole document uses section coverage.
    mode: Literal["auto", "search", "overview"] = "auto"


@app.get("/api/health")
def health():
    return {"status": "ok", "version": app.version, "engine": "Yerel kaynak araması", "mode": "Yapay zekâlı"}



_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="arca-index")
_jobs: dict[str, dict] = {}
_jobs_lock = RLock()
_analysis_pending: set[str] = set()
_index_pending: set[str] = set()
app.add_middleware(UploadGuard)


def _snapshot(job):
    with _jobs_lock:
        return {key: value for key, value in job.items() if key not in ("cancel", "future", "temp")}


def _check_cancel(job):
    if job["cancel"].is_set():
        raise ProcessingCancelled()


def _work_index(job, saved, failed):
    keys, documents, warnings = [], [], []
    characters = 0
    def progress(stage, name, page, total):
        _check_cancel(job)
        with _jobs_lock:
            job.update(stage=stage, document=name, page=page, pages=total)
    try:
        HEAVY.acquire()
        _check_cancel(job)
        for name, path, size, content_hash in saved:
            _check_cancel(job)
            key = storage.document_key(name, content_hash)
            if name.lower().endswith(".pdf") and not storage.has_outline(key):
                storage.save_outline(key, coverage.pdf_outline(path))
            cached = storage.cached_document(key)
            if cached:
                document, notes = cached
                keys.append(key)
                documents.append(document)
                warnings.extend(notes)
                continue
            try:
                found, notes = extract_chunks(name, path, progress, job["cancel"].is_set)
            except ProcessingCancelled:
                raise
            except Exception as exc:
                logging.getLogger(__name__).exception("Document extraction failed: %s", name)
                failed.append(f"{name}: {str(exc) if isinstance(exc, ValueError) else 'Dosya okunamadı veya geçersiz içerik.'}")
                continue
            warnings.extend(notes)
            if not found:
                failed.append(f"{name}: Aranabilir metin bulunamadı.")
                continue
            characters += sum(len(chunk.text) for chunk in found)
            if characters > MAX_EXTRACTED_CHARS or sum(d["chunks"] for d in documents) + len(found) > MAX_CHUNKS:
                raise ValueError("Toplam çıkarılan metin işleme sınırını aşıyor (24 milyon karakter / 24.000 parça). Daha az belge yükleyin.")
            storage.save_document(key, name, size, found, notes)
            keys.append(key)
            del found
            documents.append({"name": name, "size": size, "chunks": storage.cached_document(key)[0]["chunks"]})
        _check_cancel(job)
        if not keys:
            raise ValueError("Belgelerden aranabilir metin çıkarılamadı. OCR veya belge biçimi kontrol edilmeli.\n" + "\n".join(failed + warnings))
        with _jobs_lock:
            job.update(stage="indexing", document="", page=None, pages=None)
        chunks = storage.DiskChunks(keys)
        if len(chunks) > MAX_CHUNKS or sum(len(c.text) for c in chunks) > MAX_EXTRACTED_CHARS:
            raise ValueError("Seçili belgeler toplam metin işleme sınırını aşıyor; daha az belge seçin.")
        session_id = storage.index_key(keys)
        index = storage.load_index(session_id, keys)
        reused = index is not None
        if index is None:
            index = RetrievalIndex(chunks, job['cancel'].is_set)
        elif getattr(index, 'semantic_matrix', None) is None:
            # Explicit indexing can add E5 to a legacy index without repeating OCR/BM25.
            from .embeddings import passages
            index.semantic_matrix, index.semantic_identity = passages(chunks, job['cancel'].is_set)
            if index.semantic_matrix is not None:
                storage.save_index(session_id, keys, index, result=None)
        _check_cancel(job)
        result = {"session_id": session_id, "documents": documents, "chunk_count": len(chunks), "warnings": warnings, "failed": failed}
        result["cached"] = reused
        if not reused:
            storage.save_index(session_id, keys, index, result)
            del index
            index = storage.load_index(session_id, keys)
        # Cancellation and publication share the same lock.
        with _jobs_lock:
            _check_cancel(job)
            with _sessions_lock:
                if len(_sessions) >= MAX_ACTIVE_SESSIONS:
                    _sessions.pop(next(iter(_sessions)))
                _sessions[session_id] = IndexedSession(index, documents, warnings, failed)
            storage.remember_session(session_id, keys, result)
            job.update(stage="completed", result=result)
    except ProcessingCancelled:
        with _jobs_lock:
            job.update(stage="cancelled")
    except Exception as exc:
        logging.getLogger(__name__).exception("Indexing failed")
        with _jobs_lock:
            job.update(stage="failed", error=str(exc) if isinstance(exc, ValueError) else "İşleme tamamlanamadı; dosya bozuk olabilir veya bellek/disk yetersiz.")
    finally:
        try:
            job["temp"].cleanup()
        except OSError:
            logging.getLogger(__name__).exception("Temporary upload cleanup failed")
        finally:
            HEAVY.release()
        with _jobs_lock:
            job["finished"] = time.time()
            _index_pending.discard(job['id'])
            storage.save_job_status(_snapshot(job))


async def _start_index(request):
    try:
        job_id = str(UUID(request.query_params.get("job_id", str(uuid4()))))
    except ValueError:
        raise HTTPException(422, "Geçersiz işlem kimliği.")
    temporary = None
    job = None
    submitted = False
    try:
        with _jobs_lock:
            if job_id in _jobs:
                raise HTTPException(409, "İşlem kimliği daha önce kullanıldı.")
            if len(_index_pending) >= 3:
                raise HTTPException(429, "Belge işleme sırası dolu; devam eden işlerden biri bitince yeniden deneyin.", headers={'Retry-After': '5'})
            _index_pending.add(job_id)
            # Retain only a bounded set of completed job statuses.
            completed = [key for key, value in _jobs.items() if "finished" in value]
            for key in completed[:-10]:
                _jobs.pop(key)
            job = {"id": job_id, "kind": "index", "stage": "uploading", "cancel": Event()}
            _jobs[job_id] = job
            storage.save_job_status(_snapshot(job))
        temporary = TemporaryDirectory(prefix="arca-upload-")
        job['temp'] = temporary
        async with request.form(max_files=MAX_FILES, max_fields=2) as form:
            files = form.getlist("files")
            if not 1 <= len(files) <= MAX_FILES:
                raise HTTPException(400, "Bir seferde 1–20 belge yükleyin.")
            saved, failed, seen = [], [], set()
            total = 0
            for number, file in enumerate(files):
                if not hasattr(file, "read"):
                    raise HTTPException(400, "Geçersiz dosya yüklemesi.")
                name = (file.filename or "").replace("\\", "/").split("/")[-1]
                ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
                size = file.size or 0
                if size > MAX_FILE_BYTES:
                    raise HTTPException(413, f"{name}: Tek dosya sınırı 500 MB.")
                total += size
                if total > MAX_TOTAL_BYTES:
                    raise HTTPException(413, "Toplam dosya sınırı 1 GB.")
                if ext not in ALLOWED_EXTENSIONS or name.casefold() in seen:
                    failed.append(f"{name}: Desteklenmeyen tür veya yinelenen dosya adı.")
                    continue
                seen.add(name.casefold())
                target = Path(temporary.name) / f"{number}.{ext}"
                received = 0
                digest = hashlib.sha256()
                with target.open("wb") as output:
                    while block := await file.read(1024 * 1024):
                        if job["cancel"].is_set() or await request.is_disconnected():
                            raise HTTPException(499, "Yükleme iptal edildi.")
                        received += len(block)
                        digest.update(block)
                        if received > MAX_FILE_BYTES:
                            raise HTTPException(413, f"{name}: Tek dosya sınırı 500 MB.")
                        await run_in_threadpool(output.write, block)
                saved.append((name, target, received, digest.hexdigest()))
            if sum(item[2] for item in saved) > MAX_TOTAL_BYTES:
                raise HTTPException(413, "Toplam dosya sınırı 1 GB.")
        if job["cancel"].is_set() or await request.is_disconnected():
            raise HTTPException(499, "Yükleme iptal edildi.")
        job["stage"] = "queued"
        storage.save_job_status(_snapshot(job))
        job["future"] = _executor.submit(_work_index, job, saved, failed)
        submitted = True
        return job
    finally:
        if not submitted:
            try:
                if temporary is not None:
                    temporary.cleanup()
            finally:
                if job is not None:
                    with _jobs_lock:
                        job.update(stage="cancelled" if job["cancel"].is_set() else "failed", finished=time.time())
                        storage.save_job_status(_snapshot(job))
                with _jobs_lock:
                    _index_pending.discard(job_id)


@app.post("/api/index")
async def index_documents(request: Request):
    job = await _start_index(request)
    await asyncio.wrap_future(job["future"])
    if job["stage"] != "completed":
        raise HTTPException(422, job.get("error", "İşlem iptal edildi."))
    return job["result"]


@app.post("/api/index/jobs", status_code=202)
async def start_index_job(request: Request):
    job = await _start_index(request)
    return {"job_id": job["id"]}


# ---------- Kütüphane ----------
class _NoTemp:
    """Kütüphane belgeleri kalıcıdır; indeksleme işi sonunda silinecek geçici klasör yok."""
    def cleanup(self):
        pass


def _library_error(exc):
    return HTTPException(422, str(exc))


def _start_library_index(document_ids):
    try:
        saved = library.index_inputs(document_ids)
    except library.LibraryError as exc:
        raise _library_error(exc)
    if not 1 <= len(saved) <= MAX_FILES:
        raise HTTPException(400, f"Bir seferde 1–{MAX_FILES} belge seçin.")
    if any(not path.is_file() for _, path, _, _ in saved):
        raise HTTPException(409, "Kütüphane dosyalarından biri diskte bulunamadı.")
    job_id = str(uuid4())
    with _jobs_lock:
        if len(_index_pending) >= 3:
            raise HTTPException(429, "Belge işleme sırası dolu; devam eden işlerden biri bitince yeniden deneyin.", headers={'Retry-After': '5'})
        _index_pending.add(job_id)
        completed = [key for key, value in _jobs.items() if "finished" in value]
        for key in completed[:-10]:
            _jobs.pop(key)
        job = {"id": job_id, "kind": "index", "stage": "queued", "cancel": Event(), "temp": _NoTemp(),
               "documents": [name for name, *_ in saved]}
        _jobs[job_id] = job
        storage.save_job_status(_snapshot(job))
        job["future"] = _executor.submit(_work_index, job, saved, [])
    return job


class FolderRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class MoveRequest(BaseModel):
    folder_id: str | None = Field(default=None, max_length=40)


class LibraryIndexRequest(BaseModel):
    document_ids: list[str] = Field(min_length=1, max_length=MAX_FILES)


@app.get("/api/library/folders")
def library_folders():
    return {"folders": library.list_folders()}


@app.post("/api/library/folders", status_code=201)
def library_create_folder(request: FolderRequest):
    try:
        return library.create_folder(request.name)
    except library.LibraryError as exc:
        raise _library_error(exc)


@app.patch("/api/library/folders/{folder_id}")
def library_rename_folder(folder_id: str, request: FolderRequest):
    try:
        return library.rename_folder(folder_id, request.name)
    except library.LibraryError as exc:
        raise _library_error(exc)


@app.delete("/api/library/folders/{folder_id}")
def library_delete_folder(folder_id: str):
    try:
        library.delete_folder(folder_id)
    except library.LibraryError as exc:
        raise _library_error(exc)
    return {"status": "ok"}


@app.get("/api/library/documents")
def library_documents(folder: str = "all", q: str = ""):
    folder_id = "*" if folder == "all" else None if folder == "other" else folder
    return {"documents": library.list_documents(folder_id, q[:200])}


@app.post("/api/library/documents")
async def library_upload(request: Request, index: bool = False):
    """Belgeleri kütüphaneye ekler; index=true ise eklenenler hemen indekslenir."""
    added, existing, failed = [], [], []
    with TemporaryDirectory(prefix="arca-library-") as temporary:
        async with request.form(max_files=MAX_FILES, max_fields=4) as form:
            folder_id = form.get("folder_id") or None
            files = form.getlist("files")
            if not 1 <= len(files) <= MAX_FILES:
                raise HTTPException(400, f"Bir seferde 1–{MAX_FILES} belge yükleyin.")
            total = 0
            for number, file in enumerate(files):
                if not hasattr(file, "read"):
                    raise HTTPException(400, "Geçersiz dosya yüklemesi.")
                name = (file.filename or "").replace("\\", "/").split("/")[-1]
                total += file.size or 0
                if (file.size or 0) > MAX_FILE_BYTES:
                    failed.append(f"{name}: Tek dosya sınırı 500 MB.")
                    continue
                if total > MAX_TOTAL_BYTES:
                    raise HTTPException(413, "Toplam dosya sınırı 1 GB.")
                target = Path(temporary) / f"{number}.upload"
                digest = hashlib.sha256()
                with target.open("wb") as output:
                    while block := await file.read(1024 * 1024):
                        if await request.is_disconnected():
                            raise HTTPException(499, "Yükleme iptal edildi.")
                        digest.update(block)
                        await run_in_threadpool(output.write, block)
                try:
                    document, new = await run_in_threadpool(library.add_document, target, name, folder_id, digest.hexdigest())
                except library.LibraryError as exc:
                    failed.append(str(exc))
                    continue
                (added if new else existing).append(document)
    result = {"added": added, "existing": existing, "failed": failed}
    if index and (added or existing):
        result["job_id"] = _start_library_index([d["id"] for d in added + existing])["id"]
    return result


@app.patch("/api/library/documents/{document_id}")
def library_move(document_id: str, request: MoveRequest):
    try:
        return library.move_document(document_id, request.folder_id)
    except library.LibraryError as exc:
        raise _library_error(exc)


@app.delete("/api/library/documents/{document_id}")
def library_delete(document_id: str):
    try:
        library.delete_document(document_id)
    except library.LibraryError as exc:
        raise _library_error(exc)
    return {"status": "ok"}


@app.get("/api/library/stats")
def library_stats():
    return library.stats()


@app.post("/api/library/index", status_code=202)
def library_index(request: LibraryIndexRequest):
    """Seçilen kütüphane belgelerinden çalışma seti oluşturur. Daha önce işlenenler yeniden işlenmez."""
    job = _start_library_index(request.document_ids)
    return {"job_id": job["id"], "documents": job["documents"]}


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str):
    with _jobs_lock:
        job = _jobs.get(job_id)
        if job is None:
            persisted = storage.load_job_status(job_id)
            if persisted is None:
                raise HTTPException(404, "İşlem bulunamadı.")
            return persisted
        return _snapshot(job)


@app.delete("/api/jobs/{job_id}")
def cancel_job(job_id: str):
    with _jobs_lock:
        job = _jobs.get(job_id)
        if job is None:
            raise HTTPException(404, "İşlem bulunamadı.")
        job["cancel"].set()
        future = job.get('future')
        if future is not None and future.cancel():
            if job.get('temp') is not None:
                job['temp'].cleanup()
            job.update(stage='cancelled', finished=time.time())
            _index_pending.discard(job_id)
            _analysis_pending.discard(job_id)
            storage.save_job_status(_snapshot(job))
        if job["stage"] == "completed" and job.get('kind', 'index') == 'index':
            with _sessions_lock:
                _sessions.pop(job["result"]["session_id"], None)
            storage.forget_session(job["result"]["session_id"])
            job.update(stage="cancelled")
            job.pop("result", None)
    return {"status": "cancelling"}


@app.post("/api/search")
def search(request: SearchRequest):
    with _sessions_lock:
        session = _sessions.get(request.session_id)
    if session is None:
        raise HTTPException(404, "Belge oturumu bulunamadı. Belgeleri yeniden indeksle.")
    if not request.question.strip():
        raise HTTPException(422, "Lütfen bir soru gir.")

    if request.documents is not None and not set(request.documents).issubset({d['name'] for d in session.documents}):
        raise HTTPException(422, 'Seçili belge oturumda bulunamadı.')
    if request.mode == "overview" or (request.mode == "auto" and detect_intent(request.question) == "overview"):
        return _overview_search(session, request)
    results = session.index.search(request.question.strip(), limit=request.top_k, sources=request.documents)
    if not results:
        return {"prompt": "", "sources": [], "matched_count": 0, "weak_match": False, "omitted_count": 0}
    prompt, included = (make_prompt(request.question, results, request.context_limit)
                        if request.prepare_prompt else ('', results))
    sections = _section_titles(session)
    sources = [
        {"source": item.chunk.source, "location": item.chunk.location,
         "text": item.chunk.text, "score": round(item.score, 4), "number": i, 'ordinal': item.chunk.ordinal,
         **({"section": sections[(item.chunk.source, item.chunk.ordinal)]} if (item.chunk.source, item.chunk.ordinal) in sections else {})}
        for i, item in enumerate(included, start=1)
    ]
    return {
        "prompt": prompt,
        "sources": sources,
        "matched_count": len(results),
        "weak_match": bool(included and included[0].score < 0.05),
        "omitted_count": len(results) - len(included),
    }



def _structure(session, names):
    """Section structure of the selected documents, computed once per session."""
    key = tuple(dict.fromkeys(names))
    structure = session.structures.get(key)
    if structure is None:
        keys = getattr(session.index.chunks, "keys", None)
        outlines = storage.load_outlines(keys) if keys else {}
        structure = session.structures[key] = coverage.analyse(session.index, key, outlines)
    return structure


def _section_titles(session):
    """(belge, parça sırası) → bölüm adı; arama sonuçlarında konumu anlaşılır kılar.

    Yalnızca gerçek başlıklardan (yer imi, içindekiler, başlık satırları) gelen bölümler
    kullanılır; eşit sayfa aralıkları ad taşımadığı için atlanır. Oturum başına bir kez hesaplanır."""
    cached = session.structures.get("_section_titles")
    if cached is not None:
        return cached
    titles = {}
    try:
        structure = _structure(session, [d["name"] for d in session.documents])
        owner = structure.section_of()
        for position, chunk in enumerate(session.index.chunks):
            section = owner.get(position)
            if section is not None and section.method != "window" and section.title != section.span:
                titles[(chunk.source, chunk.ordinal)] = section.title
    except Exception:
        logging.getLogger(__name__).warning("Bölüm adları hesaplanamadı", exc_info=True)
    session.structures["_section_titles"] = titles
    return titles


def _overview_search(session, request):
    names = request.documents if request.documents is not None else [d["name"] for d in session.documents]
    if not names:
        return {"prompt": "", "sources": [], "matched_count": 0, "weak_match": False, "omitted_count": 0, "mode": "overview"}
    structure = _structure(session, names)
    picks = coverage.select(session.index, structure, max(1, request.context_limit // coverage.EXCERPT_CHARS))
    prompt, included = (coverage.make_overview_prompt(request.question, structure, picks, request.context_limit, PROMPT_RULES)
                        if request.prepare_prompt else ("", picks))
    sources = [
        {"source": pick.chunk.source, "location": pick.chunk.location, "text": pick.chunk.text,
         "score": round(pick.score, 4), "number": i, "ordinal": pick.chunk.ordinal,
         "section": pick.section.title, "section_span": pick.section.span}
        for i, pick in enumerate(included, start=1)
    ]
    return {"prompt": prompt, "sources": sources, "matched_count": len(picks), "weak_match": False,
            "omitted_count": len(picks) - len(included), "mode": "overview",
            "coverage": coverage.coverage_report(structure, included)}


@app.get("/api/sessions/latest")
def restore_latest():
    try:
        latest = storage.last_session()
        if latest is None:
            return None
        key, keys, result = latest
        with _sessions_lock:
            if key not in _sessions:
                index = storage.load_index(key, keys)
                if index is None:
                    return None
                _sessions[key] = IndexedSession(index, result["documents"], result["warnings"], result["failed"])
        result["cached"] = True
        return result
    except Exception:
        logging.getLogger(__name__).exception("Stored index could not be opened")
        raise HTTPException(409, "Kaydedilmiş indeks açılamadı. Belgeleri yeniden yükleyin.")


def cancel_all_jobs():
    with _jobs_lock:
        for job in _jobs.values():
            job["cancel"].set()


@app.delete("/api/sessions/{session_id}")
def delete_session(session_id: str):
    with _sessions_lock:
        _sessions.pop(session_id, None)
    storage.forget_session(session_id)
    return {"status": "ok"}


class SummaryRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=80)
    documents: list[str] = Field(min_length=1, max_length=20)
    length: Literal["short", "medium", "detailed", "comprehensive"] = "medium"
    by_section: bool = False


class ReportRequest(SummaryRequest):
    template: Literal["executive", "technical", "decision"] = "executive"
    topic: str = Field(default='', max_length=300)


class SelectedSource(BaseModel):
    source: str = Field(max_length=512)
    ordinal: int = Field(ge=1)


def _summary(request, progress=lambda *a: None, cancelled=lambda: False):
    with _sessions_lock:
        session = _sessions.get(request.session_id)
    if session is None:
        raise HTTPException(404, "Belge oturumu bulunamadı.")
    names = list(dict.fromkeys(request.documents))
    if not set(names).issubset({d["name"] for d in session.documents}):
        raise HTTPException(422, "Seçili belge oturumda bulunamadı.")
    result = summarize(session.index, names, request.length, request.by_section, progress, cancelled,
                       structure=_structure(session, names))
    result["warnings"] = [note for note in session.warnings + session.failed if any(name in note for name in names)]
    return result


@app.post("/api/summary")
def summary_endpoint(request: SummaryRequest):
    if not HEAVY.acquire(blocking=False):
        raise HTTPException(429, "Başka bir ağır işlem sürüyor; tamamlanmasını bekleyin.")
    try:
        return _summary(request)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    finally:
        HEAVY.release()


class PackageRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=80)
    documents: list[str] = Field(min_length=1, max_length=20)
    size: Literal["compact", "standard", "large"] = "standard"
    mode: Literal["single", "sections"] = "single"


@app.post("/api/summary/package")
def summary_package(request: PackageRequest):
    """Prompts for an external AI from the comprehensive extractive summary; no model runs here."""
    from .hybrid import build_package
    from .summarizer import section_texts
    if not HEAVY.acquire(blocking=False):
        raise HTTPException(429, "Başka bir ağır işlem sürüyor; tamamlanmasını bekleyin.")
    try:
        names = list(dict.fromkeys(request.documents))
        summary = _summary(SummaryRequest(session_id=request.session_id, documents=names, length="comprehensive"))
        with _sessions_lock:
            session = _sessions.get(request.session_id)
        structure = _structure(session, names)
        texts = section_texts(session.index, structure, names)
        content = structure.content_sections()
        excluded = [f"{s.title} ({s.span})" for s in structure.sections if s not in content]
        return build_package(summary, texts, names, request.size, request.mode, excluded)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    finally:
        HEAVY.release()


@app.post("/api/reports")
def report_endpoint(request: ReportRequest):
    if not HEAVY.acquire(blocking=False):
        raise HTTPException(429, "Başka bir ağır işlem sürüyor; tamamlanmasını bekleyin.")
    try:
        summary = _summary(request)
        return create_report(request.template, summary, request.documents, summary["warnings"], request.topic)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    finally:
        HEAVY.release()


def _work_analysis(job, request):
    def progress(stage, done, total, partial_text=None):
        _check_cancel(job)
        with _jobs_lock:
            previous = job['stage']
            job.update(stage=stage, page=done, pages=total)
            if partial_text:
                job['partial_text'] = partial_text
        if previous != stage:
            logging.getLogger(__name__).info('Analysis job %s stage %s', job['id'], stage)
    try:
        HEAVY.acquire()
        _check_cancel(job)
        started = time.monotonic()
        queue_wait = round(time.time() - job['queued_at'], 3)
        logging.getLogger(__name__).info('Analysis job %s started after %.3f s queue wait',
                                         job['id'], queue_wait)
        summary = _summary(request, progress, job['cancel'].is_set)
        _check_cancel(job)
        result = summary
        if job['kind'] == 'report':
            progress('reporting', 0, 1)
            result = create_report(request.template, summary, request.documents, summary['warnings'], request.topic, job['cancel'].is_set).model_dump()
        with _jobs_lock:
            _check_cancel(job)
            job.pop('partial_text', None)
            job.update(stage='completed', result=result, performance={'queue_wait_seconds': queue_wait, 'elapsed_seconds': round(time.monotonic() - started, 3)})
    except ProcessingCancelled:
        with _jobs_lock:
            job.pop('partial_text', None)
            job.update(stage='cancelled')
    except Exception as exc:
        logging.getLogger(__name__).exception('Local analysis failed')
        with _jobs_lock:
            job.pop('partial_text', None)
            job.update(stage='failed', error=str(exc) if isinstance(exc, ValueError) else exc.detail if isinstance(exc, HTTPException) else 'Yerel belge analizi tamamlanamadı.')
    finally:
        HEAVY.release()
        with _jobs_lock:
            job['finished'] = time.time()
            _analysis_pending.discard(job['id'])
            storage.save_job_status(_snapshot(job))
        logging.getLogger(__name__).info('Analysis job %s ended %s', job['id'], job['stage'])


def _start_analysis(request, kind):
    job = {'id': str(uuid4()), 'kind': kind, 'stage': 'queued', 'cancel': Event(),
           'queued_at': time.time()}
    with _jobs_lock:
        if len(_analysis_pending) >= 3:
            raise HTTPException(429, 'Belge analizi işlem sırası dolu; tamamlanmasını bekleyin.', headers={'Retry-After': '5'})
        _analysis_pending.add(job['id'])
        try:
            completed = [key for key, value in _jobs.items() if 'finished' in value]
            for key in completed[:-10]:
                _jobs.pop(key)
            _jobs[job['id']] = job
            storage.save_job_status(_snapshot(job))
            job['future'] = _executor.submit(_work_analysis, job, request)
            return {'job_id': job['id']}
        except BaseException:
            _jobs.pop(job['id'], None)
            _analysis_pending.discard(job['id'])
            raise


@app.post('/api/summary/jobs', status_code=202)
def summary_job(request: SummaryRequest):
    return _start_analysis(request, 'summary')


@app.post('/api/reports/jobs', status_code=202)
def report_job(request: ReportRequest):
    return _start_analysis(request, 'report')


class PromptRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=80)
    question: str = Field(min_length=1, max_length=4000)
    sources: list[SelectedSource] = Field(min_length=1, max_length=60)
    context_limit: int = Field(default=26000, ge=8000, le=60000)
    mode: Literal["auto", "search", "overview"] = "auto"


@app.post('/api/prompts')
def prepare_prompt(request: PromptRequest):
    from .rag_core import SearchResult
    with _sessions_lock:
        session = _sessions.get(request.session_id)
    if not session:
        raise HTTPException(404, 'Belge oturumu bulunamadı.')
    selected = {(s.source, s.ordinal) for s in request.sources}
    chunks = { (c.source, c.ordinal): c for c in session.index.chunks if (c.source, c.ordinal) in selected }
    if len(chunks) != len(selected) or not request.question.strip():
        raise HTTPException(422, 'Seçili kaynak veya talimat geçersiz.')
    keys = list(dict.fromkeys((s.source, s.ordinal) for s in request.sources))
    if request.mode == 'overview' or (request.mode == 'auto' and detect_intent(request.question) == 'overview'):
        names = [d['name'] for d in session.documents if d['name'] in {source for source, _ in keys}]
        structure = _structure(session, names)
        prompt, included = coverage.make_overview_prompt(
            request.question, structure, coverage.picks_for(session.index, structure, keys), request.context_limit, PROMPT_RULES)
        return {'prompt': prompt, 'omitted_count': len(keys) - len(included), 'mode': 'overview',
                'coverage': coverage.coverage_report(structure, included)}
    results = [SearchResult(chunks[key], 1.0) for key in keys]
    prompt, included = make_prompt(request.question, results, request.context_limit)
    return {'prompt': prompt, 'omitted_count': len(results) - len(included)}


RELEVANCE_SHARE = 0.25


class AskRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=80)
    question: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=6, ge=3, le=12)
    documents: list[str] | None = Field(default=None, max_length=20)


@app.post("/api/ask")
def ask_model(request: AskRequest):
    """Belgede arar, bulunan alıntılarla bulut modeline sorar; cevabın her cümlesini alıntılarla doğrular.

    Model yoksa ya da hiçbir sağlayıcı cevap veremezse 200 döner: answer=None ve alıntılar (LLM'siz sonuç)."""
    from . import model_api
    with _sessions_lock:
        session = _sessions.get(request.session_id)
    if session is None:
        raise HTTPException(404, "Belge oturumu bulunamadı. Belgeleri yeniden seçin.")
    question = request.question.strip()
    if not question:
        raise HTTPException(422, "Lütfen bir soru yazın.")
    if request.documents is not None and not set(request.documents).issubset({d['name'] for d in session.documents}):
        raise HTTPException(422, 'Seçili belge oturumda bulunamadı.')
    results = session.index.search(question, limit=request.top_k, sources=request.documents)
    if results:  # en iyi eşleşmenin dörtte birinden zayıf parçalar modele gönderilmez
        results = [r for r in results if r.score >= results[0].score * RELEVANCE_SHARE]
    sections = _section_titles(session)
    found = [{"source": r.chunk.source, "location": r.chunk.location, "text": r.chunk.text, "ordinal": r.chunk.ordinal,
              "score": round(r.score, 4), **({"section": sections[(r.chunk.source, r.chunk.ordinal)]}
                                              if (r.chunk.source, r.chunk.ordinal) in sections else {})} for r in results]
    messages, used = model_api.build_messages(question, found)
    base = {"question": question, "sources": used or [{**s, "number": i} for i, s in enumerate(found, 1)],
            "weak_match": bool(results and results[0].score < 0.05)}
    if not used:
        return {**base, "answer": None, "reason": "Belgelerde bu soruyla ilgili bir yer bulunamadı.", "attempts": []}
    try:
        reply = model_api.ask(messages)
    except model_api.ModelUnavailable as exc:
        return {**base, "answer": None, "reason": str(exc), "attempts": exc.attempts}
    sentences = model_api.verify_answer(reply["text"], used)
    return {**base, "answer": reply["text"], "sentences": sentences, "provider": reply["provider"], "model": reply["model"],
            "seconds": reply["seconds"], "attempts": reply["attempts"],
            "unsupported": sum(s["status"] in ("kaynaksiz", "zayif") for s in sentences)}


class ModelProviderChange(BaseModel):
    key: str | None = Field(default=None, max_length=400)   # None: değiştirme, "": sil
    model: str | None = Field(default=None, max_length=120)
    base_url: str | None = Field(default=None, max_length=300)


class ModelSettingsRequest(BaseModel):
    enabled: bool | None = None
    order: list[str] | None = Field(default=None, max_length=10)
    providers: dict[str, ModelProviderChange] = Field(default_factory=dict)


@app.get("/api/model/settings")
def model_settings():
    from . import model_api
    return model_api.public_settings()


@app.put("/api/model/settings")
def update_model_settings(request: ModelSettingsRequest):
    from . import model_api
    for change in request.providers.values():
        if change.base_url and not change.base_url.startswith("https://"):
            raise HTTPException(422, "Sağlayıcı adresi https:// ile başlamalı.")
    model_api.save_settings(request.enabled, request.order,
                            {pid: change.model_dump() for pid, change in request.providers.items()})
    return model_api.public_settings()


@app.post("/api/model/test/{provider_id}")
def test_model_provider(provider_id: str):
    from . import model_api
    return model_api.test_provider(provider_id)


EXPORT_TYPES = {"html": "text/html; charset=utf-8", "pdf": "application/pdf",
                "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


@app.post("/api/reports/export/{format}")
def export_report(format: Literal["html", "pdf", "docx"], report: Report):
    if not HEAVY.acquire(blocking=False):
        raise HTTPException(429, "Başka bir ağır işlem sürüyor; tamamlanmasını bekleyin.")
    try:
        data = {"html": render_html, "pdf": render_pdf, "docx": render_docx}[format](report)
        return Response(data, media_type=EXPORT_TYPES[format],
                        headers={"Content-Disposition": f'attachment; filename="ARCA_Rapor.{format}"'})
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    finally:
        HEAVY.release()


# ---------- Eklenti köprüsü (v1) ----------
from . import bridge  # noqa: E402  (yukarıdaki iç işlevleri kullanır)
from fastapi.responses import JSONResponse  # noqa: E402

app.include_router(bridge.router)


@app.exception_handler(HTTPException)
async def _http_error(request: Request, exc: HTTPException):
    # v1 sözleşmesi: {"error": {"code", "message"}}; eski uç noktalar {"detail": ...} biçimini korur.
    if request.url.path.startswith("/api/v1"):
        if isinstance(exc.detail, dict) and "error" in exc.detail:
            body = exc.detail
        else:
            body = {"error": {"code": f"http_{exc.status_code}", "message": str(exc.detail)}}
        return JSONResponse(body, status_code=exc.status_code, headers=getattr(exc, "headers", None))
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=getattr(exc, "headers", None))


# Production: serve compiled Angular + PrimeNG files through the SAME FastAPI port.
# PyInstaller extracts --add-data files under sys._MEIPASS at runtime.
def frontend_directory() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / "web"
    return Path(__file__).resolve().parents[1] / "frontend" / "dist" / "arca-document-studio" / "browser"


_web_dir = frontend_directory()
if (_web_dir / "index.html").is_file():
    app.mount("/", StaticFiles(directory=str(_web_dir), html=True), name="web")
else:
    @app.get("/", response_class=HTMLResponse)
    def frontend_not_built():
        return HTMLResponse(
            "<html lang='tr'><meta charset='utf-8'><title>ARCA Document Studio</title>"
            "<body style='font:18px Segoe UI,sans-serif;padding:45px'>"
            "<h2>ARCA Document Studio</h2>Arayüz henüz derlenmedi. "
            "Windows EXE paketi oluşturulurken Angular üretim derlemesi eklenmelidir.</body></html>",
            status_code=503,
        )
