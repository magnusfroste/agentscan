"""One AgentScan and one fake vision model for the whole test run, both on local ports."""
import io
import json
import os
import socket
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


PORT, VISION_PORT = free_port(), free_port()
KEY, OTHER_KEY, OPERATOR = "k" * 40, "o" * 40, "p" * 40
DATA = tempfile.mkdtemp(prefix="agentscan-test-")
os.environ.update(DATA_DIR=DATA, PORT=str(PORT), PUBLIC_URL=f"http://127.0.0.1:{PORT}",
                  MCP_KEYS=f"hermes:{KEY}:alfa,revisor:{OTHER_KEY}:beta", OPERATOR_TOKEN=OPERATOR, LINK_SECRET="s" * 40,
                  VISION_BASE_URL=f"http://127.0.0.1:{VISION_PORT}/v1", VISION_MODEL="fake-eyes", VISION_API_KEY="vision-key",
                  MAX_FILE_MB="2", PAGE_LANG="sv", OCR="off")  # the built-in reader has its own tests

import reader  # noqa: E402
import server  # noqa: E402
import store  # noqa: E402

RECEIPT = {"text": "EXEMPEL LIVS\nTOTALT 135,00\nKort ****7129", "kind": "receipt", "date": "2026-10-05", "total": 135.0,
           "currency": "SEK", "vat": 7.64, "merchant": "Exempel Livs", "org_number": "556100-0001", "card_last4": "7129",
           "legible": True}


class Fake:
    """Stands in for the vision model: answers what the test put in `answer`, fails `fail` times first."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.answer, self.fail, self.calls = dict(RECEIPT), 0, []


FAKE = Fake()


class Vision(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        parts = body["messages"][1]["content"]
        FAKE.calls.append({"auth": self.headers.get("Authorization"), "model": body["model"],
                           "image": any(p["type"] == "image_url" for p in parts),
                           "text": " ".join(p.get("text", "") for p in parts)})
        if FAKE.fail:
            FAKE.fail -= 1
            self.send_response(500)
            self.end_headers()
            return
        answer = FAKE.answer(parts) if callable(FAKE.answer) else FAKE.answer
        out = json.dumps({"choices": [{"message": {"content": "```json\n" + json.dumps(answer) + "\n```"}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


def _start():
    reader.BACKOFF = 0
    threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", VISION_PORT), Vision).serve_forever, daemon=True).start()
    server.prepare()
    threading.Thread(target=reader.run, args=(lambda m: None,), daemon=True).start()
    threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", PORT), server.Handler).serve_forever, daemon=True).start()
    for _ in range(50):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=1)
            return
        except OSError:
            time.sleep(0.1)


_start()


def http(method, path, body=None, raw=None, key=KEY, headers=None):
    """(status, headers, body bytes); never follows a redirect."""
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=data, method=method, headers={
        **({"Authorization": "Bearer " + key} if key else {}), **(headers or {})})

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=30) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def tool(name, key=KEY, **args):
    """(result, is_error, text) of one tools/call."""
    _, _, body = http("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                       "params": {"name": name, "arguments": args}}, key=key)
    r = json.loads(body)["result"]
    return r.get("structuredContent"), r["isError"], r["content"][0]["text"]


def ok(name, key=KEY, **args):
    result, is_error, text = tool(name, key, **args)
    assert not is_error, text
    return result


def session(slug="alfa"):
    """A person's cookie for a box, as the personal link hands it out."""
    status, headers, _ = http("GET", f"/u/{server.upload_code(slug)}", key=None)
    assert status == 303 and headers["Location"] == "/upload"
    return {"Cookie": headers["Set-Cookie"].split(";")[0]}


def person_upload(name, data, slug="alfa", cookie=None):
    return http("POST", "/upload/file?name=" + urllib.parse.quote(name), raw=data, key=None,
                headers={**(cookie or session(slug)), "X-Scan": "1"})


def settle(slug="alfa", timeout=20):
    """Wait until the reader has nothing queued in the box."""
    end = time.time() + timeout
    while time.time() < end:
        if not store.box(slug).one("SELECT 1 FROM docs WHERE state='queued'"):
            return
        time.sleep(0.05)
    raise AssertionError("the reader did not finish")


def jpeg(text="kvitto", size=(900, 1400), exif_time=None, colour=(250, 250, 245)):
    """A photo of 'a receipt': different text gives different bytes."""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", size, colour)
    ImageDraw.Draw(im).text((40, 40), text, fill=(10, 10, 10))
    buf, extra = io.BytesIO(), {}
    if exif_time:
        exif = Image.Exif()
        exif.get_ifd(0x8769)[0x9003] = exif_time
        extra["exif"] = exif
    im.save(buf, "JPEG", quality=90, **extra)
    return buf.getvalue()


def pdf(pages):
    """A small PDF with one text page per string in pages."""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for text in pages:
        lines = "".join(f"({ln.replace('(', '').replace(')', '')}) Tj 0 -16 Td " for ln in text.split("\n"))
        stream = f"BT /F1 12 Tf 50 780 Td {lines}ET"
        objs.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {len(objs)} 0 R "
                    "/Resources << /Font << /F1 3 0 R >> >> >>")
        kids.append(f"{len(objs)} 0 R")
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    return out + f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()


@pytest.fixture(autouse=True)
def fresh_fake():
    settle("alfa")
    settle("beta")
    FAKE.reset()
    with server._fails_lock:
        server._fails.clear()
    yield


FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
RECEIPT_LINES = ["Exempel Livs Örsundsbro", "Org.nr 556100-0001", "Kvitto 2026-11-14 kl 14:32", "Bensin 95        412,00",
                 "Kaffe             25,00", "Kött & Grönsaker  89,50", "Moms 25%          87,40",
                 "TOTALT           526,50 SEK", "Kort: **** **** **** 7129", "Tack för besöket!"]


def receipt(lines=RECEIPT_LINES, tilt=0, quarter_turns=0):
    """A printed receipt as a photo, in a font that has å, ä and ö; skipped where the font is missing."""
    from PIL import Image, ImageDraw, ImageFont
    if not os.path.exists(FONT):
        pytest.skip("needs fonts-dejavu-core")
    im = Image.new("RGB", (900, 120 + 90 * len(lines)), (250, 250, 245))
    d, f = ImageDraw.Draw(im), ImageFont.truetype(FONT, 30)
    for i, ln in enumerate(lines):
        d.text((50, 60 + i * 90), ln, fill=(25, 25, 25), font=f)
    if tilt:
        im = im.rotate(tilt, expand=True, fillcolor=(120, 110, 100))
    if quarter_turns:
        im = im.rotate(90 * quarter_turns, expand=True)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    return buf.getvalue()
