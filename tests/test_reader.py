"""The built-in reader: OCR on this machine, fields by rules, and a vision model only for what is left unclear."""
import datetime
import hashlib
import io
import json

import pytest

import fields
import ocr
import reader
import store
from conftest import FAKE, http, jpeg, ok, person_upload, receipt, settle

TODAY = datetime.date(2026, 12, 11)


@pytest.fixture
def builtin(monkeypatch):
    """The service as it runs by default: OCR on, no vision model."""
    if not ocr.available():
        pytest.skip("rapidocr is not installed")
    monkeypatch.setattr(reader, "OCR", True)
    monkeypatch.setattr(reader, "BASE", "")


def upload(data, name="kvitto.jpg"):
    doc = json.loads(person_upload(name, data)[2])["documents"][0]
    settle(timeout=120)
    return doc


# --- the rules ------------------------------------------------------------------------------------

def test_a_swedish_receipt():
    f = fields.extract("""Exempel Livs Örsundsbro
Org.nr 556100-0001
Kvitto 2026-11-14 kl 14:32
Bensin 95  412,00
Kött & Grönsaker  89,50
Moms 25%  87,40
TOTALT  526,50 SEK
Kort: **** **** **** 7129""", TODAY)
    assert (f["total"], f["currency"], f["vat"], f["date"]) == (526.5, "SEK", 87.4, "2026-11-14")
    assert (f["merchant"], f["org_number"], f["card_last4"], f["kind"]) == ("Exempel Livs Örsundsbro", "556100-0001", "7129", "receipt")


def test_a_card_slip_with_a_short_date():
    f = fields.extract("""KVITTO
Exempel Bageri AB
Tel: 018-123456
26-10-05 13:22
KÖP  135,00 SEK
Varav moms 12%  14,46
Mastercard ************7129""", TODAY)
    assert (f["total"], f["date"], f["vat"], f["card_last4"], f["merchant"]) == (135.0, "2026-10-05", 14.46, "7129", "Exempel Bageri AB")
    assert f["payment_method"] == "card"
    assert fields.extract("Exempel Loppis\n2026-11-01\nBetalt med Swish\nSumma 80,00", TODAY)["payment_method"] == "swish"
    assert fields.extract("Exempel Kiosk\nTotalt 20,00\nKontant 20,00", TODAY)["payment_method"] == "cash"


def test_an_invoice():
    f = fields.extract("""FAKTURA
Exempel Bygg AB
Fakturanummer: 2026-118
Fakturadatum 2026-09-30   Förfallodatum 2026-10-30
Summa exkl. moms 8 402,05
Moms 25 % 2 100,51
Att betala 10 502,56 kr
Bankgiro 123-4567   OCR 202611800017""", TODAY)
    assert (f["kind"], f["total"], f["vat"], f["date"], f["due_date"]) == ("invoice", 10502.56, 2100.51, "2026-09-30", "2026-10-30")
    assert (f["invoice_number"], f["payment_ref"], f["currency"]) == ("2026-118", "OCR 202611800017, BG 123-4567", "SEK")


def test_an_english_receipt():
    f = fields.extract("""The Example Cafe
Date: 14/11/2026
Subtotal 7.75
VAT 20% 1.55
Total £9.30
Card ending XXXX 4455""", TODAY)
    assert (f["total"], f["currency"], f["vat"], f["date"], f["card_last4"]) == (9.3, "GBP", 1.55, "2026-11-14", "4455")


def test_the_total_is_never_guessed():
    f = fields.extract("Parkering Exempel\n2026-11-02 08:15\nZon 3  45,00\nTack och välkommen åter", TODAY)
    assert f["total"] is None and f["date"] == "2026-11-02" and "total" in f["note"]
    f = fields.extract("Exempel Livs\nTotalt 200,00\nKontant mottaget 500,00\nTillbaka 300,00\nMoms 12% 10,71\nMoms 25% 20,00", TODAY)
    assert f["total"] == 200.0 and f["vat"] == 30.71  # not the cash handed over; two VAT rates add up
    f = fields.extract("Exempel AB\nNetto  Moms  Brutto\n349,60  87,40  437,00\nSumma 437,00", TODAY)
    assert f["total"] == 437.0 and f["vat"] == 87.4  # net + VAT = gross = the total: the sums say which is which
    f = fields.extract("Exempel AB\nMoms  Netto  Brutto\n87,40  300,00  437,00\nSumma 437,00", TODAY)
    assert f["vat"] is None  # three amounts that do not add up: which one is the VAT is not guessed
    assert fields.extract("Exempel\nDatum 2031-01-01\nTotalt 10,00", TODAY)["date"] is None  # not a day that has not been


def test_vat_in_a_table_is_found_by_the_sums_not_the_heading():
    slip = """EXEMPEL SPORT
Storgatan 40 Tel: 08-123 456 78
112 33 Exempelstad Momsnr: 556100-0001
Kvitto 99722 2026-10-20 19:07
Skor A  1 000.00
Rabatt: SEK 999.00 (50% av 1 999.00)
Skor B  1 049.50
Totalt (2 Artiklar)  2049.50
Kort:  2 049.50
MASTERCARD Contactless
***********7947-0
KÖP  SEK  2049,50
Underlag  Moins  Summa
1639.60  409.90(25%)  2049.50"""
    f = fields.extract(slip, TODAY)  # as the OCR gave it from a real receipt: "Moms" read as "Moins"
    assert (f["total"], f["vat"], f["date"], f["card_last4"]) == (2049.5, 409.9, "2026-10-20", "7947")
    assert (f["merchant"], f["org_number"], f["payment_method"]) == ("EXEMPEL SPORT", "556100-0001", "card")
    two = fields.extract("Exempel Livs\nTotalt 300,00\n12%  89,29  10,71  100,00\n25%  160,00  40,00  200,00", TODAY)
    assert two["vat"] == 50.71  # one row per rate
    assert fields.extract(slip.replace("409.90(25%)", "409.9025%"), TODAY)["vat"] == 409.9  # amount and rate run together
    assert fields.extract("Exempel\nTotalt 500,00\n1639.60  409.90  2049.50", TODAY)["vat"] is None  # not this page's total


# --- the eyes -------------------------------------------------------------------------------------

def test_a_photographed_receipt_is_read_with_its_swedish_letters(builtin):
    doc = upload(receipt())
    r = ok("read_document", id=doc)
    assert r["state"] == "read" and r["read_by"].startswith("rapidocr")
    assert (r["total"], r["date"], r["card_last4"], r["vat"], r["currency"]) == (526.5, "2026-11-14", "7129", 87.4, "SEK")
    assert r["merchant"] == "Exempel Livs Örsundsbro" and "Kött & Grönsaker" in r["text"] and not FAKE.calls
    assert r["payment_method"] == "card" and r["confidence"] > 0.9
    hit = ok("search_documents", total=526.5, date="2026-11-15", days=2)["documents"][0]
    assert hit["id"] == doc and hit["vat"] == 87.4 and hit["source"] == "person"
    found = ok("search_documents", text="grönsaker")["documents"][0]
    assert "Kött & Grönsaker" in found["snippet"] and len(found["snippet"]) < 220
    listed = ok("list_documents", merchant="örsundsbro", total_min=500, total_max=600, date_from="2026-11-01")["documents"]
    assert doc in [d["id"] for d in listed]
    status = ok("status")
    assert {"merchant": "Exempel Livs Örsundsbro", "documents": 1, "total": 526.5} in status["merchants"]


def test_a_photo_taken_askew_still_gets_its_lines_right(builtin):
    r = ok("read_document", id=upload(receipt(tilt=4)))
    assert r["total"] == 526.5 and r["vat"] == 87.4
    assert any(ln.startswith("Bensin 95") and ln.endswith("412,00") for ln in r["text"].splitlines())  # price after article


def test_a_photo_lying_on_its_side_is_read_and_its_picture_set_upright(builtin):
    from PIL import Image
    data = receipt(quarter_turns=1)
    doc = upload(data)
    r = ok("read_document", id=doc)
    assert r["state"] == "read" and r["total"] == 526.5
    b = store.box("alfa")
    sha = hashlib.sha256(data).hexdigest()
    with Image.open(b.page_path(sha, 1)) as im:
        assert im.height > im.width  # the page's picture stands up
    with Image.open(io.BytesIO(open(b.original(sha, "jpg"), "rb").read())) as im:
        assert im.width > im.height  # the original lies as it was taken


def test_a_picture_with_nothing_to_read_is_said_to_be_unreadable(builtin):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (800, 1000), (200, 195, 190)).save(buf, "JPEG")
    r = ok("read_document", id=upload(buf.getvalue(), "blank.jpg"))
    assert r["state"] == "unreadable" and "total" not in r


def test_read_but_no_total_is_listed_for_the_agent(builtin):
    doc = upload(receipt(["Parkering Exempel", "2026-11-02 08:15", "Zon 3", "Tack och välkommen åter"]), "p.jpg")
    assert ok("read_document", id=doc)["state"] == "read"
    assert doc in [d["id"] for d in ok("list_documents", without_total=True)["documents"]]
    assert ok("status")["without_total"] >= 1
    assert ok("reread", id=doc)["queued"] == 1  # the built-in reader can be run again
    settle(timeout=120)
    assert "built-in OCR" in ok("status")["reader"]


# --- a vision model for what is left unclear --------------------------------------------------------

@pytest.fixture
def both(monkeypatch):
    if not ocr.available():
        pytest.skip("rapidocr is not installed")
    monkeypatch.setattr(reader, "OCR", True)


def test_the_model_is_not_asked_about_a_page_the_ocr_read(both):
    r = ok("read_document", id=upload(receipt(["Exempel Kiosk", "2026-11-03", "Totalt 42,00 kr"]), "k.jpg"))
    assert r["total"] == 42.0 and r["read_by"].startswith("rapidocr") and not FAKE.calls


def test_the_model_is_asked_about_a_page_the_ocr_left_unclear(both):
    FAKE.answer = {"text": "Parkering", "date": "2026-11-02", "total": 45.0, "currency": "SEK", "merchant": "Parkering Exempel", "legible": True}
    r = ok("read_document", id=upload(receipt(["Parkering Exempel", "2026-11-02 08:15", "Zon 3   45,00"]), "p2.jpg"))
    assert r["total"] == 45.0 and r["read_by"] == "fake-eyes" and len(FAKE.calls) == 1 and FAKE.calls[0]["image"]


def test_when_the_model_fails_the_ocr_reading_stands(both):
    FAKE.fail = 5
    r = ok("read_document", id=upload(receipt(["Parkering Exempel Norr", "2026-11-04 08:15", "Zon 4   45,00"]), "p3.jpg"))
    assert r["state"] == "read" and r["date"] == "2026-11-04" and "total" not in r and r["read_by"].startswith("rapidocr")


def test_the_address_alone_says_where_the_door_is_and_nothing_else():
    status, _, body = http("GET", "/", key=None)
    assert status == 200 and "personliga länk" in body.decode() and "alfa" not in body.decode()


def test_vat_is_given_per_rate_when_the_rows_fit_their_rate_and_the_total():
    # two tables as the OCR gave them from real receipts, names changed
    grocery = """Exempel Livs
Datum:  2026-12-04 14:36:27
DRYCK  75,52
PANT BURK 1X2KR  8,00
TVÅL  20,95
ATT BETALA ( 9 ARTIKLAR )  78,95
KORTKÖP  78,95
************2601
Moms  Belopp  Ntto  Brutto
6%  3,28  54.72  58,00
25%  4,19  13,76  20,95"""
    f = fields.extract(grocery, TODAY)  # 13,76 is the reader's slip for 16,76: VAT and gross fit 25 %, so the net is worked out
    assert (f["total"], f["vat"]) == (78.95, 7.47)
    assert f["vat_rates"] == [{"rate": 25, "net": 16.76, "vat": 4.19, "gross": 20.95},
                              {"rate": 6, "net": 54.72, "vat": 3.28, "gross": 58.0}]
    furniture = """Exempel Möbler
Rabatt 25% på lampor  10,00  40,00
Total  701,00
EFT VISA  701,00 SEK
04/12/2026  13:54:40
Moms:
KOD  KURS  NETTO  MOMS
0  25,0 %  520,80  130,20
2  6,0%  47,17  2,83"""
    f = fields.extract(furniture, TODAY)  # net and VAT only, with a code column; the discount line is not a VAT row
    assert (f["total"], f["vat"]) == (701.0, 133.03)
    assert f["vat_rates"] == [{"rate": 25, "net": 520.8, "vat": 130.2, "gross": 651.0},
                              {"rate": 6, "net": 47.17, "vat": 2.83, "gross": 50.0}]
    # one line per rate with only the VAT: the rates are said, net and gross are not
    f = fields.extract("Exempel Livs\nTotalt 200,00\nMoms 12% 10,71\nMoms 25% 20,00", TODAY)
    assert f["vat"] == 30.71 and [(r["rate"], r["vat"], r["net"]) for r in f["vat_rates"]] == [(25, 20.0, None), (12, 10.71, None)]
    f = fields.extract("Exempel Bygg AB\nFaktura\nMoms 25 % 2 100,51\nAtt betala 10 502,56 kr", TODAY)
    assert f["vat_rates"] == [{"rate": 25, "net": 8402.05, "vat": 2100.51, "gross": 10502.56}]  # one such line: the total is its gross
    # one rate on the whole page: found from the VAT and the total alone
    f = fields.extract("Exempel AB\nNetto  Moms  Brutto\n349,60  87,40  437,00\nSumma 437,00", TODAY)
    assert f["vat_rates"] == [{"rate": 25, "net": 349.6, "vat": 87.4, "gross": 437.0}]
    # rows that do not reach the page's total are not believed, and nothing is made up in their place
    f = fields.extract("Exempel\nTotalt 500,00\n25%  80,00  20,00  100,00", TODAY)
    assert f["vat"] is None and f["vat_rates"] is None
    f = fields.extract("Exempel Livs\nTotalt 100,00\nVarav moms 9,00", TODAY)  # a VAT that fits no rate keeps its sum only
    assert f["vat"] == 9.0 and f["vat_rates"] is None
    # cash, rounded to a whole krona
    f = fields.extract("Exempel Kiosk\nAtt betala 100,00\nÖresavrundning -0,30\n12%  89,55  10,75  100,30", TODAY)
    assert f["vat"] == 10.75 and f["vat_rates"][0]["rate"] == 12


def test_an_agent_can_correct_the_vat_rows_and_the_sum_follows():
    import store
    f = store.normalise({"total": 701, "vat_rates": [{"rate": "25", "net": "520,80", "vat": 130.2}, {"rate": 6, "vat": 2.83}, "x", {"rate": 300, "vat": 1}]})
    assert f["vat"] == 133.03 and f["vat_rates"] == [{"rate": 25, "net": 520.8, "vat": 130.2, "gross": None},
                                                     {"rate": 6, "net": None, "vat": 2.83, "gross": None}]
    assert store.normalise({"total": 10, "vat": 2})["vat_rates"] is None


def test_a_name_read_a_letter_off_from_a_logo_takes_its_spelling_from_the_pages_web_address():
    slip = "Exmpel\nSTORTORGET\nwww.exempel.se\nTel.nr: 010-123 45 67\nDatum: 2026-12-04 14:36\nATT BETALA  78,95"
    assert fields.extract(slip, TODAY)["merchant"] == "exempel"
    assert fields.extract(slip.replace("Exmpel", "Cxempel"), TODAY)["merchant"] == "exempel"
    assert fields.extract(slip.replace("Exmpel", "exempel"), TODAY)["merchant"] == "exempel"  # already right: left as it is
    assert fields.extract(slip.replace("Exmpel", "Butiken"), TODAY)["merchant"] == "Butiken"  # another name: the address is not it
    assert fields.extract(slip.replace("Exmpel", "Exmpel Livs"), TODAY)["merchant"] == "Exmpel Livs"  # more than one word: untouched
    assert fields.extract("Abcd\nwww.abxy.se\nATT BETALA 10,00", TODAY)["merchant"] == "Abcd"  # two letters off a short name: too far
