"""What a person meets: the personal link, the upload page, and what happens to a file."""
import hashlib
import json
import os

import server
import store
from conftest import FAKE, OPERATOR, http, jpeg, pdf, person_upload, session, settle


def listing(cookie):
    return json.loads(http("GET", "/upload/list", key=None, headers=cookie)[2])


def test_nothing_opens_without_the_link():
    assert http("GET", "/upload", key=None)[0] == 401
    assert http("GET", "/upload/list", key=None)[0] == 401
    assert http("GET", "/u/" + "x" * 40, key=None)[0] == 404
    assert http("POST", "/upload/file?name=a.jpg", raw=jpeg("a"), key=None, headers={"X-Scan": "1"})[0] == 401
    assert http("GET", "/health/" + "x" * 40, key=None)[0] == 404
    assert http("GET", "/health", key=None)[0] == 200


def test_the_link_gives_a_session_and_keeps_the_code_out_of_the_page():
    status, headers, _ = http("GET", f"/u/{server.upload_code('alfa')}", key=None)
    assert status == 303 and headers["Location"] == "/upload"
    cookie = headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie and "Path=/upload" in cookie
    status, headers, body = http("GET", "/upload", key=None, headers={"Cookie": cookie.split(";")[0]})
    assert status == 200 and "Skanna till alfa" in body.decode()
    assert server.upload_code("alfa") not in body.decode() and OPERATOR not in body.decode()
    assert "script-src 'self'" in headers["Content-Security-Policy"] and headers["X-Robots-Tag"].startswith("noindex")


def test_another_site_cannot_upload_with_the_persons_cookie():
    status, _, _ = http("POST", "/upload/file?name=a.jpg", raw=jpeg("csrf"), key=None, headers=session())
    assert status == 403  # no X-Scan header: a plain form post from elsewhere


def test_a_photo_is_stored_untouched_read_and_shown():
    cookie, data = session(), jpeg("livs 135", exif_time="2026:10:05 13:22:10")
    status, _, body = person_upload("IMG_0412.JPG", data, cookie=cookie)
    assert status == 200
    out = json.loads(body)
    settle()
    b = store.box("alfa")
    u = b.one("SELECT * FROM uploads WHERE id=?", (out["upload"],))
    assert u["name"] == "IMG_0412.JPG" and u["by"] == "person" and u["taken_at"] == "2026-10-05T13:22:10"
    with open(b.original(u["sha"], "jpg"), "rb") as f:
        assert f.read() == data and hashlib.sha256(data).hexdigest() == u["sha"]
    assert os.stat(b.original(u["sha"], "jpg")).st_mode & 0o077 == 0
    row = next(r for r in listing(cookie)["rows"] if r["upload"] == out["upload"])
    assert row["state"] == "read" and row["total"] == 135.0 and row["merchant"] == "Exempel Livs" and row["mine"]
    status, headers, thumb = http("GET", f"/upload/thumb/{row['doc']}", key=None, headers=cookie)
    assert status == 200 and thumb[:3] == b"\xff\xd8\xff" and len(thumb) < len(data)
    assert FAKE.calls[-1]["image"] and FAKE.calls[-1]["auth"] == "Bearer vision-key" and FAKE.calls[-1]["model"] == "fake-eyes"


def test_the_same_file_again_is_said_and_not_stored_twice():
    cookie, data = session(), jpeg("twice")
    first = json.loads(person_upload("a.jpg", data, cookie=cookie)[2])
    again = json.loads(person_upload("b.jpg", data, cookie=cookie)[2])
    assert again["duplicate_of"] == first["upload"] and again["documents"] == []
    settle()
    rows = listing(cookie)["rows"]
    assert next(r for r in rows if r["upload"] == again["upload"])["state"] == "duplicate"
    assert store.box("alfa").counts()["same_file_again"] >= 1


def test_a_hard_to_read_receipt_is_said_at_once():
    FAKE.answer = {"text": "???", "legible": False, "date": None, "total": None}
    cookie = session()
    out = json.loads(person_upload("blurry.jpg", jpeg("blurry"), cookie=cookie)[2])
    settle()
    assert next(r for r in listing(cookie)["rows"] if r["upload"] == out["upload"])["state"] == "unreadable"


def test_a_person_can_take_a_file_back_and_it_is_deleted():
    cookie, data = session(), jpeg("private photo")
    out = json.loads(person_upload("oops.jpg", data, cookie=cookie)[2])
    settle()
    b = store.box("alfa")
    path = b.original(hashlib.sha256(data).hexdigest(), "jpg")
    assert os.path.exists(path)
    assert http("POST", f"/upload/remove?id={out['upload']}", raw=b"", key=None, headers={**cookie, "X-Scan": "1"})[0] == 200
    assert not os.path.exists(path) and not os.path.exists(b.page_path(hashlib.sha256(data).hexdigest(), 1))
    assert all(r["upload"] != out["upload"] for r in listing(cookie)["rows"])
    doc = b.one("SELECT * FROM docs WHERE upload_id=?", (out["upload"],))
    assert doc["state"] == "removed" and doc["text"] is None and doc["merchant"] is None
    assert http("POST", f"/upload/remove?id={out['upload']}", raw=b"", key=None, headers={**cookie, "X-Scan": "1"})[0] == 404


def test_what_is_not_a_scan_is_refused_and_too_large_too():
    cookie = session()
    assert person_upload("page.html", b"<html><script>alert(1)</script></html>", cookie=cookie)[0] == 415
    assert person_upload("tool.jpg", b"MZ\x90\x00" + b"\x00" * 200, cookie=cookie)[0] == 415  # the name does not decide
    assert person_upload("big.jpg", b"\xff\xd8\xff" + b"0" * (2 * 1024 * 1024 + 1), cookie=cookie)[0] == 413
    assert not os.listdir(store.box("alfa").tmp)


def test_a_pdf_gets_one_document_per_page_and_is_read_from_its_text():
    long = "\n".join(["Faktura 2026-118 fran Exempel Bygg AB, org.nr 556100-0001."] * 6)  # lines that fit the page
    FAKE.answer = lambda parts: {"kind": "invoice", "date": "2026-09-30", "total": "10 502,56", "currency": "SEK",
                                 "merchant": "Exempel Bygg AB", "invoice_number": "2026-118", "legible": True}
    cookie = session()
    data = pdf([long + "\nSida 1", long + "\nSida 2"])
    out = json.loads(person_upload("faktura.pdf", data, cookie=cookie)[2])
    assert out["pages"] == 2 and len(out["documents"]) == 2
    settle()
    b = store.box("alfa")
    docs = b.q("SELECT * FROM docs WHERE upload_id=? ORDER BY page", (out["upload"],))
    assert [d["state"] for d in docs] == ["read", "read"] and docs[0]["total"] == 10502.56
    assert "Sida 1" in docs[0]["text_layer"] and "Sida 2" in docs[1]["text_layer"]
    assert not any(c["image"] for c in FAKE.calls) and "Faktura 2026-118" in FAKE.calls[0]["text"]
    assert os.path.exists(b.page_path(hashlib.sha256(data).hexdigest(), 2))  # the picture is still made, for people and get_image


def test_a_bank_export_is_kept_and_not_read():
    cookie, data = session(), "Datum;Text;Belopp\n2026-10-05;EXEMPEL LIVS;-135,00\n".encode()
    out = json.loads(person_upload("kontoutdrag-2026.csv", data, cookie=cookie)[2])
    settle()
    doc = store.box("alfa").one("SELECT * FROM docs WHERE upload_id=?", (out["upload"],))
    assert doc["state"] == "stored" and not FAKE.calls


def test_a_new_operator_token_ends_the_sessions(monkeypatch):
    cookie = session()
    assert http("GET", "/upload/list", key=None, headers=cookie)[0] == 200
    monkeypatch.setattr(server, "OPERATOR", "n" * 40)
    assert http("GET", "/upload/list", key=None, headers=cookie)[0] == 401


def test_the_operator_sees_every_box_and_its_link():
    assert http("GET", f"/health/{OPERATOR}", key=None)[0] == 404  # never in the address
    assert http("GET", "/health/boxes", key=None)[0] == 404 and http("GET", "/health/boxes", key="x" * 40)[0] == 404
    status, _, body = http("GET", "/health/boxes", key=OPERATOR)
    view = json.loads(body)
    assert status == 200 and [b["box"] for b in view["boxes"]] == ["alfa", "beta"]
    assert view["boxes"][0]["upload_link"].endswith("/u/" + server.upload_code("alfa"))
    assert view["boxes"][0]["keys"] == ["hermes"] and "kkkk" not in body.decode()


def test_an_iphone_heic_photo_is_kept_as_heic_and_gets_a_jpeg_picture():
    import io
    import pillow_heif
    from PIL import Image
    pillow_heif.register_heif_opener()
    buf = io.BytesIO()
    Image.new("RGB", (640, 960), (240, 240, 235)).save(buf, "HEIF", quality=80)
    data, cookie = buf.getvalue(), session()
    out = json.loads(person_upload("IMG_2291.HEIC", data, cookie=cookie)[2])
    settle()
    b = store.box("alfa")
    sha = hashlib.sha256(data).hexdigest()
    with open(b.original(sha, "heic"), "rb") as f:
        assert f.read() == data  # the original stays HEIC
    with open(b.page_path(sha, 1), "rb") as f:
        assert f.read(3) == b"\xff\xd8\xff"  # what people and the reader see is a JPEG made from it
    assert next(r for r in listing(cookie)["rows"] if r["upload"] == out["upload"])["state"] == "read"


def test_a_row_opens_a_larger_picture_and_what_was_read():
    cookie = session()
    out = json.loads(person_upload("view.jpg", jpeg("to view"), cookie=cookie)[2])
    settle()
    doc = out["documents"][0]
    status, _, body = http("GET", f"/upload/doc/{doc}", key=None, headers=cookie)
    d = json.loads(body)
    assert status == 200 and d["state"] == "read" and d["picture"] and d["read_by"] == "fake-eyes"
    assert d["fields"]["total"] == 135.0 and d["fields"]["card_last4"] == "7129" and "TOTALT" in d["text"]
    status, headers, big = http("GET", f"/upload/picture/{doc}", key=None, headers=cookie)
    assert status == 200 and big[:3] == b"\xff\xd8\xff" and headers["Cache-Control"].startswith("private")
    assert http("GET", f"/upload/doc/{doc}", key=None)[0] == 401
    other = session("beta")  # another box's link sees nothing of this one
    assert http("GET", f"/upload/doc/{doc}", key=None, headers=other)[0] == 404
    assert http("GET", f"/upload/picture/{doc}", key=None, headers=other)[0] == 404


def test_a_new_version_of_the_page_never_meets_an_old_script():
    import page
    body = http("GET", "/upload", key=None, headers=session())[2].decode()
    assert f'/static/app.js?v={page.VERSION}' in body and f'/static/app.css?v={page.VERSION}' in body
    assert "immutable" in http("GET", f"/static/app.js?v={page.VERSION}", key=None)[1]["Cache-Control"]
    assert http("GET", "/static/app.js", key=None)[1]["Cache-Control"] == "no-cache"  # an address without the fingerprint is not kept
    assert http("GET", "/upload", key=None, headers=session())[1]["Cache-Control"] == "no-store"


def test_the_list_can_be_searched_by_what_is_written_on_the_receipt():
    import urllib.parse
    cookie = session()
    FAKE.answer = {"text": "EXEMPEL SKOR\nLöparskor Älgen 42\nTOTALT 899,00", "date": "2026-08-03", "total": 899.0,
                   "merchant": "Exempel Skor", "legible": True}
    out = json.loads(person_upload("IMG_7001.JPG", jpeg("skor"), cookie=cookie)[2])
    settle()

    def found(q):
        rows = json.loads(http("GET", "/upload/list?q=" + urllib.parse.quote(q), key=None, headers=cookie)[2])["rows"]
        return [r["upload"] for r in rows]

    assert found("älgen") == [out["upload"]]          # a word on the receipt, any case, with ä
    assert found("exempel skor") == [out["upload"]]   # the merchant
    assert found("IMG_7001") == [out["upload"]]       # the file name
    assert found("2026-08") == [out["upload"]]        # the receipt's month
    assert found("finns inte") == [] and found("100%") == []
    body = http("GET", "/upload", key=None, headers=cookie)[2].decode()
    assert 'id="q"' in body and 'id="filter"' in body and 'id="sort"' in body and "<svg" in body


def test_the_home_screen_app_has_a_picture_and_starts_at_the_persons_link():
    import io
    import page
    from PIL import Image
    cookie, code = session(), server.upload_code("alfa")
    status, headers, body = http("GET", "/upload", key=None, headers=cookie)
    assert f'rel="apple-touch-icon" href="/static/icon-180.png?v={page.VERSION}"' in body.decode()
    assert 'rel="manifest" href="/upload/app.webmanifest" crossorigin="use-credentials"' in body.decode()
    assert code not in body.decode() and "manifest-src 'self'" in headers["Content-Security-Policy"]
    status, headers, png = http("GET", f"/static/icon-180.png?v={page.VERSION}", key=None)  # a phone asks without the cookie
    assert status == 200 and headers["Content-Type"] == "image/png" and "immutable" in headers["Cache-Control"]
    picture = Image.open(io.BytesIO(png))
    assert picture.size == (180, 180) and picture.mode == "RGB"  # square, no transparency
    assert http("GET", "/static/icon-999.png", key=None)[0] == 404
    # the app on the home screen has its own cookies: it has to come in through the link, and only
    # someone already inside is told what the link is
    assert http("GET", "/upload/app.webmanifest", key=None)[0] == 401
    status, headers, app = http("GET", "/upload/app.webmanifest", key=None, headers=cookie)
    app = json.loads(app)
    assert status == 200 and headers["Cache-Control"] == "no-store" and headers["Content-Type"] == "application/manifest+json"
    assert app["start_url"] == f"/u/{code}" and app["scope"] == "/" and app["display"] == "standalone"
    assert app["short_name"] == "Skanna" and {i["sizes"] for i in app["icons"]} == {"192x192", "512x512"}
    assert http("GET", "/upload/app.webmanifest", key=None, headers=session("beta"))[2] != json.dumps(app).encode()


def test_the_bin_shows_on_the_page_and_the_person_can_take_a_file_back():
    from conftest import ok
    cookie = session()
    FAKE.answer = {"text": "EXEMPEL\nTOTALT 55,00", "date": "2026-06-01", "total": 55.0, "merchant": "Exempel Korg", "legible": True}
    out = json.loads(person_upload("korg.jpg", jpeg("for the bin"), cookie=cookie)[2])
    settle()
    doc, up = out["documents"][0], out["upload"]
    files = listing(cookie)["counts"]["files"]
    ok("remove_document", id=doc, reason="dubblett")
    data = listing(cookie)
    row = next(r for r in data["rows"] if r["doc"] == doc)
    assert row["state"] == "binned" and row["bin"]["reason"] == "dubblett" and row["bin"]["was"] == "read" and row["merchant"] == "Exempel Korg"
    assert data["counts"]["files"] == files - 1 and data["counts"]["in_bin"] >= 1
    assert http("POST", f"/upload/restore?id={up}", key=None, headers=cookie)[0] == 403  # not without the page's header
    assert http("POST", f"/upload/restore?id={up}", key=None, headers={**session("beta"), "X-Scan": "1"})[0] == 404  # another box
    assert http("POST", f"/upload/restore?id={up}", key=None, headers={**cookie, "X-Scan": "1"})[0] == 200
    row = next(r for r in listing(cookie)["rows"] if r["doc"] == doc)
    assert row["state"] == "read" and "bin" not in row
    body = http("GET", "/upload", key=None, headers=cookie)[2].decode()
    assert "Papperskorgen" in body


def test_a_box_from_before_the_bin_gets_its_columns():
    import sqlite3
    old = os.path.join(store.DATA, "boxes", "fromolden")
    os.makedirs(old)
    db = sqlite3.connect(os.path.join(old, "index.sqlite"))
    db.executescript("""CREATE TABLE uploads(id INTEGER PRIMARY KEY AUTOINCREMENT, sha TEXT NOT NULL, name TEXT NOT NULL, bytes INTEGER NOT NULL,
      mime TEXT NOT NULL, ext TEXT NOT NULL, type TEXT NOT NULL, by TEXT NOT NULL, uploaded_at TEXT NOT NULL,
      duplicate_of INTEGER, removed_at TEXT, removed_by TEXT, pages INTEGER NOT NULL DEFAULT 1, taken_at TEXT);
    CREATE TABLE docs(id INTEGER PRIMARY KEY AUTOINCREMENT, upload_id INTEGER NOT NULL, page INTEGER NOT NULL,
      state TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, error TEXT, text_layer TEXT, text TEXT, reader TEXT, read_at TEXT,
      date TEXT, total REAL, currency TEXT, merchant TEXT, card_last4 TEXT, kind TEXT, fields TEXT,
      label TEXT, ref TEXT, note TEXT, labelled_by TEXT, labelled_at TEXT);
    INSERT INTO uploads(sha,name,bytes,mime,ext,type,by,uploaded_at) VALUES ('ab','a.jpg',1,'image/jpeg','jpg','image','person','2026-01-01T00:00:00Z');
    INSERT INTO docs(upload_id,page,state) VALUES (1,1,'read');""")
    db.close()
    b = store.Box("fromolden")
    assert b.bin(1, "agent:x", "old") == [1] and b.counts()["in_bin"] == 1 and b.restore(1, "person") == [1]
    assert b.counts()["read"] == 1


def test_a_person_and_an_agent_write_on_the_same_line_of_a_receipt():
    from conftest import ok
    cookie = session()
    FAKE.answer = {"text": "EXEMPEL\nTOTALT 701,00", "date": "2026-12-04", "total": 701.0, "merchant": "Exempel Möbler", "legible": True}
    out = json.loads(person_upload("blandat.jpg", jpeg("mixed purchase"), cookie=cookie)[2])
    settle()
    doc, up = out["documents"][0], out["upload"]
    page = {**cookie, "X-Scan": "1"}
    said = "Godiset är privat, resten kontor".encode()
    assert http("POST", f"/upload/comment?id={doc}", raw=said, key=None, headers=cookie)[0] == 403
    assert http("POST", f"/upload/comment?id={doc}", raw=said, key=None, headers={**session("beta"), "X-Scan": "1"})[0] == 404
    assert http("POST", f"/upload/comment?id={doc}", raw=b"x" * 5000, key=None, headers=page)[0] == 413
    status, _, body = http("POST", f"/upload/comment?id={doc}", raw=said, key=None, headers=page)
    assert status == 200 and json.loads(body)["comment"] == "Godiset är privat, resten kontor"
    assert next(r for r in listing(cookie)["rows"] if r["doc"] == doc)["comment"] == "Godiset är privat, resten kontor"
    found = json.loads(http("GET", "/upload/list?q=godiset", key=None, headers=cookie)[2])["rows"]
    assert [r["doc"] for r in found] == [doc]  # the page's search reads the comment too
    r = ok("read_document", id=doc)  # the agent sees it, and who wrote it
    assert (r["comment"], r["comment_by"]) == ("Godiset är privat, resten kontor", "person")
    ok("comment_document", id=doc, comment="58 kr privat, 643 kr kontor. Stämmer det?")
    seen = json.loads(http("GET", f"/upload/doc/{doc}", key=None, headers=cookie)[2])
    assert seen["comment"].startswith("58 kr privat") and seen["comment_by"] == "agent:hermes"
    # taken back by the person: the comment and everything that was written about the file go with it
    assert http("POST", f"/upload/remove?id={up}", key=None, headers=page)[0] == 200
    b = store.box("alfa")
    assert b.one("SELECT comment FROM docs WHERE id=?", (doc,))["comment"] is None
    assert all(h["data"] is None for h in b.q("SELECT data FROM history WHERE doc_id=?", (doc,)))


def test_a_person_downloads_the_archive_from_the_page_and_undated_files_come_along():
    import io
    import zipfile
    from datetime import datetime, timezone
    cookie = session()
    FAKE.answer = {"text": "EXEMPEL\nsuddig lapp", "date": None, "total": None, "merchant": None, "legible": True}
    out = json.loads(person_upload("Lapp utan datum.jpg", jpeg("no date on this one"), cookie=cookie)[2])
    settle()
    doc, year = out["documents"][0], datetime.now(timezone.utc).strftime("%Y")
    assert isinstance(listing(cookie)["years"], list) and b"arch-year" in http("GET", "/upload", key=None, headers=cookie)[2]
    assert http("GET", f"/upload/archive?year={year}", key=None)[0] == 401
    assert http("GET", "/upload/archive?year=i%20fjol", key=None, headers=cookie)[0] == 400
    assert http("GET", "/upload/archive?year=1991", key=None, headers=cookie)[0] == 404
    status, headers, body = http("GET", f"/upload/archive?year={year}", key=None, headers=cookie)
    assert status == 200 and headers["Content-Type"] == "application/zip"
    assert headers["Content-Disposition"] == f'attachment; filename="agentscan-alfa-{year}.zip"'
    names = zipfile.ZipFile(io.BytesIO(body)).namelist()
    assert f"agentscan-alfa-{year}/undated/{doc:05d}_lapp-utan-datum.jpg" in names  # here by the day it was uploaded
    status, headers, body = http("GET", "/upload/archive", key=None, headers=cookie)  # everything
    assert status == 200 and "agentscan-alfa-all.zip" in headers["Content-Disposition"]
    assert len(zipfile.ZipFile(io.BytesIO(body)).namelist()) > len(names)
    assert http("GET", "/upload/archive", key=None, headers=session("beta"))[0] in (200, 404)  # another box gets its own, never this one
    assert os.listdir(store.box("alfa").tmp) == []


def test_the_front_page_says_what_this_is_and_opens_a_box_from_a_link_a_code_or_the_operator_token():
    status, headers, body = http("GET", "/", key=None)
    page_ = body.decode()
    assert status == 200 and "github.com/magnusfroste/agentscan" in page_ and 'action="/open"' in page_
    assert "form-action 'self'" in headers["Content-Security-Policy"]

    def door(code):
        return http("POST", "/open", raw=f"code={code}".encode(), key=None,
                    headers={"Content-Type": "application/x-www-form-urlencoded"})

    code = server.upload_code("beta")
    for given in (code, f"https://scan.example.org/u/{code}"):
        status, headers, _ = door(given)
        assert status == 303 and headers["Location"] == "/upload" and "scan=" in headers["Set-Cookie"]
    status, _, body = door(OPERATOR)  # two boxes here: the operator gets both links
    assert status == 200 and f"/u/{server.upload_code('alfa')}" in body.decode() and f"/u/{code}" in body.decode()
    status, headers, body = door("not-a-code")
    assert status == 401 and "Set-Cookie" not in headers and "/u/" not in body.decode()
