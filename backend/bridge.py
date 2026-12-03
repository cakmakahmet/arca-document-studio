"""Eklenti köprüsü: Word eklentisi ve diğer yerel istemciler için kararlı API (v1).

Sözleşme: docs/ARCA_Word_Eklentisi_Tasarim.md §4. Bu modül yalnızca mevcut iç işlevleri
(kütüphane, indeks, özet, rapor) bu sözleşmenin biçimine çevirir; yeni bir arama ya da
metin üretme mantığı içermez.
"""
from __future__ import annotations

from difflib import SequenceMatcher
import re
import unicodedata
from threading import RLock
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import library

router = APIRouter(prefix="/api/v1")
_worksets: dict[str, str] = {}        # workset_id -> indeksleme iş kimliği
_searches: dict[str, list] = {}       # search_id -> sonuç listesi (prompt için)
_lock = RLock()


def _api():
    from . import api  # döngüsel içe aktarmayı önler
    return api


def _error(status, code, message):
    return HTTPException(status, {"error": {"code": code, "message": message}})


# ---------- metin yardımcıları ----------
def fold(text: str) -> str:
    text = text.replace("İ", "i").replace("I", "ı").lower()
    text = unicodedata.normalize("NFKD", text)
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).replace("ı", "i").split())


_MARKERS = re.compile(r"\[(?:Satır|Paragraf|Sayfa)[^\]]*\]\s*")
_STOP = {"icin", "olan", "olarak", "veya", "ile", "gibi", "daha", "kadar", "nedir", "nasil", "hangi", "neler", "the", "and", "for"}


def clean(text: str) -> str:
    return re.sub(r"^#{1,4}\s+", "", _MARKERS.sub("", text), flags=re.M).strip()


def _segments(text: str) -> list[str]:
    parts = []
    for line in clean(text).splitlines():
        parts += re.split(r"(?<=[.!?…])\s+(?=[A-ZÇĞİÖŞÜ0-9“\"(])", line)
    return [p.strip() for p in parts if p.strip()]


def focus(text: str, query: str) -> tuple[str, str]:
    """(bağlam, cümle): parçada sorguyla en çok örtüşen cümle ve hemen öncesindeki kısa başlık."""
    keys = [w[:5] for w in re.findall(r"\w{3,}", fold(query)) if w not in _STOP]
    segments = _segments(text)
    if not segments:
        return "", clean(text)
    def score(item):
        index, segment = item
        words = re.findall(r"\w+", fold(segment))
        return sum(any(w.startswith(k) for w in words) for k in keys) - (len(segment) < 25) * .5
    best = max(enumerate(segments), key=score)[0]
    before = segments[best - 1] if best and len(segments[best - 1]) <= 90 else ""
    return before, segments[best]


# ---------- istekler ----------
class WorksetRequest(BaseModel):
    document_ids: list[str] = Field(min_length=1, max_length=20)


class SearchRequest(BaseModel):
    workset_id: str = Field(min_length=1, max_length=80)
    query: str = Field(min_length=1, max_length=4000)
    top_k: int = Field(default=5, ge=1, le=20)


class Paragraph(BaseModel):
    index: int = Field(ge=0)
    text: str = Field(default="", max_length=20000)
    heading_level: int = Field(default=0, ge=0, le=9)
    table: list[list[str]] | None = None


class HighlightsRequest(BaseModel):
    title: str = Field(default="Belge", max_length=300)
    length: Literal["short", "medium", "detailed"] = "short"
    paragraphs: list[Paragraph] = Field(min_length=1, max_length=20000)


class Quote(BaseModel):
    id: str = Field(max_length=80)
    text: str = Field(min_length=1, max_length=4000)


class VerifyRequest(BaseModel):
    workset_id: str = Field(min_length=1, max_length=80)
    quotes: list[Quote] = Field(min_length=1, max_length=200)


class PromptRequest(BaseModel):
    workset_id: str = Field(min_length=1, max_length=80)
    request: str = Field(min_length=1, max_length=4000)
    search_id: str = Field(min_length=1, max_length=80)
    source_ns: list[int] = Field(min_length=1, max_length=20)


class ReportRequest(BaseModel):
    workset_id: str = Field(min_length=1, max_length=80)
    type: Literal["executive", "technical", "decision"] = "executive"
    topic: str = Field(default="", max_length=300)


# ---------- uç noktalar ----------
@router.get("/health")
def health():
    api = _api()
    stats = library.stats()
    return {"status": "ok", "version": api.app.version,
            "library": {"documents": stats["documents"], "searchable": stats["searchable"]}}


def _doc_v1(d):
    return {"id": d["id"], "name": d["name"], "folder_id": d["folder_id"], "type": d["type"],
            "size_bytes": d["size_bytes"], "pages": d["pages"], "state": d["state"], "warnings": d["warnings"]}


@router.get("/library/folders")
def folders():
    return {"folders": [{"id": f["id"] or "diger", "name": f["name"], "count": f["count"], "system": f["system"]}
                        for f in library.list_folders()]}


@router.get("/library/documents")
def documents(folder: str = "all", q: str = ""):
    folder_id = "*" if folder == "all" else None if folder in ("other", "diger") else folder
    return {"documents": [_doc_v1(d) for d in library.list_documents(folder_id, q[:200])]}


@router.post("/worksets")
def create_workset(request: WorksetRequest):
    try:
        docs = library.get_documents(request.document_ids)
    except library.LibraryError as exc:
        raise _error(422, "unknown_document", str(exc))
    job = _api()._start_library_index(request.document_ids)
    workset_id = "w-" + uuid4().hex[:10]
    with _lock:
        _worksets[workset_id] = job["id"]
    return {"workset_id": workset_id, "ready": False, "job_id": job["id"],
            "to_index": [d["id"] for d in docs if d["state"] != "searchable"]}


@router.get("/jobs/{job_id}")
def job(job_id: str):
    status = _api().job_status(job_id)
    stage = status.get("stage")
    state = {"completed": "done", "failed": "failed", "cancelled": "cancelled"}.get(stage, "running")
    page, pages = status.get("page"), status.get("pages")
    return {"status": state, "stage": stage, "document": status.get("document") or "", "page": page, "total": pages,
            "percent": round(100 * page / pages) if page and pages else None,
            **({"error": status.get("error")} if state == "failed" else {})}


@router.delete("/jobs/{job_id}")
def cancel(job_id: str):
    return _api().cancel_job(job_id)


def _session(workset_id):
    api = _api()
    with _lock:
        job_id = _worksets.get(workset_id)
    if job_id is None:
        raise _error(404, "unknown_workset", "Çalışma seti bulunamadı; belgeleri yeniden seçin.")
    status = api.job_status(job_id)
    if status.get("stage") != "completed":
        raise _error(409, "workset_not_ready", "Çalışma seti henüz hazır değil; işin tamamlanmasını bekleyin.")
    session_id = status["result"]["session_id"]
    with api._sessions_lock:
        session = api._sessions.get(session_id)
    if session is None:
        raise _error(404, "workset_expired", "Çalışma setinin süresi doldu; belgeleri yeniden seçin.")
    return session_id, session


def _ids_by_name():
    return {d["name"]: d["id"] for d in library.list_documents()}


@router.post("/search")
def search(request: SearchRequest):
    api = _api()
    _, session = _session(request.workset_id)
    found = session.index.search(request.query.strip(), limit=request.top_k)
    sections = api._section_titles(session)
    ids = _ids_by_name()
    results = []
    for n, item in enumerate(found, start=1):
        chunk = item.chunk
        context, quote = focus(chunk.text, request.query)
        section = sections.get((chunk.source, chunk.ordinal))
        page = re.match(r"Sayfa (\d+)$", chunk.location)
        results.append({"n": n, "document_id": ids.get(chunk.source), "document_name": chunk.source,
                        "location": {"label": f"{chunk.location} · {section}" if section else chunk.location,
                                     "page": int(page.group(1)) if page else None, "path": [section] if section else []},
                        "quote": quote, "context_before": context, "verified": quote in clean(chunk.text),
                        "_chunk": (chunk.source, chunk.ordinal)})
    search_id = "s-" + uuid4().hex[:10]
    with _lock:
        _searches[search_id] = results
        for old in list(_searches)[:-50]:
            _searches.pop(old, None)
    return {"search_id": search_id, "weak_match": bool(found and found[0].score < 0.05),
            "results": [{k: v for k, v in r.items() if not k.startswith("_")} for r in results]}


@router.post("/highlights")
def highlights(request: HighlightsRequest):
    """Açık Word belgesinin öne çıkanları. Belge geçici olarak işlenir, kütüphaneye eklenmez."""
    from .rag_core import RetrievalIndex, extract_chunks
    from .summarizer import summarize
    from . import coverage
    lines, origin = [], []
    for p in request.paragraphs:
        text = " | ".join(" | ".join(row) for row in p.table) if p.table else p.text
        text = text.replace("\n", " ").strip()
        if not text:
            continue
        lines.append(("#" * min(p.heading_level, 3) + " " + text) if p.heading_level else text)
        origin.append(p.index)
    if not lines:
        raise _error(422, "empty_document", "Belgede okunabilir metin yok.")
    name = "Açık belge.txt"
    chunks, _ = extract_chunks(name, "\n".join(lines).encode("utf-8"))
    if not chunks:
        raise _error(422, "empty_document", "Belgede okunabilir metin yok.")
    index = RetrievalIndex(chunks)
    # Özet sonucu içerik özetiyle önbelleğe yazılır; aynı belge tekrar istendiğinde yeniden hesaplanmaz.
    result = summarize(index, [name], request.length, structure=coverage.analyse(index, [name]))
    folded = [fold(clean(line)) for line in lines]

    def paragraph_of(text):
        key = fold(text)[:60]
        return next((origin[i] for i, line in enumerate(folded) if key and key in line), None)

    sections = []
    for chapter in result.get("chapters", []):
        items = [{"text": f["text"], "paragraph_index": paragraph_of(f["text"])}
                 for sub in chapter["subsections"] for f in sub["findings"]]
        if items:
            sections.append({"title": clean(chapter["title"]) if chapter["title"] != name else request.title, "items": items})
    from .reports import AMOUNT
    figures = [{"value": m.group(0), "paragraph_index": paragraph_of(f["text"])}
               for f in result["findings"] for m in [AMOUNT.search(f["text"])] if m][:8]
    return {"sections": sections, "figures": figures}


@router.post("/verify")
def verify(request: VerifyRequest):
    """Her alıntı için: kaynakta birebir var mı, benzeri mi var, hiç yok mu."""
    _, session = _session(request.workset_id)
    results = []
    for quote in request.quotes:
        needle = fold(quote.text.strip("“”\"'«» "))
        best, best_ratio, exact = None, 0.0, False
        for item in session.index.search(quote.text, limit=5):
            for segment in _segments(item.chunk.text):
                folded = fold(segment)
                if needle and needle in folded:
                    best, best_ratio, exact = (item.chunk, segment), 1.0, True
                    break
                ratio = SequenceMatcher(None, needle, folded).ratio()
                if ratio > best_ratio:
                    best, best_ratio = (item.chunk, segment), ratio
            if exact:
                break
        status = "exact" if exact else "similar" if best_ratio >= .8 else "not_found"
        match = None
        if best and status != "not_found":
            match = {"document_name": best[0].source, "location": {"label": best[0].location}, "quote": best[1]}
        results.append({"id": quote.id, "status": status, "similarity": round(best_ratio, 3), "match": match})
    return {"results": results}


@router.post("/prompt")
def prompt(request: PromptRequest):
    from .rag_core import SearchResult, make_prompt, detect_intent, TEMPLATES
    _, session = _session(request.workset_id)
    with _lock:
        results = _searches.get(request.search_id)
    if results is None:
        raise _error(404, "unknown_search", "Arama sonucu bulunamadı; yeniden arayın.")
    wanted = {r["_chunk"] for r in results if r["n"] in set(request.source_ns)}
    chunks = [c for c in session.index.chunks if (c.source, c.ordinal) in wanted]
    text, included = make_prompt(request.request, [SearchResult(c, 1.0) for c in chunks])
    labels = {"compare": "Karşılaştırma", "checklist": "Kontrol listesi", "overview": "Genel bakış", "legal": "Hüküm ve yükümlülük incelemesi",
              "report": "Yapılandırılmış inceleme", "research": "Teknik/akademik inceleme", "default": "Genel istek"}
    return {"prompt": text, "task_label": labels.get(detect_intent(request.request), "Genel istek"), "characters": len(text),
            "omitted": len(chunks) - len(included)}


@router.post("/reports")
def report(request: ReportRequest):
    api = _api()
    session_id, session = _session(request.workset_id)
    names = [d["name"] for d in session.documents]
    summary_request = api.SummaryRequest(session_id=session_id, documents=names, length="detailed")
    if not api.HEAVY.acquire(blocking=False):
        raise _error(429, "busy", "Başka bir ağır işlem sürüyor; tamamlanmasını bekleyin.")
    try:
        summary = api._summary(summary_request)
        built = api.create_report(request.type, summary, names, summary["warnings"], request.topic)
    finally:
        api.HEAVY.release()
    kinds = {"summary": "summary", "figures": "figures", "timeline": "timeline", "actions": "action_table",
             "user": "user_section", "decision": "user_section", "duties": "section", "risks": "section",
             "section": "section", "system": "section"}
    refs, blocks = [], []
    for section in built.sections:
        items = []
        for item in section.items:
            ref = None
            if item.source:
                key = (item.source, item.location)
                if key not in refs:
                    refs.append(key)
                ref = refs.index(key) + 1
            items.append({k: v for k, v in {"text": item.text, "ref": ref, "value": item.value or None,
                                            "when": item.when or None, "snippet": item.text if item.value else None}.items() if v is not None})
        block = {"kind": kinds[section.kind], "title": section.title}
        block["rows" if section.kind == "actions" else "items"] = items
        blocks.append(block)
    return {"title": built.title, "type": built.template, "date": built.date, "documents": built.documents,
            "blocks": blocks, "references": [{"n": i + 1, "document_name": s, "location": {"label": l}} for i, (s, l) in enumerate(refs)],
            "report": built.model_dump()}
