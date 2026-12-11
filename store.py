"""AgentScan storage: boxes, originals, and the index an agent searches.

A box is one client's pile of scanned receipts and invoices. Everything about a box lives in its
own folder under DATA_DIR/boxes/<box>:

  originals/<sha256>.<ext>   the file exactly as it was uploaded; never changed, never renamed again
  derived/<sha256>/p001.jpg  one picture per page, made from the original; can be made again
  index.sqlite               what was uploaded, what each page says, and what an agent decided

Two layers, kept apart on purpose. The original is the evidence. What was read out of it (text,
date, total) is derived, says who read it, and can be redone; it never replaces the file.
"""
import csv
import hashlib
import io
import json
import os
import re
import secrets
import sqlite3
import subprocess
import tempfile
import threading
import time
import unicodedata
import zipfile
from datetime import date, datetime, timedelta, timezone

DATA = os.environ.get("DATA_DIR", "/data")
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
DEFAULT = "main"
MAX_FILE = int(float(os.environ.get("MAX_FILE_MB", "40")) * 1024 * 1024)
MAX_BOX = int(float(os.environ.get("MAX_BOX_GB", "20")) * 1024 ** 3)
MAX_PAGES = 200  # of one PDF
BIN_DAYS = max(1, int(os.environ.get("BIN_DAYS", "30")))  # how long what an agent removed is kept
PAGE_PX = 2200   # longest side of a page picture
TEXT_MAX = 20000
COMMENT_MAX = 500

HEIF_BRANDS = {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1"}
TEXT_FILES = {"csv": "text/csv", "txt": "text/plain", "sie": "text/plain", "se": "text/plain"}
STATES = ("queued", "read", "unreadable", "failed", "stored", "binned", "removed")
GONE = "('removed', 'binned')"  # not in the box as far as lists, sums and searches go
FIELDS = ("date", "total", "currency", "vat", "vat_rates", "merchant", "org_number", "card_last4", "payment_method", "kind",
          "invoice_number", "due_date", "payment_ref", "legible", "note")
PAYMENTS = ("card", "cash", "swish", "invoice", "other")
KINDS = ("receipt", "invoice", "credit_note", "statement", "other")
COLUMNS = ("date", "total", "currency", "merchant", "card_last4", "kind")  # of FIELDS, also columns

SCHEMA = """
CREATE TABLE IF NOT EXISTS uploads(
  id INTEGER PRIMARY KEY AUTOINCREMENT, sha TEXT NOT NULL, name TEXT NOT NULL, bytes INTEGER NOT NULL,
  mime TEXT NOT NULL, ext TEXT NOT NULL, type TEXT NOT NULL, by TEXT NOT NULL, uploaded_at TEXT NOT NULL,
  duplicate_of INTEGER, removed_at TEXT, removed_by TEXT, pages INTEGER NOT NULL DEFAULT 1, taken_at TEXT,
  binned_at TEXT, binned_by TEXT, bin_reason TEXT);
CREATE INDEX IF NOT EXISTS uploads_sha ON uploads(sha);
CREATE TABLE IF NOT EXISTS docs(
  id INTEGER PRIMARY KEY AUTOINCREMENT, upload_id INTEGER NOT NULL, page INTEGER NOT NULL,
  state TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, error TEXT,
  text_layer TEXT, text TEXT, reader TEXT, read_at TEXT,
  date TEXT, total REAL, currency TEXT, merchant TEXT, card_last4 TEXT, kind TEXT, fields TEXT,
  label TEXT, ref TEXT, note TEXT, labelled_by TEXT, labelled_at TEXT, was TEXT,
  comment TEXT, comment_by TEXT, comment_at TEXT);
CREATE INDEX IF NOT EXISTS docs_upload ON docs(upload_id);
CREATE INDEX IF NOT EXISTS docs_state ON docs(state);
CREATE TABLE IF NOT EXISTS history(
  id INTEGER PRIMARY KEY AUTOINCREMENT, doc_id INTEGER NOT NULL, at TEXT NOT NULL, by TEXT NOT NULL,
  what TEXT NOT NULL, data TEXT);
"""
LATER = (("uploads", "binned_at"), ("uploads", "binned_by"), ("uploads", "bin_reason"), ("docs", "was"),
         ("docs", "comment"), ("docs", "comment_by"), ("docs", "comment_at"))  # columns a box from before lacks
JOIN = ("SELECT d.*, u.name, u.pages, u.uploaded_at, u.by, u.sha, u.bytes, u.mime, u.ext, u.type, u.taken_at, "
        "u.binned_at, u.binned_by, u.bin_reason "
        "FROM docs d JOIN uploads u ON u.id = d.upload_id ")


class Refused(ValueError):
    """An upload that is not taken in; the text is for the agent who sent it, the code for the
    upload page, which says it in the person's language."""
    def __init__(self, code, text):
        super().__init__(text)
        self.code = code


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def clean_name(name):
    """The file's own name, for showing. Never used as a path."""
    name = re.sub(r"[\x00-\x1f\x7f]", "", str(name or "")).replace("\\", "/").rsplit("/", 1)[-1].strip()
    return name[:200] or "file"


def sniff(head, name):
    """(mime, extension, type) from the first bytes, or None for what a box does not take.
    type is image, pdf or file (a bank export: kept and handed to the agent, never read here)."""
    if head[:3] == b"\xff\xd8\xff":
        return "image/jpeg", "jpg", "image"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png", "png", "image"
    if head[:5] == b"%PDF-":
        return "application/pdf", "pdf", "pdf"
    if head[4:8] == b"ftyp" and head[8:12] in HEIF_BRANDS:
        return "image/heic", "heic", "image"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp", "webp", "image"
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return "image/tiff", "tif", "image"
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext in TEXT_FILES and b"\x00" not in head:
        return TEXT_FILES[ext], ext, "file"
    if ext == "xlsx" and head[:4] == b"PK\x03\x04":
        return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx", "file"
    return None


def pdf_pages(path):
    """How many pages a PDF has, or None when poppler cannot open it (encrypted, damaged)."""
    try:
        out = subprocess.run(["pdfinfo", path], capture_output=True, timeout=30, check=True).stdout.decode("utf-8", "replace")
        return max(1, int(re.search(r"^Pages:\s+(\d+)", out, re.M).group(1)))
    except (subprocess.SubprocessError, OSError, AttributeError, ValueError):
        return None


def a_date(value):
    """ÅÅÅÅ-MM-DD that is a real day, else None."""
    try:
        return date.fromisoformat(str(value).strip()[:10]).isoformat()
    except ValueError:
        return None


def number(value):
    """A money amount from 135, "135,00" or "1 234.50 kr", else None."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        n = float(value)
    else:
        s = re.sub(r"[^\d,.\-]", "", str(value).replace("\u2212", "-"))
        if "," in s and "." in s:  # the last one is the decimal sign
            s = s.replace("." if s.rfind(",") > s.rfind(".") else ",", "")
        s = s.replace(",", ".")
        try:
            n = float(s)
        except ValueError:
            return None
    return round(n, 2) if abs(n) < 1e10 else None


def normalise(raw):
    """What a reader said, as the fields the index keeps. Anything it cannot use becomes None:
    a reading is never refused for one odd field."""
    def text(key, n):
        v = raw.get(key)
        v = re.sub(r"\s+", " ", str(v)).strip() if v not in (None, "", [], {}) and not isinstance(v, bool) else ""
        return v[:n] or None

    out = {"date": a_date(raw.get("date")), "total": number(raw.get("total")), "vat": number(raw.get("vat")),
           "due_date": a_date(raw.get("due_date")), "merchant": text("merchant", 120),
           "org_number": text("org_number", 24), "invoice_number": text("invoice_number", 40),
           "payment_ref": text("payment_ref", 40), "note": text("note", 300)}
    rows = []  # VAT per rate: what the bookkeeping needs when a page has more than one
    for r in raw.get("vat_rates") if isinstance(raw.get("vat_rates"), list) else []:
        rate, vat = (number(r.get("rate")), number(r.get("vat"))) if isinstance(r, dict) else (None, None)
        if rate is not None and vat is not None and 0 <= rate <= 100:
            rows.append({"rate": int(rate) if rate == int(rate) else rate, "net": number(r.get("net")), "vat": vat,
                         "gross": number(r.get("gross"))})
    out["vat_rates"] = rows[:8] or None
    if out["vat"] is None and rows:
        out["vat"] = round(sum(r["vat"] for r in rows[:8]), 2)
    cur = (text("currency", 8) or "").upper()
    out["currency"] = cur if re.fullmatch(r"[A-Z]{3}", cur) else None
    card = re.sub(r"\D", "", str(raw.get("card_last4") or ""))
    out["card_last4"] = card[-4:] if len(card) >= 4 else None
    kind = (text("kind", 20) or "").lower()
    out["kind"] = kind if kind in KINDS else None
    paid = (text("payment_method", 20) or "").lower()
    out["payment_method"] = paid if paid in PAYMENTS else None
    sure = raw.get("confidence")  # how sure the built-in reader was of the letters, 0-1
    out["confidence"] = round(float(sure), 2) if isinstance(sure, (int, float)) and not isinstance(sure, bool) and 0 <= sure <= 1 else None
    legible = raw.get("legible")
    out["legible"] = bool(legible) if isinstance(legible, bool) else out["total"] is not None or out["date"] is not None
    return out


_heif_ready = False


def _heif():
    """Let Pillow open an iPhone's HEIC photos."""
    global _heif_ready
    if not _heif_ready:
        try:
            import pillow_heif
            pillow_heif.register_heif_opener()
        except ImportError:
            pass
        _heif_ready = True


class Box:
    def __init__(self, slug):
        self.slug = slug
        self.dir = os.path.join(DATA, "boxes", slug)
        self.originals, self.derived, self.tmp = (os.path.join(self.dir, d) for d in ("originals", "derived", "tmp"))
        for d in (self.dir, self.originals, self.derived, self.tmp):
            os.makedirs(d, mode=0o700, exist_ok=True)
        for left in os.listdir(self.tmp):  # an upload cut off by a restart
            os.remove(os.path.join(self.tmp, left))
        self.lock = threading.RLock()
        self.archiving = threading.Lock()  # one archive at a time: each is a second copy of the period on disk
        self.db = sqlite3.connect(os.path.join(self.dir, "index.sqlite"), check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        # SQLite's own LIKE only knows that A is a: Ö would not find ö
        self.db.create_function("fold", 1, lambda v: v.casefold() if isinstance(v, str) else v, deterministic=True)
        self.db.executescript(SCHEMA)
        for table, column in LATER:
            if column not in {r[1] for r in self.db.execute(f"PRAGMA table_info({table})")}:
                self.db.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")

    # --- small helpers ------------------------------------------------------------------------
    def q(self, sql, args=()):
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def one(self, sql, args=()):
        rows = self.q(sql, args)
        return rows[0] if rows else None

    def run(self, sql, args=()):
        with self.lock:
            return self.db.execute(sql, args).lastrowid

    def original(self, sha, ext):
        return os.path.join(self.originals, f"{sha}.{ext}")

    def page_path(self, sha, page):
        return os.path.join(self.derived, sha, f"p{page:03d}.jpg")

    def used(self):
        return self.one("SELECT COALESCE(SUM(b), 0) AS n FROM (SELECT MAX(bytes) AS b FROM uploads "
                        "WHERE removed_at IS NULL GROUP BY sha)")["n"]

    def log(self, doc_id, by, what, data=None):
        self.run("INSERT INTO history(doc_id, at, by, what, data) VALUES (?,?,?,?,?)",
                 (doc_id, now(), by, what, json.dumps(data, ensure_ascii=False) if data is not None else None))

    # --- taking a file in ---------------------------------------------------------------------
    def add(self, name, read, size, by):
        """Store one uploaded file. read(n) gives its bytes; by is who sent it ("person" or an
        agent's name). Returns what happened, for the upload page and the agent."""
        if not 0 < size <= MAX_FILE:
            raise Refused("size", f"A file may be at most {MAX_FILE // (1024 * 1024)} MB.")
        name = clean_name(name)
        tmp = os.path.join(self.tmp, secrets.token_hex(12))
        digest, head, left = hashlib.sha256(), b"", size
        try:
            with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
                while left:
                    chunk = read(min(left, 1 << 20))
                    if not chunk:
                        break
                    if len(head) < 64:
                        head += chunk[:64 - len(head)]
                    digest.update(chunk)
                    f.write(chunk)
                    left -= len(chunk)
            if left:
                raise Refused("short", "The upload was cut short. Send the file again.")
            kind = sniff(head, name)
            if not kind:
                raise Refused("type", "Not a photo, a PDF or a bank export (csv, xlsx, txt, sie).")
            mime, ext, typ = kind
            sha = digest.hexdigest()
            with self.lock:
                first = self.one("SELECT id, binned_at FROM uploads WHERE sha=? AND removed_at IS NULL AND duplicate_of IS NULL "
                                 "ORDER BY id LIMIT 1", (sha,))
                if first and first["binned_at"]:  # sent again while it lay in the bin: someone wants it
                    self.restore(first["id"], by)
                if first:  # the same bytes again: said, kept as a fact, the file is not stored twice
                    uid = self.run("INSERT INTO uploads(sha,name,bytes,mime,ext,type,by,uploaded_at,duplicate_of,pages) "
                                   "VALUES (?,?,?,?,?,?,?,?,?,0)", (sha, name, size, mime, ext, typ, by, now(), first["id"]))
                    return {"upload": uid, "name": name, "duplicate_of": first["id"], "documents": []}
                if self.used() + size > MAX_BOX:
                    raise Refused("full", "The box is full. Tell the operator.")
                path = self.original(sha, ext)
                os.replace(tmp, path)
                pages, state, error = 1, "queued" if typ != "file" else "stored", None
                if typ == "pdf":
                    n = pdf_pages(path)
                    if n is None:
                        state, error = "failed", "The PDF could not be opened (encrypted or damaged)."
                    elif n > MAX_PAGES:
                        pages, state, error = n, "failed", f"The PDF has {n} pages; at most {MAX_PAGES} are read."
                    else:
                        pages = n
                uid = self.run("INSERT INTO uploads(sha,name,bytes,mime,ext,type,by,uploaded_at,pages) VALUES (?,?,?,?,?,?,?,?,?)",
                               (sha, name, size, mime, ext, typ, by, now(), pages))
                docs = [self.run("INSERT INTO docs(upload_id,page,state,error) VALUES (?,?,?,?)", (uid, p, state, error))
                        for p in range(1, (pages if state != "failed" else 1) + 1)]
                return {"upload": uid, "name": name, "duplicate_of": None, "documents": docs, "pages": pages}
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)

    def remove(self, upload_id, by, only_by=None):
        """Take an upload back: the file is deleted, the row stays and says so. A person removes
        only what a person uploaded (only_by). Copies of the same file go with their first."""
        with self.lock:
            u = self.one("SELECT * FROM uploads WHERE id=? AND removed_at IS NULL", (upload_id,))
            if not u or (only_by and u["by"] != only_by):
                return False
            ids = [upload_id] + ([r["id"] for r in self.q("SELECT id FROM uploads WHERE duplicate_of=? AND removed_at IS NULL",
                                                           (upload_id,))] if u["duplicate_of"] is None else [])
            for i in ids:
                self.run("UPDATE uploads SET removed_at=?, removed_by=? WHERE id=?", (now(), by, i))
            if u["duplicate_of"] is None:
                for d in self.q("SELECT id FROM docs WHERE upload_id=?", (upload_id,)):
                    self.run("UPDATE docs SET state='removed', was=NULL, text=NULL, text_layer=NULL, fields=NULL, date=NULL, "
                             "total=NULL, currency=NULL, merchant=NULL, card_last4=NULL, kind=NULL, comment=NULL, comment_by=NULL, "
                             "comment_at=NULL WHERE id=?", (d["id"],))
                    self.run("UPDATE history SET data=NULL WHERE doc_id=?", (d["id"],))  # what was read and written goes with the file
                    self.log(d["id"], by, "removed")
                for path in [self.original(u["sha"], u["ext"])] + [self.page_path(u["sha"], p) for p in range(1, u["pages"] + 1)]:
                    if os.path.exists(path):
                        os.remove(path)
            return True

    def bin(self, upload_id, by, reason):
        """Set a file aside: out of every list, sum and search, but kept whole, with all that was
        read from it, for BIN_DAYS. Then it is deleted. Returns its documents, or None. This is
        what an agent's removal is: the original may be the only copy of a receipt."""
        with self.lock:
            u = self.one("SELECT id FROM uploads WHERE id=? AND removed_at IS NULL AND binned_at IS NULL AND duplicate_of IS NULL",
                         (upload_id,))
            if not u:
                return None
            self.run("UPDATE uploads SET binned_at=?, binned_by=?, bin_reason=? WHERE removed_at IS NULL AND (id=? OR duplicate_of=?)",
                     (now(), by, reason, upload_id, upload_id))
            docs = [d["id"] for d in self.q("SELECT id FROM docs WHERE upload_id=? AND state != 'removed'", (upload_id,))]
            for d in docs:
                self.run("UPDATE docs SET was=state, state='binned' WHERE id=?", (d,))
                self.log(d, by, "put in the bin", {"reason": reason})
            return docs

    def restore(self, upload_id, by):
        """Take a file out of the bin, as it was. Returns its documents, or None."""
        with self.lock:
            u = self.one("SELECT id FROM uploads WHERE id=? AND removed_at IS NULL AND binned_at IS NOT NULL AND duplicate_of IS NULL",
                         (upload_id,))
            if not u:
                return None
            self.run("UPDATE uploads SET binned_at=NULL, binned_by=NULL, bin_reason=NULL WHERE removed_at IS NULL AND (id=? OR duplicate_of=?)",
                     (upload_id, upload_id))
            docs = [d["id"] for d in self.q("SELECT id FROM docs WHERE upload_id=? AND state='binned'", (upload_id,))]
            for d in docs:
                self.run("UPDATE docs SET state=COALESCE(was, 'queued'), was=NULL WHERE id=?", (d,))
                self.log(d, by, "taken out of the bin")
            return docs

    def sweep(self):
        """Delete what has lain in the bin for BIN_DAYS. Returns how many files went."""
        limit = (datetime.now(timezone.utc) - timedelta(days=BIN_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
        old = self.q("SELECT id FROM uploads WHERE binned_at IS NOT NULL AND binned_at <= ? AND removed_at IS NULL "
                     "AND duplicate_of IS NULL", (limit,))
        return sum(1 for u in old if self.remove(u["id"], "bin"))

    # --- pictures and text made from the original ---------------------------------------------
    def derive(self, doc):
        """Make the page's picture (and, for a PDF, read its text layer). Returns the picture's
        path, or None for a file that has none. The original is only read."""
        from PIL import Image, ImageOps  # here, so the index can be used without Pillow
        Image.MAX_IMAGE_PIXELS = 120_000_000
        _heif()
        src, out = self.original(doc["sha"], doc["ext"]), self.page_path(doc["sha"], doc["page"])
        if doc["type"] == "file":
            return None
        os.makedirs(os.path.dirname(out), mode=0o700, exist_ok=True)
        if doc["type"] == "pdf":
            if not os.path.exists(out):
                subprocess.run(["pdftoppm", "-f", str(doc["page"]), "-l", str(doc["page"]), "-r", "170", "-jpeg",
                                "-singlefile", src, out[:-4]], capture_output=True, timeout=120, check=True)
            if doc["text_layer"] is None:
                text = subprocess.run(["pdftotext", "-f", str(doc["page"]), "-l", str(doc["page"]), "-layout", src, "-"],
                                      capture_output=True, timeout=60).stdout.decode("utf-8", "replace").strip()
                self.run("UPDATE docs SET text_layer=? WHERE id=?", (text[:TEXT_MAX], doc["id"]))
            return out
        if not os.path.exists(out):
            with Image.open(src) as im:
                taken = (im.getexif().get_ifd(0x8769) or {}).get(0x9003)  # DateTimeOriginal
                if taken and re.fullmatch(r"\d{4}:\d\d:\d\d \d\d:\d\d:\d\d", str(taken)):
                    self.run("UPDATE uploads SET taken_at=? WHERE id=?", (str(taken).replace(":", "-", 2).replace(" ", "T"), doc["upload_id"]))
                im = ImageOps.exif_transpose(im).convert("RGB")  # upright, as the phone showed it
                im.thumbnail((PAGE_PX, PAGE_PX))
                im.save(out + ".tmp", "JPEG", quality=88)
            os.replace(out + ".tmp", out)
        return out

    def turn(self, doc, quarter_turns):
        """Set the page's picture upright (the picture, never the original)."""
        from PIL import Image
        path = self.page_path(doc["sha"], doc["page"])
        with Image.open(path) as im:
            im.rotate(90 * quarter_turns, expand=True).save(path + ".tmp", "JPEG", quality=88)
        os.replace(path + ".tmp", path)

    def picture(self, doc, px):
        """The page's picture as JPEG bytes, at most px on its longest side; None if there is none yet."""
        from PIL import Image
        path = self.page_path(doc["sha"], doc["page"])
        if not os.path.exists(path):
            return None
        with Image.open(path) as im:
            im.thumbnail((px, px))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=85)
            return buf.getvalue()

    # --- reading and deciding -----------------------------------------------------------------
    def doc(self, doc_id):
        return self.one(JOIN + "WHERE d.id=?", (doc_id,))

    def next_queued(self, skip=()):
        marks = ",".join("?" * len(skip))
        return self.one(JOIN + f"WHERE d.state='queued' AND d.id NOT IN ({marks}) ORDER BY d.id LIMIT 1", tuple(skip))

    def save_reading(self, doc_id, raw, text, reader):
        """Put a reading on a page. The one before it goes to the history."""
        f = normalise(raw)
        with self.lock:
            old = self.one("SELECT state, fields, reader, read_at FROM docs WHERE id=?", (doc_id,))
            if not old or old["state"] == "removed":
                return "removed", f  # taken back while it was being read: it stays gone
            if old["fields"]:
                self.log(doc_id, reader, "reading replaced", {"reader": old["reader"], "read_at": old["read_at"],
                                                              "fields": json.loads(old["fields"])})
            state = "read" if f["legible"] else "unreadable"
            if old["state"] == "binned":  # read while in the bin: it stays there, and comes back as read
                self.run("UPDATE docs SET was=? WHERE id=?", (state, doc_id))
                state = "binned"
            self.run("UPDATE docs SET state=?, error=NULL, reader=?, read_at=?, text=COALESCE(?, text), fields=?, "
                     "date=?, total=?, currency=?, merchant=?, card_last4=?, kind=? WHERE id=?",
                     (state, reader, now(), text[:TEXT_MAX] if text else None, json.dumps(f, ensure_ascii=False),
                      f["date"], f["total"], f["currency"], f["merchant"], f["card_last4"], f["kind"], doc_id))
            return state, f

    def comment(self, doc_id, text, by):
        """The line a person or an agent writes on a document, for the other to read: what the
        purchase was for, a question, an answer. One line, anyone may change it, and the wording
        before goes to the history."""
        text = re.sub(r"\s+", " ", str(text or "")).strip()[:COMMENT_MAX] or None
        with self.lock:
            old = self.one("SELECT comment, comment_by FROM docs WHERE id=?", (doc_id,))
            if old["comment"] != text:
                self.run("UPDATE docs SET comment=?, comment_by=?, comment_at=? WHERE id=?",
                         (text, by if text else None, now() if text else None, doc_id))
                self.log(doc_id, by, "comment", {"comment": text, "before": old["comment"], "before_by": old["comment_by"]})
        return text

    def mark(self, doc_id, label, ref, note, by):
        self.run("UPDATE docs SET label=?, ref=?, note=?, labelled_by=?, labelled_at=? WHERE id=?",
                 (label or None, ref or None, note or None, by, now(), doc_id))
        self.log(doc_id, by, "marked", {"label": label or None, "ref": ref or None, "note": note or None})

    # --- what an agent asks -------------------------------------------------------------------
    def search(self, a, limit=50, offset=0):
        where, args = ["d.state = 'binned'" if a.get("state") == "binned" else f"d.state NOT IN {GONE}"], []

        def add(sql, *values):
            where.append(sql)
            args.extend(values)

        if a.get("state"):
            add("d.state = ?", a["state"])
        if a.get("kind"):
            add("d.kind = ?", a["kind"])
        if a.get("label") is not None:
            add("d.label = ?", a["label"]) if a["label"] else add("d.label IS NULL")
        def like(value):
            return "%" + str(value).casefold().replace("\\", r"\\").replace("%", r"\%").replace("_", r"\_") + "%"

        if a.get("text"):
            add(r"(fold(d.text) LIKE ? ESCAPE '\' OR fold(d.text_layer) LIKE ? ESCAPE '\' OR fold(d.merchant) LIKE ? ESCAPE '\' "
                r"OR fold(u.name) LIKE ? ESCAPE '\' OR fold(d.comment) LIKE ? ESCAPE '\')", *[like(a["text"])] * 5)
        if a.get("merchant"):
            add(r"fold(d.merchant) LIKE ? ESCAPE '\'", like(a["merchant"]))
        if a.get("card_last4"):
            add("d.card_last4 = ?", str(a["card_last4"])[-4:])
        if a.get("total") is not None:
            total = number(a["total"])
            if total is None:
                raise ValueError("total must be a number")
            add("ABS(d.total - ?) <= ?", total, float(a.get("tolerance") or 0) + 0.005)
        if a.get("total_min") is not None:
            add("d.total >= ?", float(a["total_min"]))
        if a.get("total_max") is not None:
            add("d.total <= ?", float(a["total_max"]))
        if a.get("date"):
            day = a_date(a["date"])
            if not day:
                raise ValueError("date must be YYYY-MM-DD")
            days = max(0, min(int(a.get("days") or 0), 366))
            add("d.date BETWEEN date(?, ?) AND date(?, ?)", day, f"-{days} days", day, f"+{days} days")
        for key, op in (("date_from", ">="), ("date_to", "<=")):
            if a.get(key):
                day = a_date(a[key])
                if not day:
                    raise ValueError(f"{key} must be YYYY-MM-DD")
                add(f"d.date {op} ?", day)
        if a.get("commented"):
            add("d.comment IS NOT NULL")
        if a.get("without_total"):
            add("d.total IS NULL AND d.state = 'read'")
        if a.get("possible_duplicates"):
            add("d.date IS NOT NULL AND d.total IS NOT NULL AND (SELECT COUNT(*) FROM docs x WHERE x.state='read' "
                "AND x.date = d.date AND x.total = d.total AND x.id != d.id) > 0")
        sql = JOIN + "WHERE " + " AND ".join(where)
        total = self.one(f"SELECT COUNT(*) AS n FROM ({sql})", args)["n"]
        order = "d.date, d.total, d.id" if a.get("possible_duplicates") else "d.id"
        rows = self.q(sql + f" ORDER BY {order} LIMIT ? OFFSET ?", args + [max(1, min(int(limit), 500)), max(0, int(offset))])
        return total, rows

    def counts(self):
        states = {r["state"]: r["n"] for r in self.q("SELECT state, COUNT(*) AS n FROM docs GROUP BY state")}
        up = self.one("SELECT COUNT(*) AS files, SUM(duplicate_of IS NOT NULL) AS dups FROM uploads "
                      "WHERE removed_at IS NULL AND binned_at IS NULL")
        span = self.one("SELECT MIN(date) AS a, MAX(date) AS b FROM docs WHERE state='read'")
        marked = self.one(f"SELECT COUNT(*) AS n FROM docs WHERE label IS NOT NULL AND state NOT IN {GONE}")["n"]
        twins = self.one("SELECT COUNT(*) AS n FROM docs d WHERE d.state='read' AND d.date IS NOT NULL AND d.total IS NOT NULL "
                         "AND (SELECT COUNT(*) FROM docs x WHERE x.state='read' AND x.date=d.date AND x.total=d.total AND x.id!=d.id) > 0")["n"]
        blank = self.one("SELECT COUNT(*) AS n FROM docs WHERE state='read' AND total IS NULL")["n"]
        return {"files": up["files"], "same_file_again": up["dups"] or 0, "without_total": blank,
                "documents": sum(n for s, n in states.items() if s not in ("removed", "binned")),
                **{s: states.get(s, 0) for s in STATES if s != "binned"}, "in_bin": states.get("binned", 0), "marked": marked, "possible_duplicates": twins,
                "dates": [span["a"], span["b"]] if span["a"] else None, "bytes": self.used()}

    def merchants(self, limit=30):
        """Who the read documents are from: how many each, and what they add up to."""
        return [{"merchant": r["merchant"], "documents": r["n"], "total": round(r["sum"], 2) if r["sum"] is not None else None}
                for r in self.q("SELECT MIN(merchant) AS merchant, COUNT(*) AS n, SUM(total) AS sum FROM docs "
                                "WHERE state='read' AND merchant IS NOT NULL GROUP BY fold(merchant) "
                                "ORDER BY n DESC, sum DESC LIMIT ?", (limit,))]

    def export_csv(self):
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(CSV_HEAD)
        for r in self.q(JOIN + f"WHERE d.state NOT IN {GONE} ORDER BY d.id"):
            w.writerow(csv_row(r))
        return out.getvalue().encode("utf-8-sig")

    # --- the archive: a period of the ledger as one file to keep elsewhere --------------------
    def years(self):
        """The years the box has documents from, by the date on them, newest first."""
        return [r["y"] for r in self.q("SELECT DISTINCT substr(date, 1, 4) AS y FROM docs WHERE date IS NOT NULL "
                                       f"AND state NOT IN {GONE} ORDER BY y DESC")]

    def archive_files(self, first=None, last=None):
        """The files an archive of the period holds, oldest first: (the pages' rows, name in the
        archive). A file belongs to the period when a page of it is dated in it. A file with no
        date on any page belongs by the day it was uploaded, and lies in its own folder."""
        files = {}
        for r in self.q(JOIN + f"WHERE d.state NOT IN {GONE} ORDER BY d.id"):
            files.setdefault(r["upload_id"], []).append(r)
        out = []
        for pages in files.values():
            dates = [r["date"] for r in pages if r["date"]]
            if not any((not first or first <= d) and (not last or d <= last) for d in dates or [pages[0]["uploaded_at"][:10]]):
                continue
            one = pages[0]
            if dates:
                who = next((r["merchant"] for r in pages if r["merchant"]), None)
                name = f"originals/{one['id']:05d}_{min(dates)}_{plain(who or os.path.splitext(one['name'])[0])}.{one['ext']}"
            else:
                name = f"undated/{one['id']:05d}_{plain(os.path.splitext(one['name'])[0])}.{one['ext']}"
            out.append((pages, name))
        return out

    def archive(self, first=None, last=None):
        """Write the period as a zip and return its path and what it holds. In it: every original
        as it came, the register (the CSV, with where each file lies), the text read from each
        page, the history of every document, and SHA256SUMS over all of it, so that anyone can
        show years later that nothing was changed. The caller removes the file."""
        files = self.archive_files(first, last)
        label = f"{first or 'start'}_{last or 'end'}" if first or last else "all"
        if first and last and first[:4] == last[:4] and first[4:] == "-01-01" and last[4:] == "-12-31":
            label = first[:4]
        root = f"agentscan-{self.slug}-{label}"
        fd, path = tempfile.mkstemp(dir=self.tmp, suffix=".zip")
        os.close(fd)
        sums, problems = [], []
        stamp = datetime.now(timezone.utc).timetuple()[:6]

        def put(name, data):
            info = zipfile.ZipInfo(f"{root}/{name}", date_time=stamp)
            info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
            zf.writestr(info, data)
            sums.append((hashlib.sha256(data).hexdigest(), name))

        try:
            with zipfile.ZipFile(path, "w", allowZip64=True) as zf:
                reg, hist = io.StringIO(), io.StringIO()
                register, history = csv.writer(reg), csv.writer(hist)
                register.writerow(CSV_HEAD + ["archive_file"])
                history.writerow(["id", "at", "by", "what", "data"])
                documents = 0
                for pages, name in files:
                    one = pages[0]
                    info = zipfile.ZipInfo(f"{root}/{name}", date_time=time.strptime(one["uploaded_at"], "%Y-%m-%dT%H:%M:%SZ")[:6])
                    info.compress_type, info.external_attr = zipfile.ZIP_STORED, 0o644 << 16  # photos and PDFs are packed already
                    h = hashlib.sha256()
                    try:
                        with open(self.original(one["sha"], one["ext"]), "rb") as src, zf.open(info, "w", force_zip64=True) as dst:
                            for chunk in iter(lambda: src.read(1 << 20), b""):
                                h.update(chunk)
                                dst.write(chunk)
                    except FileNotFoundError:
                        problems.append(f"{name}: the original is missing from the box")
                        name = ""
                    else:
                        sums.append((h.hexdigest(), name))
                        if h.hexdigest() != one["sha"]:
                            problems.append(f"{name}: differs from the file that was uploaded (sha256 {one['sha']})")
                    for r in pages:
                        documents += 1
                        register.writerow(csv_row(r) + [name])
                        if r["text"] or r["text_layer"]:
                            put(f"text/{r['id']:05d}.txt", (r["text"] or r["text_layer"]).encode())
                        for e in self.q("SELECT * FROM history WHERE doc_id=? ORDER BY id", (r["id"],)):
                            history.writerow(cells([r["id"], e["at"], e["by"], e["what"], e["data"] or ""]))
                put("register.csv", reg.getvalue().encode("utf-8-sig"))
                put("history.csv", hist.getvalue().encode("utf-8-sig"))
                facts = {"box": self.slug, "first": first, "last": last, "made": now(), "files": len(files),
                         "documents": documents, "problems": problems}
                put("README.txt", archive_note(facts).encode())
                zf.writestr(zipfile.ZipInfo(f"{root}/SHA256SUMS", date_time=stamp),
                            "".join(f"{digest}  {name}\n" for digest, name in sorted(sums, key=lambda x: x[1])),
                            compress_type=zipfile.ZIP_DEFLATED)
        except BaseException:
            os.remove(path)
            raise
        return path, {**facts, "name": root + ".zip"}


CSV_HEAD = ["id", "upload", "page", "pages", "file", "uploaded_at", "taken_at", "state", "kind", "date", "total",
            "currency", "vat", "merchant", "org_number", "card_last4", "payment_method", "invoice_number", "due_date", "payment_ref",
            "label", "ref", "note", "sha256", "vat_rates", "comment"]


def cells(row):
    """A row for a CSV that someone will open in a spreadsheet. Text off a receipt, a file name or a
    comment that begins like a formula would be run as one there: it gets an apostrophe in front."""
    return ["'" + v if isinstance(v, str) and v and v[0] in "=+-@\t\r" and not re.fullmatch(r"-?\d+([.,]\d+)?", v) else v for v in row]


def csv_row(r):
    f = json.loads(r["fields"] or "{}")
    return cells([r["id"], r["upload_id"], r["page"], r["pages"], r["name"], r["uploaded_at"], r["taken_at"] or "",
            r["state"], r["kind"] or "", r["date"] or "", "" if r["total"] is None else f"{r['total']:.2f}",
            r["currency"] or "", "" if f.get("vat") is None else f"{f['vat']:.2f}", r["merchant"] or "",
            f.get("org_number") or "", r["card_last4"] or "", f.get("payment_method") or "", f.get("invoice_number") or "",
            f.get("due_date") or "", f.get("payment_ref") or "", r["label"] or "", r["ref"] or "",
            r["note"] or "", r["sha"],
            ";".join(f"{v['rate']}:{v['vat']:.2f}" for v in f.get("vat_rates") or []), r["comment"] or ""])


def plain(text, most=40):
    """A name any system can hold years from now: a-z, 0-9 and hyphens."""
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:most].strip("-") or "file"


def archive_note(f):
    span = f"{f['first'] or 'the start'} to {f['last'] or 'the end'}" if f["first"] or f["last"] else "everything"
    lines = [
        f"AgentScan archive of box '{f['box']}': {span}",
        f"Made {f['made']}. {f['files']} files, {f['documents']} documents (one document is one page).",
        "",
        "originals/     every file exactly as it was uploaded, named <id>_<date>_<from whom>",
        "undated/       files where no date was found on any page; they are here by the day they were uploaded",
        "register.csv   one row per document: id, date, total, VAT, from whom, comment, mark, reference,",
        "               the file's SHA-256 and where the file lies in this archive",
        "text/          the text read from each page, by document id",
        "history.csv    who read, corrected, commented and marked each document, and when",
        "SHA256SUMS     the checksum of every file here",
        "",
        "The id is the document's number in the ledger. It is never reused, and it is what a voucher or a",
        "bank line refers to. The time on each original here is when it was uploaded.",
        "",
        "To check that nothing has changed since the archive was made, in this folder:",
        "    sha256sum -c SHA256SUMS          (Linux)",
        "    shasum -a 256 -c SHA256SUMS      (macOS)",
        "",
        "SVENSKA",
        "Arkiv från AgentScan. originals/ är varje fil precis som den laddades upp. undated/ är filer där",
        "inget datum hittades. register.csv har en rad per dokument: id, datum, belopp, moms, motpart,",
        "kommentar, märkning, hänvisning, filens kontrollsumma och var filen ligger här. text/ är texten som",
        "lästes från varje sida. history.csv är vem som läste, rättade, kommenterade och märkte, och när.",
        "Id:t är dokumentets nummer i liggaren: det återanvänds aldrig, och det är det ett verifikat eller en",
        "bankrad hänvisar till. SHA256SUMS visar att inget har ändrats sedan arkivet gjordes.",
    ]
    if f["problems"]:
        lines += ["", "PROBLEMS FOUND WHEN THE ARCHIVE WAS MADE"] + [f"  {p}" for p in f["problems"]]
    return "\n".join(lines) + "\n"


BOXES = {}


def box(slug):
    if slug not in BOXES:
        BOXES[slug] = Box(slug)
    return BOXES[slug]
