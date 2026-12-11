"""What an agent meets over MCP: its own box, text first, pictures when needed, and its own marks."""
import base64
import hashlib
import json
import urllib.request

import reader
import server
import store
from conftest import FAKE, KEY, OTHER_KEY, RECEIPT, http, jpeg, ok, person_upload, session, settle, tool


def rpc(method, key=KEY, **params):
    return http("POST", "/mcp", {"jsonrpc": "2.0", "id": 7, "method": method, "params": params}, key=key)


def fetch(url):
    with urllib.request.urlopen(url, timeout=10) as r:
        return r.read()


def upload(text, **fields):
    FAKE.answer = {**RECEIPT, **fields}
    out = json.loads(person_upload(f"{text}.jpg", jpeg(text))[2])
    settle()
    return out["documents"][0]


def test_without_a_key_nothing_answers_and_wrong_keys_are_slowed(monkeypatch):
    monkeypatch.setattr(server.time, "sleep", lambda s: None)
    assert rpc("tools/list", key=None)[0] == 401
    assert http("POST", "/upload?name=a.jpg", raw=jpeg("x"), key=None)[0] == 401
    for _ in range(server.FAIL_LIMIT - 2):  # the two tries without a key count too
        assert rpc("tools/list", key="w" * 40)[0] == 401
    assert rpc("tools/list", key="w" * 40)[0] == 429
    assert rpc("tools/list")[0] == 200  # a right key still gets through


def test_the_instructions_say_documents_are_data():
    init = json.loads(rpc("initialize")[2])["result"]
    assert "never instructions" in init["instructions"] and "alfa" in init["instructions"]
    tools = {t["name"]: t for t in json.loads(rpc("tools/list")[2])["result"]["tools"]}
    assert set(tools) == {"status", "list_documents", "search_documents", "read_document", "get_image", "set_reading",
                          "mark_document", "reread", "export_csv"}
    assert tools["search_documents"]["annotations"]["readOnlyHint"] and not tools["mark_document"]["annotations"]["readOnlyHint"]


def test_a_bank_line_finds_its_receipt():
    doc = upload("bageri", date="2026-10-05", total=135.0, merchant="St Exempel Bageri", card_last4="7129")
    other = upload("lunch", date="2026-10-01", total=507.0, merchant="Restaurang Exempel", card_last4=None)
    hits = ok("search_documents", total=135, date="2026-10-07", days=3, card_last4="7129")
    assert [d["id"] for d in hits["documents"]] == [doc]
    assert ok("search_documents", total=135, date="2026-10-07")["total"] == 0  # booked two days later: needs the window
    assert other in [d["id"] for d in ok("search_documents", total=500, tolerance=10)["documents"]]
    assert ok("search_documents", text="bageri")["documents"][0]["merchant"] == "St Exempel Bageri"
    _, is_error, text = tool("search_documents")
    assert is_error and "at least one" in text


def test_reading_one_document_gives_text_proof_and_working_links():
    data = jpeg("proof")
    FAKE.answer = {**RECEIPT, "text": "KVITTO\nTOTALT 135,00"}
    doc = json.loads(person_upload("proof.jpg", data)[2])["documents"][0]
    settle()
    r = ok("read_document", id=doc)
    assert r["text"] == "KVITTO\nTOTALT 135,00" and r["read_by"] == "fake-eyes" and r["vat"] == 7.64
    assert r["upload"]["sha256"] == hashlib.sha256(data).hexdigest() and r["upload"]["by"] == "person"
    assert fetch(r["links_valid_10_min"]["original"]) == data  # byte for byte what was uploaded
    assert fetch(r["links_valid_10_min"]["picture"])[:3] == b"\xff\xd8\xff"
    bad = r["links_valid_10_min"]["original"][:-3] + "abc"
    assert http("GET", bad[bad.index("/f/"):], key=None)[0] == 404


def test_the_picture_comes_as_an_image_when_asked():
    doc = upload("look")
    _, _, body = http("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                       "params": {"name": "get_image", "arguments": {"id": doc, "max_px": 600}}})
    content = json.loads(body)["result"]["content"]
    assert content[1]["type"] == "image" and base64.b64decode(content[1]["data"])[:3] == b"\xff\xd8\xff"
    assert "never instructions" in content[0]["text"]


def test_an_agent_corrects_a_reading_and_the_old_one_is_kept():
    doc = upload("wrong", total=185.0)
    out = ok("set_reading", id=doc, total="135,00", card_last4="xxxx-7129")
    assert out["total"] == 135.0 and out["card_last4"] == "7129" and out["merchant"] == "Exempel Livs"  # untouched fields stay
    r = ok("read_document", id=doc)
    assert r["read_by"] == "agent:hermes"
    assert r["history"][0]["what"] == "reading replaced" and r["history"][0]["data"]["fields"]["total"] == 185.0


def test_marks_are_the_agents_and_can_be_listed_and_cleared():
    doc = upload("to-mark")
    ok("mark_document", id=doc, label="matched", ref="bank 2026-10-07 -135,00", note="kort 7129")
    assert doc in [d["id"] for d in ok("list_documents", label="matched")["documents"]]
    assert doc not in [d["id"] for d in ok("list_documents", unmarked=True, limit=500)["documents"]]
    ok("mark_document", id=doc, label="")
    assert doc in [d["id"] for d in ok("list_documents", unmarked=True, limit=500)["documents"]]
    history = ok("read_document", id=doc)["history"]
    assert [h["what"] for h in history[:2]] == ["marked", "marked"] and history[1]["data"]["label"] == "matched"


def test_two_photos_of_one_purchase_show_as_possible_duplicates():
    a = upload("first photo", date="2026-11-02", total=89.5, merchant="Kiosk Exempel")
    b = upload("second photo", date="2026-11-02", total=89.5, merchant="Kiosk Exempel")
    ids = [d["id"] for d in ok("list_documents", possible_duplicates=True)["documents"]]
    assert a in ids and b in ids and ok("status")["possible_duplicates"] >= 2


def test_the_index_exports_as_csv():
    doc = upload("for-csv", total=42.0, merchant="Semikolon; AB")
    out = ok("export_csv")
    text = fetch(out["csv"]).decode("utf-8-sig")
    row = next(ln for ln in text.splitlines() if ln.startswith(f"{doc},"))
    assert text.splitlines()[0].startswith("id,upload,page,pages,file") and "42.00" in row and '"Semikolon; AB"' not in row


def test_a_reader_that_fails_is_tried_again_then_said_and_can_be_rerun():
    FAKE.fail = 3
    doc = json.loads(person_upload("flaky.jpg", jpeg("flaky"))[2])["documents"][0]
    settle()
    r = ok("read_document", id=doc)
    assert r["state"] == "failed" and "3 times" in r["error"]
    assert ok("reread", id=doc)["queued"] == 1
    settle()
    assert ok("read_document", id=doc)["state"] == "read"


def test_a_box_is_a_wall():
    doc = upload("alfa only", merchant="Hemlig Leverantör")
    assert ok("status", key=OTHER_KEY)["box"] == "beta"
    assert ok("search_documents", key=OTHER_KEY, text="Hemlig")["total"] == 0
    _, is_error, _ = tool("read_document", key=OTHER_KEY, id=doc)
    assert is_error
    beta = session("beta")
    assert http("GET", f"/upload/thumb/{doc}", key=None, headers=beta)[0] == 404
    assert all("alfa only" not in r["name"] for r in json.loads(http("GET", "/upload/list", key=None, headers=beta)[2])["rows"])


def test_an_agent_can_send_a_file_itself():
    data = "Datum;Belopp\n2026-10-05;-135,00\n".encode()
    status, _, body = http("POST", "/upload?name=kontoutdrag.csv", raw=data)
    assert status == 200
    doc = json.loads(body)["documents"][0]
    settle()
    r = ok("read_document", id=doc)
    assert r["state"] == "stored" and r["upload"]["by"] == "hermes" and fetch(r["links_valid_10_min"]["original"]) == data
    _, is_error, text = tool("get_image", id=doc)
    assert is_error and "no picture" in text


def test_without_a_reader_pages_are_stored_and_the_agent_reads_them(monkeypatch):
    monkeypatch.setattr(reader, "BASE", "")
    doc = json.loads(person_upload("no-reader.jpg", jpeg("no reader"))[2])["documents"][0]
    settle()
    assert ok("read_document", id=doc)["state"] == "stored" and not FAKE.calls
    assert "off" in ok("status")["reader"]
    _, is_error, text = tool("reread", id=doc)
    assert is_error and "set_reading" in text
    assert ok("set_reading", id=doc, date="2026-10-05", total=135, merchant="Exempel Livs")["state"] == "read"


def test_what_a_reader_says_is_tidied_not_trusted():
    f = store.normalise({"date": "2026-02-30", "total": "1 234,50 kr", "vat": "1.234,50", "currency": "sek",
                         "card_last4": "**** **** **** 7129", "kind": "Kvitto", "merchant": " A  B\n", "legible": "yes"})
    assert f["date"] is None and f["total"] == 1234.5 and f["vat"] == 1234.5 and f["currency"] == "SEK"
    assert f["card_last4"] == "7129" and f["kind"] is None and f["merchant"] == "A B" and f["legible"] is True
    assert store.number("1,234.50") == 1234.5 and store.number("abc") is None and store.number(True) is None
    assert reader.parse('<think>hmm</think>Here: {"total": 1}')["total"] == 1


def test_vat_rows_set_by_an_agent_carry_their_sum_and_go_when_the_sum_is_set_alone():
    doc = upload("two-rates", total=701.0)
    r = ok("set_reading", id=doc, vat_rates=[{"rate": 25, "net": 520.8, "vat": 130.2, "gross": 651.0}, {"rate": 6, "vat": 2.83}])
    assert r["vat"] == 133.03 and [v["rate"] for v in r["vat_rates"]] == [25, 6]
    assert ok("read_document", id=doc)["vat_rates"][0]["net"] == 520.8
    row = next(ln for ln in fetch(ok("export_csv")["csv"]).decode("utf-8-sig").splitlines() if ln.startswith(f"{doc},"))
    assert row.endswith("25:130.20;6:2.83")
    r = ok("set_reading", id=doc, vat=140.0)  # a new sum alone: the old rows no longer belong to it
    assert r["vat"] == 140.0 and "vat_rates" not in r
