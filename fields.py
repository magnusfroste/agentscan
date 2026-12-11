"""The fields of a receipt or an invoice, found in the page's text by rules.

This is what the built-in reader uses after OCR, and what a PDF's text layer goes through. It
knows Swedish and English wording. It never guesses: a total is only taken from a line that says
it is the total, and a field it cannot find stays empty for the agent (or a vision model) to fill.
"""
import itertools
import re
from datetime import date, timedelta

MONTHS = {"jan": 1, "januari": 1, "january": 1, "feb": 2, "februari": 2, "february": 2, "mar": 3, "mars": 3,
          "march": 3, "apr": 4, "april": 4, "maj": 5, "may": 5, "jun": 6, "juni": 6, "june": 6, "jul": 7,
          "juli": 7, "july": 7, "aug": 8, "augusti": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
          "okt": 10, "oct": 10, "oktober": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12}
MONTH = "|".join(sorted(MONTHS, key=len, reverse=True))

# 135,00  1 234,50  1.234,50  1,234.50  -89.90  (two decimals; not a percentage)
AMOUNT = re.compile(r"(?<![\d.,])[-−]?\s?(?:\d{1,3}(?:[  .,]\d{3})+|\d+)[.,]\d{2}(?![\d])(?!\s?%)")
WHOLE = re.compile(r"(?<![\d.,])[-−]?\s?(\d{1,3}(?: \d{3})+|\d+)\s?(?:kr\b|sek\b|:-)", re.I)

PAY = re.compile(r"att\s*betala|att\s*erl[aä]gga|to\s*pay|amount\s*due|total\s*due|balance\s*due|grand\s*total", re.I)
TOTAL = re.compile(r"\btotal(?:t|belopp|summa)?\b|\bsumma\b|\bbelopp\b|\bk[oö]p\b|\bkortk[oö]p\b|\bdebiterat\b"
                   r"|\bamount\b|\bbetalt\b|\bbetalat\b|\bpaid\b", re.I)
NOT_TOTAL = re.compile(r"netto|exkl|excl|sub\s*-?total|delsumma|rabatt|discount|avrundning|rounding|tillbaka|v[aä]xel"
                       r"|\bchange\b|mottaget|received|po[aä]ng|bonus|saldo|limit|kredit(?!faktura|nota)", re.I)
VAT = re.compile(r"moms|\bvat\b|\bmva\b", re.I)
INCL = re.compile(r"inkl|incl", re.I)
VAT_ID = re.compile(r"momsreg|vat\s*(?:no|nr|number|reg|id)|\bse\s?\d{10}01\b|org", re.I)
PERCENT = re.compile(r"\d+(?:[.,]\d+)?\s?%")
RATE = re.compile(r"(?<![\d.,])(\d{1,2})(?:[.,](\d{1,2}))?\s?%")
ROUNDED = re.compile(r"avrundning|öresutj|rounding", re.I)
GLUED = re.compile(r"(\d[.,]\d{2})\(?(\d{1,2}\s?%)")  # "409.90 (25%)" read as "409.9025%"
DUE = re.compile(r"f[oö]rfall|due\s*date|\bdue\b|betalas\s*senast|oss\s*tillhanda|senast\s*betal", re.I)
DATED = re.compile(r"datum|\bdate\b", re.I)
GENERIC = re.compile(r"^(?:kvitto|kassakvitto|s[aä]ljkvitto|kortkvitto|receipt|faktura|invoice|kreditfaktura|kopia|copy"
                     r"|kundens\s*ex\w*|orderbekr[aä]ftelse|kontoutdrag|statement|v[aä]lkommen\b.*|tack\b.*|thank\b.*|original)\W*$", re.I)
NOT_NAME = re.compile(r"^(?:org|tel|tfn|telefon|phone|www|http|e-?post|email|moms|vat|datum|date|kassa|kass[oö]r|butik\s*nr)\b", re.I)


def amount(text):
    """A money amount as a number, or None."""
    s = re.sub(r"[^\d,.\-]", "", str(text).replace("−", "-"))
    if "," in s and "." in s:  # the last one is the decimal sign
        s = s.replace("." if s.rfind(",") > s.rfind(".") else ",", "")
    elif s.count(",") > 1 or s.count(".") > 1:
        sign = "," if "," in s else "."
        s = s.replace(sign, "", s.count(sign) - 1)
    s = s.replace(",", ".")
    try:
        return round(float(s), 2)
    except ValueError:
        return None


def amounts(text):
    return [a for a in (amount(m.group()) for m in AMOUNT.finditer(text)) if a is not None]


def day(y, m, d, latest):
    """ÅÅÅÅ-MM-DD if it is a real day in a sensible span, else None."""
    try:
        found = date(int(y), int(m), int(d))
    except ValueError:
        return None
    return found.isoformat() if date(2000, 1, 1) <= found <= latest else None


def dates(line, latest, compact=False):
    """Every date written on a line, in the order they stand."""
    found = []

    def add(pos, value):
        if value:
            found.append((pos, value))

    for m in re.finditer(r"(?<!\d)(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)", line):
        add(m.start(), day(m[1], m[2], m[3], latest))
    for m in re.finditer(r"(?<!\d)(\d{1,2})[-/.](\d{1,2})[-/.](20\d{2})(?!\d)", line):
        d, mo = (m[2], m[1]) if int(m[2]) > 12 >= int(m[1]) else (m[1], m[2])  # 11/14/2026 is the 14th
        add(m.start(), day(m[3], mo, d, latest))
    for m in re.finditer(rf"(?<!\d)(\d{{1,2}})\.?\s*({MONTH})\.?\s*(20\d{{2}})(?!\d)", line, re.I):
        add(m.start(), day(m[3], MONTHS[m[2].lower()], m[1], latest))
    for m in re.finditer(rf"\b({MONTH})\.?\s*(\d{{1,2}}),?\s*(20\d{{2}})(?!\d)", line, re.I):
        add(m.start(), day(m[3], MONTHS[m[1].lower()], m[2], latest))
    for m in re.finditer(r"(?<![\d\-/.])(\d{2})[-/.](\d{2})[-/.](\d{2})(?![\d\-/.])", line):  # 26-11-14, else 14-11-26
        add(m.start(), day("20" + m[1], m[2], m[3], latest) or day("20" + m[3], m[2], m[1], latest))
    if compact:
        for m in re.finditer(r"(?<!\d)(20\d{2})(\d{2})(\d{2})(?!\d)", line):
            add(m.start(), day(m[1], m[2], m[3], latest))
    return [v for _, v in sorted(found)]


def find_total(lines):
    """(total, the line it stood on) from a line that says it is the total, else (None, None)."""
    best = {}
    for i, line in enumerate(lines):
        for rank, word in ((1, PAY), (2, TOTAL)):
            m = word.search(line)
            if not m or NOT_TOTAL.search(line) or (VAT.search(line) and not INCL.search(line)):
                continue
            rest = line[m.end():]
            found = amounts(rest) or amounts(line)
            if not found:
                w = WHOLE.search(rest)
                if w:
                    found = [float(w.group(1).replace(" ", "")) * (-1 if w.group().lstrip()[:1] in "-−" else 1)]
            if not found and i + 1 < len(lines):  # the amount alone on the next line
                nxt = lines[i + 1]
                if AMOUNT.search(nxt) and not re.search(r"[A-Za-zÅÄÖåäö]{4,}", AMOUNT.sub("", nxt)):
                    found = amounts(nxt)
            if found:
                best.setdefault(rank, []).append((found[-1], i))
            break
    if 1 in best:
        return best[1][0]
    if 2 in best:
        return max(best[2], key=lambda c: abs(c[0]))
    return None, None


def vat_by_sum(lines, total):
    """VAT from a table row of three amounts where two add up to the third (net, VAT, gross), when
    those gross amounts add up to the page's total. The sums say which is which, so a heading the
    reader got wrong, or none at all, does not matter."""
    vats, gross = [], []
    for line in lines:
        found = amounts(PERCENT.sub(" ", GLUED.sub(r"\1 \2", line)))
        if len(found) != 3:
            continue
        small, net, top = sorted(found)
        if abs(small + net - top) <= 0.02 and net > 0 and 0.02 <= small / net <= 0.30:
            vats.append(small)
            gross.append(top)
    if total is not None and vats and abs(sum(gross) - total) <= 0.05:
        return round(sum(vats), 2)
    return None


def vat_rows(lines, total):
    """VAT per rate, from the rows of a VAT table: [{"rate", "net", "vat", "gross"}], or None.

    A row is a line with one rate and its amounts. The rate says which amount is which: two of
    them must fit it (VAT = net x rate, or gross = net + VAT at that rate), and the third is then
    worked out, so one amount the reader got wrong does not spoil the row. The rows are believed
    only when their gross amounts add up to the page's total. A line that only gives a rate and
    its VAT ("Moms 25% 20,00") counts too; its net and gross are then not said."""
    if total is None:
        return None
    by_rate = {}
    for raw in lines:
        line = GLUED.sub(r"\1 \2", raw)
        rates = RATE.findall(line)
        if len(rates) != 1:
            continue
        rate = float(f"{rates[0][0]}.{rates[0][1] or 0}")
        if rate > 30:
            continue  # a discount, not a VAT rate
        k = rate / 100
        found = sorted({a for a in amounts(PERCENT.sub(" ", line)) if a > 0})
        rows = set()
        if rate == 0:
            if 1 <= len(found) <= 3:
                rows.add((found[-1], 0.0, found[-1], 0.0))
        elif len(found) == 1 and VAT.search(line) and not re.search(r"exkl|excl|netto", line, re.I):
            rows.add((None, found[0], found[0] / k + found[0], 0.006 / k + 0.006))  # net and gross only as near as the öre allows
        elif 2 <= len(found) <= 4:
            for i, x in enumerate(found):
                for y in found[i + 1:]:
                    if abs(x - y * k) <= 0.015:  # VAT and net
                        rows.add((y, x, round(x + y, 2), 0.0))
                    if abs(x - y * k / (1 + k)) <= 0.015:  # VAT and gross
                        rows.add((round(y - x, 2), x, y, 0.0))
                    if abs(y - x * (1 + k)) <= 0.015:  # net and gross
                        rows.add((x, round(y - x, 2), y, 0.0))
        if rows:
            by_rate.setdefault(rate, set()).update(rows)
    if not by_rate or len(by_rate) > 6:
        return None
    slack = 0.05 + (0.5 if any(ROUNDED.search(ln) for ln in lines) else 0)
    rates, fits = sorted(by_rate, reverse=True), set()
    for choice in itertools.product(*[[None, *sorted(by_rate[r], key=str)] for r in rates]):
        rows = [(r, c) for r, c in zip(rates, choice) if c]
        if rows and abs(sum(c[2] for _, c in rows) - total) <= slack + sum(c[3] for _, c in rows):
            fits.add(tuple(rows))
    if not fits:
        return None
    most = max(len(f) for f in fits)
    best = [f for f in fits if len(f) == most]
    if len({tuple((r, c[1]) for r, c in f) for f in best}) != 1:
        return None  # the same total can be reached in two ways: not ours to choose
    if not any(r > 0 for r, _ in best[0]):
        return None
    if len(best[0]) == 1 and best[0][0][1][3]:  # one rate for the whole page: the total is its gross
        r, c = best[0][0]
        return [{"rate": int(r) if r == int(r) else r, "net": round(total - c[1], 2), "vat": c[1], "gross": total}]
    return [{"rate": int(r) if r == int(r) else r, "net": c[0], "vat": c[1], "gross": round(c[2], 2) if c[3] == 0 else None}
            for r, c in best[0]]


def one_rate(vat, total, lines):
    """The single rate that makes this VAT and this total fit each other, as one row, or None."""
    said = {float(f"{a}.{b or 0}") for ln in lines for a, b in RATE.findall(ln)}
    fit = [r for r in sorted(said | {6.0, 12.0, 25.0}) if 0 < r <= 30 and abs(vat - (total - vat) * r / 100) <= 0.02]
    if len(fit) != 1:
        return None
    return [{"rate": int(fit[0]) if fit[0] == int(fit[0]) else fit[0], "net": round(total - vat, 2), "vat": vat, "gross": total}]


def find_vat(lines):
    said, other = [], []
    for line in lines:
        m = VAT.search(line)
        if not m or VAT_ID.search(line) or re.search(r"exkl|excl|netto", line, re.I):
            continue
        line = GLUED.sub(r"\1 \2", line)
        after = amounts(PERCENT.sub(" ", line[m.end():]))
        every = amounts(PERCENT.sub(" ", line))
        value = after[0] if len(after) == 1 else every[0] if len(every) == 1 else None
        if value is None:
            continue  # a table row with several amounts: which one is the VAT is not ours to guess
        (said if re.search(r"varav|total|summa", line, re.I) else other).append(value)
    if said:
        return said[-1]
    distinct = list(dict.fromkeys(other))
    return round(sum(distinct), 2) if distinct else None


def find_currency(lines, total_line):
    def of(text):
        m = re.search(r"\b(SEK|EUR|USD|NOK|DKK|GBP|CHF)\b", text, re.I)
        if m:
            return m.group(1).upper()
        for sign, code in (("€", "EUR"), ("$", "USD"), ("£", "GBP")):
            if sign in text:
                return code
        return "SEK" if re.search(r"(?<![A-Za-zÅÄÖåäö])kr\b|:-", text) else None

    return (of(lines[total_line]) if total_line is not None else None) or of("\n".join(lines))


def find_merchant(lines, latest):
    for line in lines[:10]:
        name = re.split(r"\s{2,}", line.strip())[0].strip(" -*|:")
        letters = len(re.findall(r"[A-Za-zÅÄÖåäöÉéÜüØøÆæ]", name))
        if letters < 3 or letters < len(name.replace(" ", "")) * 0.6:
            continue
        if GENERIC.match(name) or NOT_NAME.match(name) or dates(name, latest) or AMOUNT.search(name):
            continue
        return by_address(name, lines)[:80]
    return None


SITE = re.compile(r"\b(?:www\.)([a-z0-9][a-z0-9-]{2,})\.(?:se|com|nu|net|org|eu|no|dk|fi|de|co\.uk)\b", re.I)


def apart(a, b):
    """How many letters must be changed, added or dropped to turn a into b."""
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        last, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            last, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, last + (x != y))
    return row[-1]


def by_address(name, lines):
    """A name read from a logo is often a letter off ("Exmpel"). When the page's own web address,
    printed in plain type, is that close to it, the address has the spelling."""
    if " " in name:
        return name
    for line in lines[:12]:
        for site in SITE.findall(line):
            off = apart(name.lower(), site.lower())
            if 0 < off <= (1 if len(site) < 7 else 2) and len(site) >= 4:
                return site.lower()
    return name


def extract(text, today=None):
    """What can be said for sure about a page from its text. Missing means not found."""
    latest = (today or date.today()) + timedelta(days=400)
    soon = ((today or date.today()) + timedelta(days=1)).isoformat()
    lines = [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]
    whole = "\n".join(lines)
    out = {}

    total, total_line = find_total(lines)
    out["total"] = total
    out["currency"] = find_currency(lines, total_line)
    rows = vat_rows(lines, total)
    if rows:
        out["vat"] = round(sum(r["vat"] for r in rows), 2)
    else:
        out["vat"] = find_vat(lines)
        if out["vat"] is None:
            out["vat"] = vat_by_sum(lines, total)
        rows = one_rate(out["vat"], total, lines) if out["vat"] and total else None
    out["vat_rates"] = rows

    due, stated, plain = None, None, None
    for line in lines:
        found = dates(line, latest, compact=bool(DATED.search(line) or DUE.search(line)))
        if not found:
            continue
        if DUE.search(line):
            due = due or found[-1]
            found = found[:-1] if DATED.search(line) and len(found) > 1 else []
        past = [d for d in found if d <= soon]
        if past and DATED.search(line):
            stated = stated or past[0]
        elif past:
            plain = plain or past[0]
    out["date"], out["due_date"] = stated or plain, due

    m = re.search(r"org\w*\.?\s*(?:nr|nummer|no)?\.?\s*:?\s*(\d{6})\s?-?\s?(\d{4})(?!\d)", whole, re.I) \
        or re.search(r"\bSE\s?(\d{6})(\d{4})01\b", whole) \
        or re.search(r"(?<![\d-])(\d{2}[2-9]\d{3})-(\d{4})(?![\d-])", whole)  # third digit 2+: a company, not a person
    out["org_number"] = f"{m[1]}-{m[2]}" if m else None

    m = re.search(r"[*xX•#]{2,}[ \-]{0,3}(\d{4})(?!\d)", whole) \
        or re.search(r"(?:kort|card|pan)\w*\.?\s*:?\s*(?:\d{4}[ \-]?){3}(\d{4})(?!\d)", whole, re.I)
    out["card_last4"] = m[1] if m else None

    m = re.search(r"(?:faktura\s*-?(?:nr|nummer|no)|fakturanr|fakturanummer|invoice\s*(?:no|nr|number|#))\.?\s*:?\s*"
                  r"([A-Za-z]{0,4}[\-/]?\d[\w\-/]{0,22})", whole, re.I) \
        or re.search(r"(?:kvitto\s*-?(?:nr|nummer)|kvittonr|receipt\s*(?:no|nr|number|#))\.?\s*:?\s*(\d[\w\-/]{0,22})", whole, re.I)
    out["invoice_number"] = m[1] if m else None

    refs = []
    m = re.search(r"\bocr\b(?:[- ]?(?:nr|nummer|referens|ref))?\.?\s*:?\s*(\d[\d ]{2,30}\d)", whole, re.I)
    if m:
        refs.append("OCR " + m[1].replace(" ", ""))
    m = re.search(r"(?:bankgiro|\bbg)\.?\s*:?\s*(\d{3,4}-\d{4})(?!\d)", whole, re.I)
    if m:
        refs.append("BG " + m[1])
    m = re.search(r"(?:plusgiro|\bpg)\.?\s*:?\s*(\d{1,7}-\d)(?!\d)", whole, re.I)
    if m:
        refs.append("PG " + m[1])
    out["payment_ref"] = ", ".join(refs) or None

    low = whole.lower()
    if re.search(r"kreditfaktura|kreditnota|credit\s*note", low):
        out["kind"] = "credit_note"
    elif re.search(r"faktura|invoice", low):
        out["kind"] = "invoice"
    elif re.search(r"kontoutdrag|account\s*statement|kontohistorik", low):
        out["kind"] = "statement"
    elif total is not None or re.search(r"kvitto|receipt|moms|\bvat\b", low):
        out["kind"] = "receipt"
    else:
        out["kind"] = "other"

    if re.search(r"\bswish", low):
        out["payment_method"] = "swish"
    elif out["card_last4"] or re.search(r"kortk[oö]p|kontokort|kreditkort|mastercard|\bvisa\b|maestro|\bamex\b|american express"
                                        r"|contactless|kontaktl[oö]s|\bdebit\b|\bkort\b|\bcard\b", low):
        out["payment_method"] = "card"
    elif re.search(r"kontant|\bcash\b", low):
        out["payment_method"] = "cash"
    elif out["kind"] in ("invoice", "credit_note"):
        out["payment_method"] = "invoice"
    else:
        out["payment_method"] = None

    out["merchant"] = find_merchant(lines, latest)
    if total is None and lines:
        out["note"] = "No line on the page says what the total is."
    return out
