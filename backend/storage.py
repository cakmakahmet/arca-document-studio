"""Local SQLite text cache and memory-mapped persistence of the existing TF-IDF index."""
from contextlib import closing
from pathlib import Path
from collections.abc import Sequence
import hashlib
import json
import os
import sqlite3
import time

import joblib
import sklearn
from .rag_core import Chunk, RetrievalIndex

SCHEMA = "v2-tesseract-2-" + sklearn.__version__


def data_dir():
    root = Path(os.environ.get("ARCA_NO_LLM_DATA_DIR", str(Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ARCA/DocumentStudio-NoLLM/data")))
    path = root / SCHEMA
    path.mkdir(parents=True, exist_ok=True)
    return path


def connect():
    connection = sqlite3.connect(data_dir() / "documents.sqlite", timeout=30)
    connection.execute("PRAGMA journal_mode=WAL")
    connection.executescript("""
        CREATE TABLE IF NOT EXISTS documents (key TEXT PRIMARY KEY, name TEXT, size INTEGER, warnings TEXT);
        CREATE TABLE IF NOT EXISTS chunks (doc_key TEXT, ordinal INTEGER, location TEXT, text TEXT, PRIMARY KEY(doc_key,ordinal));
        CREATE TABLE IF NOT EXISTS sessions (key TEXT PRIMARY KEY, doc_keys TEXT, result TEXT, created REAL);
        CREATE TABLE IF NOT EXISTS generated (key TEXT PRIMARY KEY, result TEXT);
        CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, owner_pid INTEGER, status TEXT, modified REAL);
        CREATE TABLE IF NOT EXISTS embeddings (model TEXT, content TEXT, vector BLOB, PRIMARY KEY(model,content));
        CREATE TABLE IF NOT EXISTS outlines (doc_key TEXT PRIMARY KEY, toc TEXT);
    """)
    return connection


def has_outline(key):
    with closing(connect()) as db:
        return db.execute('SELECT 1 FROM outlines WHERE doc_key=?', (key,)).fetchone() is not None


def save_outline(key, toc):
    with closing(connect()) as db, db:
        db.execute('INSERT OR REPLACE INTO outlines VALUES(?,?)', (key, json.dumps(toc, ensure_ascii=False)))


def load_outlines(keys):
    """PDF bookmarks by document name; documents without bookmarks are omitted."""
    outlines = {}
    with closing(connect()) as db:
        for key in keys:
            row = db.execute('SELECT d.name, o.toc FROM documents d JOIN outlines o ON o.doc_key=d.key WHERE d.key=?', (key,)).fetchone()
            if row and row[1] != '[]':
                outlines[row[0]] = json.loads(row[1])
    return outlines


def save_job_status(status):
    with closing(connect()) as db, db:
        db.execute('INSERT OR REPLACE INTO jobs VALUES(?,?,?,?)',
                   (status['id'], os.getpid(), json.dumps(status, ensure_ascii=False), time.time()))
        db.execute('DELETE FROM jobs WHERE id NOT IN (SELECT id FROM jobs ORDER BY modified DESC LIMIT 100)')


def _process_active(pid):
    if pid == os.getpid():
        return True
    if os.name == 'nt':
        import ctypes
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        kernel.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
        kernel.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def load_job_status(job_id):
    with closing(connect()) as db:
        row = db.execute('SELECT owner_pid,status FROM jobs WHERE id=?', (job_id,)).fetchone()
    if row is None:
        return None
    status = json.loads(row[1])
    if status.get('stage') not in ('completed', 'failed', 'cancelled') and not _process_active(row[0]):
        status.update(stage='failed', error='Uygulama kapandığı için işlem tamamlanamadı. Dosyaları yeniden yükleyin.',
                      finished=time.time())
        save_job_status(status)
    return status


def cached_generation(key):
    with closing(connect()) as db:
        row = db.execute('SELECT result FROM generated WHERE key=?', (key,)).fetchone()
        return json.loads(row[0]) if row else None


def save_generation(key, result):
    with closing(connect()) as db, db:
        db.execute('INSERT OR REPLACE INTO generated VALUES(?,?)', (key, json.dumps(result, ensure_ascii=False)))


def load_embedding(model, content):
    import numpy as np
    with closing(connect()) as db:
        row = db.execute('SELECT vector FROM embeddings WHERE model=? AND content=?', (model, content)).fetchone()
    return np.frombuffer(row[0], dtype=np.float32).copy() if row else None


def save_embeddings(model, values):
    with closing(connect()) as db, db:
        db.executemany('INSERT OR REPLACE INTO embeddings VALUES(?,?,?)',
                       ((model, key, vector.tobytes()) for key, vector in values))


# 2: words split by a soft hyphen at a line end are rejoined.
# 3: TXT/DOCX chunks start at structural headings; DOCX heading styles and tables kept in reading order.
EXTRACTION_VERSION = "3"


def document_key(name, content_hash):
    # The extraction version re-extracts a re-uploaded file; stored sessions keep their keys.
    return hashlib.sha256((name + "\0" + content_hash + "\0" + EXTRACTION_VERSION).encode()).hexdigest()


def cached_document(key):
    with closing(connect()) as db:
        row = db.execute("SELECT name,size,warnings FROM documents WHERE key=?", (key,)).fetchone()
        if row:
            count = db.execute("SELECT COUNT(*) FROM chunks WHERE doc_key=?", (key,)).fetchone()[0]
            return {"name": row[0], "size": row[1], "chunks": count}, json.loads(row[2])
    return None


def save_document(key, name, size, chunks, warnings):
    with closing(connect()) as db, db:
        db.execute("INSERT OR REPLACE INTO documents VALUES(?,?,?,?)", (key, name, size, json.dumps(warnings, ensure_ascii=False)))
        db.execute("DELETE FROM chunks WHERE doc_key=?", (key,))
        db.executemany("INSERT INTO chunks VALUES(?,?,?,?)",
                       ((key, c.ordinal, c.location, c.text) for c in chunks))


class DiskChunks(Sequence):
    def __init__(self, keys):
        self.keys = list(keys)
        with closing(connect()) as db:
            self.counts = [db.execute("SELECT COUNT(*) FROM chunks WHERE doc_key=?", (key,)).fetchone()[0] for key in keys]
        self.length = sum(self.counts)

    def __len__(self):
        return self.length

    def positions(self):
        """Source positions without loading document text for summary sampling."""
        offset = 0
        with closing(connect()) as db:
            for key, count in zip(self.keys, self.counts):
                name = db.execute("SELECT name FROM documents WHERE key=?", (key,)).fetchone()[0]
                yield name, range(offset, offset + count)
                offset += count

    def __iter__(self):
        with closing(connect()) as db:
            for key in self.keys:
                name = db.execute("SELECT name FROM documents WHERE key=?", (key,)).fetchone()[0]
                for ordinal, location, text in db.execute("SELECT ordinal,location,text FROM chunks WHERE doc_key=? ORDER BY ordinal", (key,)):
                    yield Chunk(name, location, text, ordinal)

    def __getitem__(self, index):
        if isinstance(index, slice):
            return [self[i] for i in range(*index.indices(len(self)))]
        if index < 0:
            index += len(self)
        if not 0 <= index < len(self):
            raise IndexError(index)
        with closing(connect()) as db:
            for key, count in zip(self.keys, self.counts):
                if index < count:
                    name = db.execute("SELECT name FROM documents WHERE key=?", (key,)).fetchone()[0]
                    row = db.execute("SELECT ordinal,location,text FROM chunks WHERE doc_key=? AND ordinal=?", (key, index + 1)).fetchone()
                    return Chunk(name, row[1], row[2], row[0])
                index -= count


def index_key(keys):
    return hashlib.sha256(("|".join(keys)).encode()).hexdigest()


def load_index(key, keys):
    path = data_dir() / f"{key}.joblib"
    if not path.is_file():
        return None
    try:
        payload = joblib.load(path, mmap_mode="r")
    except (ValueError, EOFError, OSError):
        return None
    index = RetrievalIndex.__new__(RetrievalIndex)
    index.chunks = DiskChunks(keys)
    for attr, value in payload.items():
        setattr(index, attr, value)
    return index


def save_index(key, keys, index, result):
    path = data_dir() / f"{key}.joblib"
    temporary = path.with_suffix(".pending")
    try:
        names = ("word", "char", "word_matrix", "char_matrix", "bm25", "bm25_matrix", "doc_lengths", "avg_length", "semantic_matrix", "semantic_identity")
        joblib.dump({name: getattr(index, name) for name in names if hasattr(index, name)}, temporary, compress=0)
        temporary.replace(path)

    finally:
        temporary.unlink(missing_ok=True)


def last_session():
    with closing(connect()) as db:
        row = db.execute("SELECT key,doc_keys,result FROM sessions ORDER BY created DESC LIMIT 1").fetchone()
    if row:
        return row[0], json.loads(row[1]), json.loads(row[2])
    return None


def remember_session(key, keys, result):
    with closing(connect()) as db, db:
        db.execute("INSERT OR REPLACE INTO sessions VALUES(?,?,?,?)", (key, json.dumps(keys), json.dumps(result, ensure_ascii=False), time.time()))


def forget_session(key):
    with closing(connect()) as db, db:
        db.execute("DELETE FROM sessions WHERE key=?", (key,))
