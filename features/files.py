"""Local document and dataset extraction. Reads files incrementally so large files stay cheap."""
import csv
import math
from itertools import islice
from pathlib import Path

DOCUMENT_TYPES = (".txt", ".md", ".pdf", ".docx", ".csv", ".xlsx", ".py", ".json", ".log")
TABLE_TYPES = (".csv", ".xlsx")
MAX_SCAN_ROWS = 200_000


class ExtractionError(Exception):
    pass


def extract_document(path, limit=16000):
    """Return (text, truncated) for a supported document, reading at most ~``limit`` characters."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext in TABLE_TYPES:
        text = profile_table(path)
        return text[:limit], len(text) > limit
    if ext in (".txt", ".md", ".py", ".json", ".log"):
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            text = f.read(limit + 1)
    elif ext == ".pdf":
        try:
            import pypdf
        except ImportError as exc:
            raise ExtractionError("PDF support needs the 'pypdf' package. Run SATVEX_Setup.bat again.") from exc
        reader = pypdf.PdfReader(str(path))
        parts, size = [], 0
        for page in reader.pages:
            page_text = page.extract_text() or ""
            parts.append(page_text)
            size += len(page_text)
            if size > limit:
                break
        text = "\n".join(parts)
        if not text.strip():
            raise ExtractionError("No text could be extracted. The PDF may be scanned images (OCR is not supported).")
    elif ext == ".docx":
        try:
            from docx import Document
        except ImportError as exc:
            raise ExtractionError("Word support needs the 'python-docx' package. Run SATVEX_Setup.bat again.") from exc
        doc = Document(str(path))
        lines = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:
                lines.append(" | ".join(cell.text.strip() for cell in row.cells))
        text = "\n".join(lines)
    else:
        raise ExtractionError(f"Unsupported file type: {ext or 'unknown'}")
    return text[:limit], len(text) > limit


def _iter_rows(path):
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".csv":
        with open(path, "r", encoding="utf-8-sig", errors="replace", newline="") as f:
            sample = f.read(4096)
            f.seek(0)
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
            except csv.Error:
                dialect = csv.excel
            for row in csv.reader(f, dialect):
                yield row
    elif ext == ".xlsx":
        try:
            from openpyxl import load_workbook
        except ImportError as exc:
            raise ExtractionError("Excel support needs the 'openpyxl' package. Run SATVEX_Setup.bat again.") from exc
        wb = load_workbook(str(path), read_only=True, data_only=True)
        try:
            for row in wb.active.iter_rows(values_only=True):
                yield ["" if v is None else str(v) for v in row]
        finally:
            wb.close()
    else:
        raise ExtractionError("Choose a CSV or XLSX file.")


def _number(value):
    value = (value or "").strip().replace(",", "")
    if not value:
        return None
    try:
        n = float(value)
    except ValueError:
        return None
    return n if math.isfinite(n) else None


def _fmt(n):
    return f"{n:,.0f}" if float(n).is_integer() else f"{n:,.3f}"


def profile_table(path, preview_rows=40, max_scan=MAX_SCAN_ROWS):
    """Summarise a CSV/XLSX: row count, per-column statistics over the whole file, and a preview.

    The statistics are computed by SATVEX (exact), so the local model doesn't have to guess
    calculations from a partial preview.
    """
    rows = _iter_rows(path)
    header = next(rows, None)
    if not header:
        raise ExtractionError("The file is empty.")
    header = [h.strip() or f"column_{i + 1}" for i, h in enumerate(header)]
    stats = [{"count": 0, "num": 0, "sum": 0.0, "min": None, "max": None, "blank": 0, "uniq": set()} for _ in header]
    preview, total, scanned_all = [], 0, True
    for row in rows:
        if total >= max_scan:
            scanned_all = False
            break
        total += 1
        if len(preview) < preview_rows:
            preview.append(row)
        for i, s in enumerate(stats):
            value = row[i] if i < len(row) else ""
            if not str(value).strip():
                s["blank"] += 1
                continue
            s["count"] += 1
            n = _number(str(value))
            if n is not None:
                s["num"] += 1
                s["sum"] += n
                s["min"] = n if s["min"] is None else min(s["min"], n)
                s["max"] = n if s["max"] is None else max(s["max"], n)
            if len(s["uniq"]) <= 1000:
                s["uniq"].add(str(value).strip())

    name = Path(path).name
    lines = [f"Dataset: {name}",
             f"Rows: {total:,}{'+ (stopped counting at ' + format(max_scan, ',') + ')' if not scanned_all else ''}",
             f"Columns ({len(header)}): {', '.join(header)}", "", "Column statistics (computed by SATVEX over all rows scanned):"]
    for h, s in zip(header, stats):
        if s["count"] and s["num"] >= 0.9 * s["count"]:
            mean = s["sum"] / s["num"]
            lines.append(f"- {h}: numeric; min {_fmt(s['min'])}, max {_fmt(s['max'])}, mean {_fmt(mean)}, "
                         f"sum {_fmt(s['sum'])}, blanks {s['blank']}")
        else:
            uniq = len(s["uniq"])
            uniq_text = "1000+" if uniq > 1000 else str(uniq)
            lines.append(f"- {h}: text; {uniq_text} distinct values, blanks {s['blank']}")
    lines += ["", f"First {len(preview)} rows:", " | ".join(header)]
    lines += [" | ".join(str(v) for v in islice(r, len(header))) for r in preview]
    return "\n".join(lines)
