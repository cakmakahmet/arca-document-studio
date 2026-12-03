"""Kalıcı belge kütüphanesi: klasörler, belge kopyaları ve kütüphane istatistikleri.

Kütüphane, indeks önbelleğinden (storage.data_dir) ayrı bir klasörde tutulur. İndeks
klasörünün adı scikit-learn sürümüne bağlıdır; kütüphane onun içinde olsaydı bir
sürüm yükseltmesinde kullanıcının belgeleri kaybolurdu.

Bu modül arayüzden bağımsızdır: ileride sunucu sürümünde aynı işlemler başka bir
depolamaya (ör. paylaşımlı disk, nesne deposu) taşınabilir.
"""
from __future__ import annotations

from contextlib import closing
from pathlib import Path
import hashlib
import json
import os
import shutil
import sqlite3
import time
import uuid

from . import storage

ALLOWED_EXTENSIONS = {"pdf", "docx", "txt", "md"}
OTHER = "Diğer"  # Klasöre atanmamış belgelerin görünen adı.


class LibraryError(ValueError):
    """Kullanıcıya gösterilebilir kütüphane hatası."""


def root() -> Path:
    path = Path(os.environ.get("ARCA_LIBRARY_DIR") or (storage.data_dir().parent / "library"))
    (path / "files").mkdir(parents=True, exist_ok=True)
    return path


def connect():
    db = sqlite3.connect(root() / "library.sqlite", timeout=30)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS folders (
            id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE, created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS documents (
            id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE,
            folder_id TEXT REFERENCES folders(id) ON DELETE SET NULL,
            sha256 TEXT NOT NULL, size INTEGER NOT NULL, ext TEXT NOT NULL,
            pages INTEGER, added REAL NOT NULL);
        CREATE INDEX IF NOT EXISTS documents_sha ON documents(sha256);
    """)
    return db


def file_path(doc_id: str, ext: str) -> Path:
    return root() / "files" / f"{doc_id}.{ext}"


# ---------- klasörler ----------
def _clean_name(name: str, what: str) -> str:
    name = " ".join((name or "").split())
    if not name or len(name) > 80:
        raise LibraryError(f"{what} adı 1–80 karakter olmalı.")
    if name.casefold() == OTHER.casefold():
        raise LibraryError(f"'{OTHER}' sistem tarafından kullanılıyor; başka bir ad seçin.")
    return name


def list_folders() -> list[dict]:
    with closing(connect()) as db:
        rows = db.execute("""SELECT f.id, f.name, COUNT(d.id) FROM folders f
                             LEFT JOIN documents d ON d.folder_id = f.id GROUP BY f.id ORDER BY f.name COLLATE NOCASE""").fetchall()
        other = db.execute("SELECT COUNT(*) FROM documents WHERE folder_id IS NULL").fetchone()[0]
    folders = [{"id": r[0], "name": r[1], "count": r[2], "system": False} for r in rows]
    folders.append({"id": None, "name": OTHER, "count": other, "system": True})
    return folders


def create_folder(name: str) -> dict:
    name = _clean_name(name, "Klasör")
    folder = {"id": "f-" + uuid.uuid4().hex[:10], "name": name}
    try:
        with closing(connect()) as db, db:
            db.execute("INSERT INTO folders VALUES(?,?,?)", (folder["id"], name, time.time()))
    except sqlite3.IntegrityError:
        raise LibraryError("Bu adda bir klasör zaten var.") from None
    return {**folder, "count": 0, "system": False}


def rename_folder(folder_id: str, name: str) -> dict:
    name = _clean_name(name, "Klasör")
    try:
        with closing(connect()) as db, db:
            if db.execute("UPDATE folders SET name=? WHERE id=?", (name, folder_id)).rowcount == 0:
                raise LibraryError("Klasör bulunamadı.")
    except sqlite3.IntegrityError:
        raise LibraryError("Bu adda bir klasör zaten var.") from None
    return next(f for f in list_folders() if f["id"] == folder_id)


def delete_folder(folder_id: str) -> None:
    """Klasör silinir; içindeki belgeler silinmez, 'Diğer'e geçer."""
    with closing(connect()) as db, db:
        db.execute("UPDATE documents SET folder_id=NULL WHERE folder_id=?", (folder_id,))
        if db.execute("DELETE FROM folders WHERE id=?", (folder_id,)).rowcount == 0:
            raise LibraryError("Klasör bulunamadı.")


# ---------- belgeler ----------
def _state(name: str, sha: str):
    """İndeks durumu ve işleme uyarıları (belge daha önce çıkarıldıysa)."""
    cached = storage.cached_document(storage.document_key(name, sha))
    if cached is None:
        return "not_indexed", []
    document, notes = cached
    own = [note.split(": ", 1)[1] if note.startswith(name + ": ") else note for note in notes]
    # "N sayfa çevrimdışı OCR ile..." bilgi notudur; okunamayan sayfa/OCR hatası uyarıdır.
    return ("searchable" if document["chunks"] else "error"), own


def _row_to_doc(row, folder_names) -> dict:
    doc_id, name, folder_id, sha, size, ext, pages, added = row
    state, notes = _state(name, sha)
    return {"id": doc_id, "name": name, "folder_id": folder_id,
            "folder": folder_names.get(folder_id, OTHER), "type": ext, "size_bytes": size,
            "pages": pages, "added": added, "state": state, "warnings": notes, "sha256": sha}


def list_documents(folder_id: str | None = "*", query: str = "") -> list[dict]:
    """folder_id='*' tümü; None 'Diğer' (klasörsüz); aksi halde o klasör."""
    sql = "SELECT id,name,folder_id,sha256,size,ext,pages,added FROM documents"
    args, where = [], []
    if folder_id is None:
        where.append("folder_id IS NULL")
    elif folder_id != "*":
        where.append("folder_id=?")
        args.append(folder_id)
    if query.strip():
        where.append("name LIKE ?")
        args.append(f"%{query.strip()}%")
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY added DESC"
    with closing(connect()) as db:
        rows = db.execute(sql, args).fetchall()
        names = dict(db.execute("SELECT id,name FROM folders").fetchall())
    return [_row_to_doc(row, names) for row in rows]


def get_documents(ids: list[str]) -> list[dict]:
    with closing(connect()) as db:
        names = dict(db.execute("SELECT id,name FROM folders").fetchall())
        rows = [db.execute("SELECT id,name,folder_id,sha256,size,ext,pages,added FROM documents WHERE id=?", (i,)).fetchone()
                for i in dict.fromkeys(ids)]
    missing = [i for i, row in zip(dict.fromkeys(ids), rows) if row is None]
    if missing:
        raise LibraryError("Seçili belgelerden bazıları kütüphanede bulunamadı.")
    return [_row_to_doc(row, names) for row in rows]


def _page_count(path: Path, ext: str):
    if ext != "pdf":
        return None
    try:
        import fitz
        with fitz.open(str(path)) as document:
            return len(document)
    except Exception:
        return None


def _unique_name(db, name: str) -> str:
    stem, dot, ext = name.rpartition(".")
    candidate, number = name, 2
    while db.execute("SELECT 1 FROM documents WHERE name=?", (candidate,)).fetchone():
        candidate = f"{stem} ({number}){dot}{ext}"
        number += 1
    return candidate


def add_document(source: Path, name: str, folder_id: str | None, sha256: str | None = None) -> tuple[dict, bool]:
    """Dosyayı kütüphaneye kopyalar. Aynı içerik zaten varsa onu döndürür (ikinci değer: yeni mi)."""
    name = (name or "").replace("\\", "/").split("/")[-1].strip()
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise LibraryError(f"{name or 'Dosya'}: Desteklenmeyen tür (PDF, DOCX, TXT, MD).")
    if sha256 is None:
        with source.open("rb") as stream:
            sha256 = hashlib.file_digest(stream, "sha256").hexdigest()
    with closing(connect()) as db, db:
        if folder_id is not None and not db.execute("SELECT 1 FROM folders WHERE id=?", (folder_id,)).fetchone():
            raise LibraryError("Klasör bulunamadı.")
        existing = db.execute("SELECT id FROM documents WHERE sha256=? AND ext=?", (sha256, ext)).fetchone()
        if existing:
            return get_documents([existing[0]])[0], False
        doc_id = "d-" + uuid.uuid4().hex[:12]
        target = file_path(doc_id, ext)
        shutil.copyfile(source, target)
        try:
            db.execute("INSERT INTO documents VALUES(?,?,?,?,?,?,?,?)",
                       (doc_id, _unique_name(db, name), folder_id, sha256, target.stat().st_size, ext,
                        _page_count(target, ext), time.time()))
        except Exception:
            target.unlink(missing_ok=True)
            raise
    return get_documents([doc_id])[0], True


def move_document(doc_id: str, folder_id: str | None) -> dict:
    with closing(connect()) as db, db:
        if folder_id is not None and not db.execute("SELECT 1 FROM folders WHERE id=?", (folder_id,)).fetchone():
            raise LibraryError("Klasör bulunamadı.")
        if db.execute("UPDATE documents SET folder_id=? WHERE id=?", (folder_id, doc_id)).rowcount == 0:
            raise LibraryError("Belge bulunamadı.")
    return get_documents([doc_id])[0]


def delete_document(doc_id: str) -> None:
    with closing(connect()) as db, db:
        row = db.execute("SELECT ext FROM documents WHERE id=?", (doc_id,)).fetchone()
        if row is None:
            raise LibraryError("Belge bulunamadı.")
        db.execute("DELETE FROM documents WHERE id=?", (doc_id,))
    file_path(doc_id, row[0]).unlink(missing_ok=True)


def index_inputs(ids: list[str]) -> list[tuple[str, Path, int, str]]:
    """Mevcut indeksleme işinin beklediği biçim: (ad, yol, boyut, sha256)."""
    return [(d["name"], file_path(d["id"], d["type"]), d["size_bytes"], d["sha256"]) for d in get_documents(ids)]


# ---------- genel bakış ----------
def _is_attention(note: str) -> bool:
    low = note.casefold()
    return "okunamadı" in low or "ocr çalışmadı" in low or "tanıyamadı" in low or "ocr ile metne" in low


def stats() -> dict:
    documents = list_documents()
    folders = list_folders()
    by_type: dict[str, dict] = {}
    for d in documents:
        entry = by_type.setdefault(d["type"], {"type": d["type"], "count": 0, "size_bytes": 0})
        entry["count"] += 1
        entry["size_bytes"] += d["size_bytes"]
    folder_sizes = {}
    for d in documents:
        folder_sizes[d["folder_id"]] = folder_sizes.get(d["folder_id"], 0) + d["size_bytes"]
    attention = [{"id": d["id"], "name": d["name"], "notes": [n for n in d["warnings"] if _is_attention(n)]}
                 for d in documents if any(_is_attention(n) for n in d["warnings"])]
    states = {"searchable": 0, "searchable_with_warnings": 0, "not_indexed": 0, "error": 0}
    flagged = {a["id"] for a in attention}
    for d in documents:
        if d["state"] == "searchable":
            states["searchable_with_warnings" if d["id"] in flagged else "searchable"] += 1
        else:
            states[d["state"]] += 1
    return {
        "documents": len(documents),
        "size_bytes": sum(d["size_bytes"] for d in documents),
        "pages": sum(d["pages"] or 0 for d in documents),
        "searchable": states["searchable"] + states["searchable_with_warnings"],
        "states": states,
        "by_type": sorted(by_type.values(), key=lambda e: -e["count"]),
        "by_folder": [{**f, "size_bytes": folder_sizes.get(f["id"], 0)} for f in folders],
        "largest": [{"id": d["id"], "name": d["name"], "size_bytes": d["size_bytes"], "pages": d["pages"]}
                    for d in sorted(documents, key=lambda d: -d["size_bytes"])[:5]],
        "attention": attention,
        "recent": [{"id": d["id"], "name": d["name"], "added": d["added"]} for d in documents[:5]],
    }
