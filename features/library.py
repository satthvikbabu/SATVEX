"""My Documents: index folders of PDFs / Word / text files and find the passages that answer a question.

Search = BM25 keyword ranking (always available) + meaning-based similarity with a small Ollama
embedding model when it is installed (nomic-embed-text). Answers cite the file and page.
"""
import logging
import math
import re
from array import array
from collections import Counter
from pathlib import Path

from database import get_connection
from features.settings import get_setting

log = logging.getLogger("satvex.library")

TYPES = (".pdf", ".docx", ".txt", ".md", ".py", ".json", ".log")
CHUNK_CHARS = 900
OVERLAP = 150
_STOP = set("""a an the and or but if of to in on at by for with from as is are was were be been being it its this that
these those i you he she we they my your our their me him her us them what which who whom how why when where do does did
not no so than too very can will just about into over under again further then once here there all any both each few
more most other some such only own same""".split())


class LibraryError(Exception):
    pass


# --------------------------------------------------------------------------- text
def tokens(text):
    return [w for w in re.findall(r"[a-z0-9]{2,}", (text or "").lower()) if w not in _STOP]


def extract_pages(path):
    """[(page number or None, text)] for a supported file."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".pdf":
        import pypdf
        reader = pypdf.PdfReader(str(path))
        return [(i, page.extract_text() or "") for i, page in enumerate(reader.pages, 1)]
    if ext == ".docx":
        from docx import Document
        doc = Document(str(path))
        lines = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:
                lines.append(" | ".join(cell.text.strip() for cell in row.cells))
        return [(None, "\n".join(lines))]
    if ext in TYPES:
        return [(None, path.read_text(encoding="utf-8", errors="replace"))]
    raise LibraryError(f"Unsupported file type: {ext}")


def chunk_text(text, size=CHUNK_CHARS, overlap=OVERLAP):
    """Split text into ~size-character pieces on paragraph/sentence boundaries, with a little overlap."""
    text = re.sub(r"[ \t]+", " ", text or "").strip()
    if not text:
        return []
    pieces = [p.strip() for p in re.split(r"(?<=[.!?])\s+|\n{2,}", text) if p.strip()]
    chunks, current = [], ""
    for piece in pieces:
        while len(piece) > size:  # a very long sentence: hard split
            chunks.append((current + " " + piece[:size]).strip())
            current, piece = "", piece[size - overlap:]
        if len(current) + len(piece) + 1 > size and current:
            chunks.append(current.strip())
            current = current[-overlap:]  # carry the end of the previous chunk forward
        current = (current + " " + piece).strip()
    if current.strip():
        chunks.append(current.strip())
    return chunks


# --------------------------------------------------------------------------- embeddings (optional)
def _embed_model():
    return (get_setting("embed_model") or "nomic-embed-text").strip()


def embed(texts):
    """List of vectors from Ollama, or None if the embedding model isn't available."""
    if not texts:
        return []
    try:
        import ollama
        resp = ollama.embed(model=_embed_model(), input=list(texts))
        vectors = getattr(resp, "embeddings", None)
        if vectors is None and isinstance(resp, dict):
            vectors = resp.get("embeddings")
        return [list(v) for v in vectors] if vectors else None
    except Exception as exc:
        log.info("Embeddings unavailable: %s", exc)
        return None


def _pack(vec):
    return array("f", vec).tobytes()


def _unpack(blob):
    a = array("f")
    a.frombytes(blob)
    return a


def _cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


# --------------------------------------------------------------------------- index
def add_file(path, use_embeddings=True):
    """Index one file (re-indexes it if it changed). Returns the number of chunks."""
    path = Path(path).resolve()
    modified = path.stat().st_mtime
    with get_connection() as c:
        row = c.execute("SELECT id, modified, chunks FROM doc_sources WHERE path=?", (str(path),)).fetchone()
    if row and row["modified"] == modified:
        return row["chunks"]
    records = []
    for page, text in extract_pages(path):
        for piece in chunk_text(text):
            records.append((page, piece))
    vectors = embed([f"{path.stem}: {t}" for _p, t in records]) if (use_embeddings and records) else None
    with get_connection() as c:
        if row:
            c.execute("DELETE FROM doc_chunks WHERE source_id=?", (row["id"],))
            c.execute("UPDATE doc_sources SET modified=?, chunks=? WHERE id=?", (modified, len(records), row["id"]))
            sid = row["id"]
        else:
            sid = c.execute("INSERT INTO doc_sources(path,name,modified,chunks) VALUES(?,?,?,?)",
                            (str(path), path.name, modified, len(records))).lastrowid
        c.executemany("INSERT INTO doc_chunks(source_id,page,text,embedding) VALUES(?,?,?,?)",
                      [(sid, p, t, _pack(vectors[i]) if vectors else None) for i, (p, t) in enumerate(records)])
    return len(records)


def add_folder(folder, progress=None, cancel=None):
    """Index every supported file under ``folder``. progress(done, total, name). Returns (files, chunks, errors)."""
    files = [p for p in Path(folder).rglob("*") if p.is_file() and p.suffix.lower() in TYPES]
    total_chunks, errors = 0, []
    for i, path in enumerate(files, 1):
        if cancel is not None and cancel.is_set():
            break
        if progress:
            progress(i, len(files), path.name)
        try:
            total_chunks += add_file(path)
        except Exception as exc:
            log.warning("Could not index %s: %s", path, exc)
            errors.append(f"{path.name}: {exc}")
    return len(files), total_chunks, errors


def list_sources():
    with get_connection() as c:
        return [dict(r) for r in c.execute("SELECT id, name, path, chunks, added_at FROM doc_sources ORDER BY name")]


def remove_source(source_id):
    with get_connection() as c:
        c.execute("DELETE FROM doc_chunks WHERE source_id=?", (source_id,))
        c.execute("DELETE FROM doc_sources WHERE id=?", (source_id,))


def stats():
    with get_connection() as c:
        files = c.execute("SELECT COUNT(*) FROM doc_sources").fetchone()[0]
        chunks = c.execute("SELECT COUNT(*) FROM doc_chunks").fetchone()[0]
        embedded = c.execute("SELECT COUNT(*) FROM doc_chunks WHERE embedding IS NOT NULL").fetchone()[0]
    return {"files": files, "chunks": chunks, "embedded": embedded}


# --------------------------------------------------------------------------- search
def search(query, k=5):
    """Best passages for a question: [{name, page, text, score}] (empty if nothing relevant)."""
    q = tokens(query)
    with get_connection() as c:
        rows = c.execute("SELECT ch.id, ch.page, ch.text, ch.embedding, s.name FROM doc_chunks ch "
                         "JOIN doc_sources s ON s.id = ch.source_id").fetchall()
    if not rows or not q:
        return []
    docs = [tokens(r["name"] + " " + r["text"]) for r in rows]
    n = len(docs)
    avg = sum(len(d) for d in docs) / n or 1
    df = Counter(w for d in docs for w in set(d))
    k1, b = 1.5, 0.75
    bm25 = []
    for d in docs:
        tf = Counter(d)
        score = 0.0
        for w in set(q):
            if w in tf:
                idf = math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5))
                score += idf * tf[w] * (k1 + 1) / (tf[w] + k1 * (1 - b + b * len(d) / avg))
        bm25.append(score)
    top = max(bm25) or 1.0
    scores = [s / top for s in bm25]

    if any(r["embedding"] for r in rows):
        qv = embed([query])
        if qv:
            for i, r in enumerate(rows):
                if r["embedding"]:
                    sim = _cosine(qv[0], _unpack(r["embedding"]))
                    scores[i] = 0.4 * scores[i] + 0.6 * max(0.0, (sim - 0.3) / 0.7)  # meaning counts most
    ranked = sorted(range(n), key=lambda i: scores[i], reverse=True)
    return [{"name": rows[i]["name"], "page": rows[i]["page"], "text": rows[i]["text"], "score": round(scores[i], 3)}
            for i in ranked[:k] if scores[i] > 0.15]


def format_sources(hits):
    """Numbered passages for the model prompt."""
    lines = []
    for i, h in enumerate(hits, 1):
        where = f"{h['name']}, page {h['page']}" if h["page"] else h["name"]
        lines.append(f"[{i}] ({where})\n{h['text']}")
    return "\n\n".join(lines)
