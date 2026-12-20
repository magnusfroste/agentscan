"""The page a person uploads from, on a phone. One HTML page, one script, one stylesheet.

Nothing here is secret: the page is only reached with a session, and the script and stylesheet
hold no data. Text that came out of a receipt is put on the page with textContent, never as HTML.
"""
import functools
import hashlib
import html
import io
import json

TEXT = {
    "sv": {
        "title": "Skanna till {box}", "title_main": "Skanna in kvitton", "app": "Skanna",
        "pick": "Välj filer", "shoot": "Fota",
        "search": "Sök i skanningarna", "show": "Visa", "sort": "Sortera",
        "f_all": "Alla", "f_check": "Att kolla", "f_read": "Lästa", "f_other": "Övriga filer", "f_bin": "Papperskorgen",
        "in_bin": "i papperskorgen", "s_binned": "I papperskorgen", "bin_by": "Borttagen av {by}: {reason}",
        "bin_left": "raderas om {n} dagar", "bin_last": "raderas i dag", "restore": "Återställ", "bin_empty": "Papperskorgen är tom.",
        "o_new": "Nyast först", "o_date": "Kvittodatum", "o_total": "Högst belopp", "o_name": "Namn A–Ö",
        "none": "Inget matchar.", "shown": "visar {n}",
        "arch": "Årsarkiv", "arch_text": "Ett helt år som en zip-fil: originalen, registret med id, kommentarer och märkning, och historiken. Spara den där räkenskaperna förvaras.",
        "arch_all": "Allt", "arch_get": "Ladda ner", "arch_year": "År",
        "tips": "Så blir bilderna bra",
        "tip": ["Ett kvitto per bild, lägg dem inte i en trave.",
                "Hela kvittot i bild: totalbelopp, moms och kortets fyra sista siffror ska synas.",
                "Rakt uppifrån, plant underlag, inga skuggor eller veck över siffrorna.",
                "Färg och hög kvalitet. Använd inte svartvitt filter.",
                "Ta gärna en månad i taget, så märks luckor tidigt.",
                "Kontoutdrag från banken (csv eller xlsx) kan laddas upp här också."],
        "sending": "Skickar {done} av {total}…", "sent": "Klart: {ok} av {total} skickade.",
        "errors": "Gick inte att skicka:", "network": "ingen kontakt, försök igen",
        "e_type": "inte ett foto, en PDF eller ett kontoutdrag", "e_size": "filen är för stor",
        "e_full": "lådan är full, säg till den som skötte uppsättningen", "e_short": "avbröts, försök igen",
        "files": "filer", "read": "lästa", "unreadable": "svårlästa", "queued": "väntar", "stored": "sparade",
        "s_queued": "Läser…", "s_unreadable": "Svårläst – fota om kvittot", "s_failed": "Kunde inte läsas",
        "s_stored": "Sparad", "s_duplicate": "Samma fil finns redan", "s_page": "sida", "s_nototal": "inget belopp hittat",
        "home": "Öppna den personliga länk du har fått, eller klistra in den här.",
        "close": "Stäng", "all_text": "All text på sidan", "read_by": "Läst av", "check": "Stämmer det inte? Rätta inget här: den som stämmer av ser bilden och rättar.",
        "f_date": "Datum", "f_total": "Belopp", "f_vat": "Varav moms", "f_merchant": "Motpart", "f_org_number": "Org.nr",
        "f_card_last4": "Kort", "f_payment_method": "Betalsätt", "f_kind": "Typ", "f_invoice_number": "Nummer",
        "f_due_date": "Förfaller", "f_payment_ref": "Betalreferens",
        "v_card": "kort", "v_cash": "kontant", "v_swish": "Swish", "v_invoice": "faktura", "v_other": "annat",
        "v_receipt": "kvitto", "v_credit_note": "kreditfaktura", "v_statement": "kontoutdrag",
        "c_add": "Lägg till kommentar", "c_edit": "Ändra", "c_save": "Spara", "c_cancel": "Avbryt",
        "c_hint": "Till exempel vad köpet gällde", "c_by": "skrivet av {by}",
        "remove": "Ta bort", "confirm": "Ta bort filen? Den raderas.", "empty": "Inget uppladdat ännu.",
        "expired": "Öppna din personliga länk igen", "expired_text": "Sidan nås bara med länken du fått. Öppna den en gång till.",
        "pitch": "Kvitton och fakturor in från mobilen, lästa och sökbara för din agent.",
        "points": ["Den som skannar öppnar en personlig länk och fotar eller laddar upp, många åt gången.",
                   "Agenten läser högen över MCP: datum, belopp, moms per sats, säljare och kortsiffror, och matchar mot banken.",
                   "Öppen källkod och på din egen server. Kvittona läses av inbyggd OCR eller den modell du väljer."],
        "source": "Källkoden på GitHub", "part_of": "Del av AgentHotel", "door": "Har du en länk?",
        "open_label": "Länk, länkkod eller OPERATOR_TOKEN", "open": "Öppna",
        "open_hint": "OPERATOR_TOKEN står under Credentials för den här gästen i AgentHotel. Den öppnar alla lådor här; ge bara länken till den som skannar.",
        "wrong": "Det gick inte att öppna", "wrong_text": "Koden är fel. Kontrollera att hela koden kom med.",
        "boxes": "Lådor", "boxes_text": "Öppna en låda, eller kopiera dess länk till den som ska skanna in i den.",
    },
    "en": {
        "title": "Scan to {box}", "title_main": "Scan receipts", "app": "Scan",
        "pick": "Choose files", "shoot": "Photograph",
        "search": "Search the scans", "show": "Show", "sort": "Sort",
        "f_all": "All", "f_check": "To check", "f_read": "Read", "f_other": "Other files", "f_bin": "The bin",
        "in_bin": "in the bin", "s_binned": "In the bin", "bin_by": "Removed by {by}: {reason}",
        "bin_left": "deleted in {n} days", "bin_last": "deleted today", "restore": "Restore", "bin_empty": "The bin is empty.",
        "o_new": "Newest first", "o_date": "Receipt date", "o_total": "Highest total", "o_name": "Name A–Z",
        "none": "Nothing matches.", "shown": "showing {n}",
        "arch": "Yearly archive", "arch_text": "A whole year as one zip file: the originals, the register with ids, comments and marks, and the history. Keep it where the accounts are kept.",
        "arch_all": "Everything", "arch_get": "Download", "arch_year": "Year",
        "tips": "How to take good pictures",
        "tip": ["One receipt per picture; do not stack them.",
                "The whole receipt in the picture: total, VAT and the card's last four digits must show.",
                "Straight from above, on a flat surface, no shadows or folds over the numbers.",
                "Colour and high quality. Do not use a black-and-white filter.",
                "One month at a time helps to spot gaps early.",
                "Bank statements (csv or xlsx) can be uploaded here too."],
        "sending": "Sending {done} of {total}…", "sent": "Done: {ok} of {total} sent.",
        "errors": "Could not be sent:", "network": "no connection, try again",
        "e_type": "not a photo, a PDF or a bank statement", "e_size": "the file is too large",
        "e_full": "the box is full, tell whoever set this up", "e_short": "cut off, try again",
        "files": "files", "read": "read", "unreadable": "hard to read", "queued": "waiting", "stored": "stored",
        "s_queued": "Reading…", "s_unreadable": "Hard to read – photograph it again", "s_failed": "Could not be read",
        "s_stored": "Stored", "s_duplicate": "The same file is already here", "s_page": "page", "s_nototal": "no total found",
        "home": "Open the personal link you were given, or paste it here.",
        "close": "Close", "all_text": "All text on the page", "read_by": "Read by", "check": "Not right? Nothing to fix here: whoever reconciles sees the picture and corrects it.",
        "f_date": "Date", "f_total": "Total", "f_vat": "Of which VAT", "f_merchant": "Merchant", "f_org_number": "Org. number",
        "f_card_last4": "Card", "f_payment_method": "Paid by", "f_kind": "Kind", "f_invoice_number": "Number",
        "f_due_date": "Due", "f_payment_ref": "Payment reference",
        "v_card": "card", "v_cash": "cash", "v_swish": "Swish", "v_invoice": "invoice", "v_other": "other",
        "v_receipt": "receipt", "v_credit_note": "credit note", "v_statement": "statement",
        "c_add": "Add a comment", "c_edit": "Change", "c_save": "Save", "c_cancel": "Cancel",
        "c_hint": "For example what the purchase was for", "c_by": "written by {by}",
        "remove": "Remove", "confirm": "Remove the file? It is deleted.", "empty": "Nothing uploaded yet.",
        "expired": "Open your personal link again", "expired_text": "This page is only reached with the link you were given. Open it once more.",
        "pitch": "Receipts and invoices in from a phone, read and searchable for your agent.",
        "points": ["The person who scans opens a personal link and takes pictures or uploads, many at a time.",
                   "The agent reads the pile over MCP: date, total, VAT per rate, merchant and card digits, and matches it against the bank.",
                   "Open source and on your own server. Receipts are read by built-in OCR or the model you choose."],
        "source": "Source on GitHub", "part_of": "Part of AgentHotel", "door": "Have a link?",
        "open_label": "Link, link code or OPERATOR_TOKEN", "open": "Open",
        "open_hint": "OPERATOR_TOKEN is under Credentials for this guest in AgentHotel. It opens every box here; give the person who scans only their link.",
        "wrong": "That did not open anything", "wrong_text": "The code is wrong. Check that the whole code came along.",
        "boxes": "Boxes", "boxes_text": "Open a box, or copy its link to the person who scans into it.",
    },
}

ACCEPT = "image/*,.heic,.heif,image/heic,image/heif,application/pdf,.pdf,.csv,.xlsx,.txt,.sie,.se"


def language(header, forced=""):
    if forced in TEXT:
        return forced
    return "sv" if (header or "").lower().lstrip().startswith("sv") else "en"


ICON = '<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
CAMERA = ICON + '<path d="M4 8h3l1.6-2.4h6.8L17 8h3a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9a1 1 0 0 1 1-1z"/><circle cx="12" cy="13.2" r="3.6"/></svg>'
FOLDER = ICON + '<path d="M3 7a1 1 0 0 1 1-1h5l2 2.5h9a1 1 0 0 1 1 1V18a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1z"/></svg>'


def options(t, prefix, keys):
    return "".join(f'<option value="{k}">{html.escape(t[prefix + k])}</option>' for k in keys)


def title_of(box, lang):
    t = TEXT[lang]
    return t["title_main"] if box == "main" else t["title"].format(box=box)


def head(lang, title, more=""):
    """What every page starts with, the picture a phone puts on its home screen included."""
    return f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex">
<meta name="theme-color" content="{PAPER}" media="(prefers-color-scheme: light)"><meta name="theme-color" content="{NIGHT}" media="(prefers-color-scheme: dark)">
<meta name="apple-mobile-web-app-title" content="{html.escape(TEXT[lang]["app"])}">
<link rel="apple-touch-icon" href="/static/icon-180.png?v={VERSION}"><link rel="icon" type="image/png" href="/static/icon-192.png?v={VERSION}">{more}
<title>{html.escape(title)}</title><link rel="stylesheet" href="/static/app.css?v={VERSION}"></head>"""


def manifest(box, lang, start):
    """The home-screen app. It starts at the person's own link: an app on the home screen has its own
    cookies, so the session of the browser it was added from is not there when it opens."""
    return json.dumps({
        "name": title_of(box, lang), "short_name": TEXT[lang]["app"], "lang": lang, "start_url": start, "scope": "/",
        "display": "standalone", "background_color": PAPER, "theme_color": PAPER,
        "icons": [{"src": f"/static/icon-{n}.png?v={VERSION}", "sizes": f"{n}x{n}", "type": "image/png", "purpose": "any maskable"}
                  for n in (192, 512)]}, ensure_ascii=False).encode()


def upload_page(box, lang):
    t = TEXT[lang]
    title = title_of(box, lang)
    tips = "".join(f"<li>{html.escape(x)}</li>" for x in t["tip"])
    return f"""{head(lang, title, '<link rel="manifest" href="/upload/app.webmanifest" crossorigin="use-credentials">')}
<body data-lang="{lang}" data-t="{html.escape(json.dumps(t, ensure_ascii=False), quote=True)}">
<main>
<h1>{html.escape(title)}</h1>
<div class="actions">
<label class="tile primary">{CAMERA}<span>{html.escape(t["shoot"])}</span><input id="shoot" class="hide" type="file" accept="image/*" capture="environment"></label>
<label class="tile">{FOLDER}<span>{html.escape(t["pick"])}</span><input id="pick" class="hide" type="file" multiple accept="{ACCEPT}"></label>
</div>
<p id="progress" role="status" aria-live="polite"></p>
<div id="errors" role="alert"></div>
<div class="tools" id="tools" hidden>
<input id="q" type="search" placeholder="{html.escape(t["search"])}" aria-label="{html.escape(t["search"])}" autocomplete="off" enterkeyhint="search">
<div class="pair">
<select id="filter" aria-label="{html.escape(t["show"])}">{options(t, "f_", ("all", "check", "read", "other", "bin"))}</select>
<select id="sort" aria-label="{html.escape(t["sort"])}">{options(t, "o_", ("new", "date", "total", "name"))}</select>
</div></div>
<p id="counts"></p>
<ul id="list"></ul>
<details id="archive" hidden><summary>{html.escape(t["arch"])}</summary><p>{html.escape(t["arch_text"])}</p>
<div class="pair"><select id="arch-year" aria-label="{html.escape(t["arch_year"])}"></select><a id="arch-get" class="get" download>{html.escape(t["arch_get"])}</a></div></details>
<details><summary>{html.escape(t["tips"])}</summary><ul class="tips">{tips}</ul></details>
</main>
<dialog id="view" aria-labelledby="view-name">
<div class="bar"><span id="view-name"></span><button id="view-close" type="button">{html.escape(t["close"])}</button></div>
<div class="sheet"><img id="view-img" alt=""><div class="side">
<p id="view-state"></p><dl id="view-facts"></dl><div id="view-comment"></div><p class="hint" id="view-hint">{html.escape(t["check"])}</p>
<details><summary>{html.escape(t["all_text"])}</summary><pre id="view-text"></pre></details>
</div></div></dialog><script src="/static/app.js?v={VERSION}"></script></body></html>""".encode()


REPO = "https://github.com/magnusfroste/agentscan"


def home_page(lang, wrong=False):
    """The front door: a link, a link code or the operator's token. A plain form, no script."""
    t = TEXT[lang]
    points = "".join(f"<li>{html.escape(p)}</li>" for p in t["points"])
    landing = (f'<h1 class="name">AgentScan</h1><p class="pitch">{html.escape(t["pitch"])}</p><ul class="points">{points}</ul>'
               f'<p class="links"><a href="{REPO}" rel="noopener">{html.escape(t["source"])} →</a>'
               f' · <a href="https://www.agenthotel.org" rel="noopener">{html.escape(t["part_of"])}</a></p>')
    door = (f'<h2>{html.escape(t["wrong"])}</h2><p class="lead bad">{html.escape(t["wrong_text"])}</p>' if wrong
            else f'<h2>{html.escape(t["door"])}</h2><p class="lead">{html.escape(t["home"])}</p>')
    return f"""{head(lang, "AgentScan")}
<body><main>{landing}<section class="doorway">{door}<form class="door" method="post" action="/open">
<label>{html.escape(t["open_label"])}<input type="password" name="code" autocomplete="off" required autofocus></label>
<button class="go" type="submit">{html.escape(t["open"])}</button></form>
<p class="small">{html.escape(t["open_hint"])}</p></section></main></body></html>""".encode()


def boxes_page(lang, boxes):
    """For the operator: every box with the link for the person who scans into it."""
    t = TEXT[lang]
    rows = "".join(f'<li><a class="go" href="{html.escape(b["upload_link"])}">{html.escape(b["box"])}</a>'
                   f'<code>{html.escape(b["upload_link"])}</code></li>' for b in boxes)
    return f"""{head(lang, t["boxes"])}
<body><main><h1>{html.escape(t["boxes"])}</h1><p class="lead">{html.escape(t["boxes_text"])}</p>
<ul class="boxes">{rows}</ul></main></body></html>""".encode()


def message_page(lang, title, text):
    return f"""{head(lang, title)}
<body><main><h1>{html.escape(title)}</h1><p class="lead">{html.escape(text)}</p></main></body></html>""".encode()


CSS = b""":root{--bg:#fbfaf7;--fg:#1c1b19;--muted:#6b6862;--line:#e3dfd6;--card:#fff;--accent:#0f766e;--accent-fg:#fff;--warn:#b45309;--bad:#b91c1c}
@media (prefers-color-scheme:dark){:root{--bg:#141413;--fg:#eceae4;--muted:#a09c93;--line:#2e2c29;--card:#1d1c1a;--accent:#2dd4bf;--accent-fg:#06221f;--warn:#fbbf24;--bad:#f87171}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:17px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:40rem;margin:0 auto;padding:1.25rem 1rem 4rem}
h1{font-size:1.15rem;line-height:1.2;margin:.25rem 0 .75rem;font-weight:600}
.lead{color:var(--muted);margin:0 0 1.25rem}
.lead.bad{color:var(--bad)}
.name{font-size:1.6rem;margin-top:2.5rem}
.pitch{font-size:1.15rem;margin:0 0 1rem}
.points{margin:0 0 1rem;padding-left:1.2rem;color:var(--muted)}
.points li{margin:.3rem 0}
.links{margin:0 0 2rem}
.links a{color:var(--accent);font-weight:600}
.doorway{border-top:1px solid var(--line);padding-top:1.25rem}
h2{font-size:1rem;margin:0 0 .4rem}
.door{display:grid;gap:.6rem;margin:0 0 1rem}
.door label{display:grid;gap:.3rem;font-size:.9rem;color:var(--muted)}
.door input{width:100%;font:inherit;color:var(--fg);background:var(--card);border:1px solid var(--line);border-radius:.7rem;padding:.65rem .75rem}
.go{display:inline-block;text-align:center;font:inherit;font-weight:600;background:var(--accent);color:var(--accent-fg);border:1px solid var(--accent);border-radius:.7rem;padding:.65rem 1rem;cursor:pointer;text-decoration:none}
.small{font-size:.8rem;color:var(--muted)}
.boxes{list-style:none;padding:0;margin:0;display:grid;gap:.9rem}
.boxes li{display:grid;gap:.3rem;justify-items:start}
.boxes code{font-size:.72rem;color:var(--muted);word-break:break-all}
.actions{display:grid;grid-template-columns:1fr 1fr;gap:.6rem}
.tile{display:flex;flex-direction:column;align-items:center;gap:.35rem;padding:1.1rem .5rem .9rem;border:1px solid var(--line);border-radius:.9rem;background:var(--card);font-weight:600;cursor:pointer}
.tile.primary{background:var(--accent);color:var(--accent-fg);border-color:var(--accent)}
.tile:focus-within{outline:3px solid var(--accent);outline-offset:2px}
.icon{width:2.4rem;height:2.4rem}
.tools{display:grid;gap:.5rem;margin-top:1.25rem}
.tools input,.tools select,#archive select{width:100%;font:inherit;color:var(--fg);background:var(--card);border:1px solid var(--line);border-radius:.7rem;padding:.65rem .75rem;min-width:0}
.tools input:focus-visible,.tools select:focus-visible{outline:3px solid var(--accent);outline-offset:1px}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:.5rem}
.hide{position:absolute;width:1px;height:1px;opacity:0;overflow:hidden}
#progress{min-height:1.5rem;margin:1rem 0 0;font-weight:600}
#errors{margin:.5rem 0 0;color:var(--bad);overflow-wrap:anywhere}
#errors strong{display:block}
#errors:empty{display:none}
#counts{color:var(--muted);margin:.6rem 0;font-size:.9rem;font-variant-numeric:tabular-nums}
#list{list-style:none;margin:0;padding:0;display:grid;gap:.5rem}
#list li{display:grid;grid-template-columns:3.5rem 1fr auto;gap:.75rem;align-items:center;background:var(--card);border:1px solid var(--line);border-radius:.8rem;padding:.5rem}
#list img,#list .ph{width:3.5rem;height:3.5rem;object-fit:cover;border-radius:.5rem;background:var(--line)}
#list .name{font-size:.85rem;color:var(--muted);overflow-wrap:anywhere}
#list .what{font-weight:600;overflow-wrap:anywhere}
#list li>div{min-width:0}
#list .note{font-size:.8rem;color:var(--muted);font-style:italic;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#view-comment{margin:.75rem 0 0}
#view-comment .said{margin:0 0 .15rem;font-size:.9rem;font-style:italic;color:var(--muted);overflow-wrap:anywhere}
.quiet-link{border:0;background:none;padding:.35rem 0;font:inherit;font-size:.85rem;color:var(--muted);text-decoration:underline;cursor:pointer}
#view-comment textarea{width:100%;font:inherit;font-size:.95rem;color:var(--fg);background:var(--card);border:1px solid var(--line);border-radius:.6rem;padding:.5rem .6rem;resize:vertical}
#view-comment .row{display:flex;gap:1rem;align-items:center;margin-top:.35rem}
#view-comment .save{border:1px solid var(--line);background:var(--card);color:var(--fg);font:inherit;font-size:.9rem;font-weight:600;padding:.4rem .9rem;border-radius:.6rem;cursor:pointer}
#list .why{font-size:.85rem;color:var(--warn);overflow-wrap:anywhere}
#list .facts{font-size:.9rem;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
#list .unreadable .what,#list .duplicate .what{color:var(--warn)}
#list .failed .what{color:var(--bad)}
#list button{border:0;background:none;color:var(--muted);font:inherit;font-size:.85rem;padding:.6rem .4rem;cursor:pointer;text-decoration:underline}
#list .empty{display:block;color:var(--muted);text-align:center;padding:1.25rem}
#list li.open{cursor:pointer}
#list li.open:focus-visible{outline:3px solid var(--accent);outline-offset:2px}
dialog{border:0;padding:0;margin:0;width:100vw;max-width:100vw;height:100dvh;max-height:100dvh;background:var(--bg);color:var(--fg)}
dialog::backdrop{background:rgba(0,0,0,.6)}
.bar{position:sticky;top:0;z-index:1;display:flex;gap:.75rem;align-items:center;justify-content:space-between;padding:.6rem 1rem;background:var(--bg);border-bottom:1px solid var(--line)}
#view-name{font-size:.9rem;color:var(--muted);overflow-wrap:anywhere}
#view-close{border:1px solid var(--line);background:var(--card);color:var(--fg);font:inherit;font-weight:600;padding:.5rem .9rem;border-radius:.6rem;cursor:pointer;flex:none}
.sheet{display:grid;gap:1rem;padding:1rem;max-width:64rem;margin:0 auto}
#view-img{width:100%;height:auto;border-radius:.6rem;border:1px solid var(--line);background:var(--card)}
#view-state{margin:0 0 .5rem;font-weight:600;color:var(--warn)}
#view-state.failed{color:var(--bad)}
dl{display:grid;grid-template-columns:auto 1fr;gap:.35rem 1rem;margin:0}
dt{color:var(--muted)}
dd{margin:0;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
dd.missing{color:var(--warn)}
dd.quiet{color:var(--muted);font-size:.85rem}
.hint{color:var(--muted);font-size:.85rem;margin:1rem 0 0}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font:13px/1.45 ui-monospace,SFMono-Regular,Menlo,monospace;color:var(--fg);background:var(--card);border:1px solid var(--line);border-radius:.6rem;padding:.75rem;margin:.5rem 0 0}
.side details{margin-top:1rem}
@media (min-width:52rem){.sheet{grid-template-columns:minmax(0,1.2fr) minmax(0,1fr);align-items:start}.side{position:sticky;top:4.5rem}}
[hidden]{display:none!important}
details{margin-top:2rem;color:var(--muted)}
summary{cursor:pointer;font-weight:600;color:var(--fg)}
.tips{padding-left:1.2rem}
#archive p{margin:.5rem 0 .75rem;font-size:.9rem}
#archive .pair{align-items:stretch}
.get{display:flex;align-items:center;justify-content:center;border:1px solid var(--line);background:var(--card);color:var(--fg);font-weight:600;text-decoration:none;border-radius:.7rem;padding:.65rem .75rem}
"""

JS = r"""(function () {
  var T = JSON.parse(document.body.dataset.t), lang = document.body.dataset.lang;
  var $ = function (id) { return document.getElementById(id); };
  var queue = [], active = 0, done = 0, total = 0, failed = [], timer = null, last = null, typing = null;
  var HEAD = { 'X-Scan': '1', 'Content-Type': 'application/octet-stream' };

  function fill(s, o) { return s.replace(/\{(\w+)\}/g, function (_, k) { return o[k]; }); }
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }

  function progress() {
    $('progress').textContent = total ? fill(active || queue.length ? T.sending : T.sent, { done: done, total: total, ok: done - failed.length }) : '';
    var box = $('errors'); box.textContent = '';
    if (failed.length) { box.appendChild(el('strong', null, T.errors)); failed.forEach(function (f) { box.appendChild(el('div', null, f)); }); }
  }
  function pump() { while (active < 2 && queue.length) send(queue.shift()); progress(); }
  function add(files) { for (var i = 0; i < files.length; i++) queue.push(files[i]); total += files.length; pump(); }

  function send(file) {
    active++;
    fetch('/upload/file?name=' + encodeURIComponent(file.name || 'photo.jpg'), { method: 'POST', headers: HEAD, body: file, credentials: 'same-origin' })
      .then(function (r) {
        if (r.ok) return;
        return r.json().catch(function () { return {}; }).then(function (j) { failed.push((file.name || '') + ': ' + (T['e_' + j.code] || j.error || r.status)); });
      })
      .catch(function () { failed.push((file.name || '') + ': ' + T.network); })
      .then(function () { active--; done++; pump(); refresh(); });
  }

  function money(n, cur) { return n.toLocaleString(lang, { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + (cur ? ' ' + cur : ''); }
  function what(r) {
    if (r.state === 'read') return r.merchant || facts(r);
    if (r.state === 'binned') return r.merchant || (r.total != null || r.date ? facts(r) : T.s_binned);
    if (r.state === 'failed') return T.s_failed;
    return T['s_' + r.state] || r.state;
  }
  function facts(r) { return [r.date, r.total != null ? money(r.total, r.currency).replace(/ /g, '\u00a0') : T.s_nototal].filter(Boolean).join(' · '); }
  function wanted(r) {
    var f = $('filter').value;
    if (r.state === 'binned' || f === 'bin') return r.state === 'binned' && f === 'bin';  // the bin is its own list
    if (f === 'check') return r.state === 'unreadable' || r.state === 'failed' || r.state === 'duplicate' || (r.state === 'read' && r.total == null);
    if (f === 'read') return r.state === 'read';
    if (f === 'other') return r.state === 'stored';
    return true;
  }
  function order(rows) {
    var by = $('sort').value;
    if (by === 'new') return rows;
    function last2(a, b, cmp) { return a == null ? (b == null ? 0 : 1) : b == null ? -1 : cmp(a, b); }  // empty ones last
    return rows.slice().sort(function (a, b) {
      if (by === 'date') return last2(a.date, b.date, function (x, y) { return x < y ? 1 : x > y ? -1 : 0; });
      if (by === 'total') return last2(a.total, b.total, function (x, y) { return y - x; });
      return last2(a.merchant, b.merchant, function (x, y) { return x.localeCompare(y, lang); });
    });
  }
  function draw(data) {
    last = data;
    var c = data.counts, rows = order(data.rows.filter(wanted));
    var narrowed = $('q').value.trim() || $('filter').value !== 'all';
    $('tools').hidden = !(c.files || c.in_bin);
    $('counts').textContent = c.files || c.in_bin ? [c.files + ' ' + T.files, c.read ? c.read + ' ' + T.read : null,
      c.unreadable ? c.unreadable + ' ' + T.unreadable : null, c.queued ? c.queued + ' ' + T.queued : null,
      c.stored ? c.stored + ' ' + T.stored : null, c.in_bin ? c.in_bin + ' ' + T.in_bin : null, narrowed ? fill(T.shown, { n: rows.length }) : null].filter(Boolean).join(' · ') : '';
    var list = $('list'); list.textContent = '';
    if (!rows.length) list.appendChild(el('li', 'empty', $('filter').value === 'bin' ? T.bin_empty : c.files || c.in_bin ? T.none : T.empty));
    rows.forEach(function (r) {
      var li = el('li', r.state), pic;
      if (r.doc && r.picture) { pic = el('img'); pic.alt = ''; pic.loading = 'lazy'; pic.src = '/upload/thumb/' + r.doc; } else pic = el('div', 'ph');
      var mid = el('div');
      mid.appendChild(el('div', 'what', what(r)));
      if ((r.state === 'read' || (r.bin && r.bin.was === 'read')) && r.merchant) mid.appendChild(el('div', 'facts', facts(r)));
      if (r.bin) mid.appendChild(el('div', 'why', fill(T.bin_by, { by: String(r.bin.by || '').replace(/^agent:/, ''), reason: r.bin.reason || '' })
        + ' · ' + (r.bin.days_left ? fill(T.bin_left, { n: r.bin.days_left }) : T.bin_last)));
      mid.appendChild(el('div', 'name', r.name + (r.pages > 1 ? ' · ' + T.s_page + ' ' + r.page + '/' + r.pages : '')));
      if (r.comment) mid.appendChild(el('div', 'note', '\u270e ' + r.comment));
      li.appendChild(pic); li.appendChild(mid);
      if (r.doc) {
        li.classList.add('open'); li.tabIndex = 0; li.setAttribute('role', 'button');
        li.addEventListener('click', function () { show(r.doc); });
        li.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); show(r.doc); } });
      }
      if (r.bin && r.page === 1) {
        var back = el('button', null, T.restore); back.type = 'button';
        back.addEventListener('click', function (e) {
          e.stopPropagation();
          fetch('/upload/restore?id=' + r.upload, { method: 'POST', headers: HEAD, credentials: 'same-origin' }).then(refresh);
        });
        li.appendChild(back);
      } else if (r.bin) li.appendChild(el('span'));
      else if (r.mine && (r.page === 1 || !r.doc)) {
        var b = el('button', null, T.remove); b.type = 'button';
        b.addEventListener('click', function (e) {
          e.stopPropagation();
          if (!confirm(T.confirm)) return;
          fetch('/upload/remove?id=' + r.upload, { method: 'POST', headers: HEAD, credentials: 'same-origin' }).then(refresh);
        });
        li.appendChild(b);
      } else li.appendChild(el('span'));
      list.appendChild(li);
    });
    clearTimeout(timer);
    if (c.queued) timer = setTimeout(refresh, 2000);
  }
  var ORDER = ['merchant', 'date', 'total', 'vat', 'payment_method', 'card_last4', 'org_number', 'kind', 'invoice_number', 'due_date', 'payment_ref'];
  function value(k, f) {
    if (k === 'vat' && f.vat_rates && f.vat_rates.length) {  // per rate, as the bookkeeping wants it
      var one = f.vat_rates.length === 1;
      return money(f.vat, f.currency) + ' (' + f.vat_rates.map(function (r) {
        return Number(r.rate).toLocaleString(lang) + '\u00a0%' + (one ? '' : ': ' + money(r.vat));
      }).join(' · ') + ')';
    }
    if (k === 'total' || k === 'vat') return money(f[k], k === 'total' || f.currency ? f.currency : null);
    if (k === 'card_last4') return '•••• ' + f[k];
    if (k === 'payment_method' || k === 'kind') return T['v_' + f[k]] || f[k];
    return f[k];
  }
  // The comment: one quiet line under the fields. The person and the agent both read and change it.
  function comment(d, editing) {
    var box = $('view-comment'); box.textContent = ''; box.hidden = d.state === 'binned';
    function link(text, act) { var b = el('button', 'quiet-link', text); b.type = 'button'; b.addEventListener('click', act); return b; }
    if (!editing) {
      if (d.comment) {
        var by = d.comment_by && d.comment_by !== 'person' ? ' (' + fill(T.c_by, { by: d.comment_by.replace(/^agent:/, '') }) + ')' : '';
        box.appendChild(el('p', 'said', d.comment + by));
      }
      box.appendChild(link(d.comment ? T.c_edit : T.c_add, function () { comment(d, true); }));
      return;
    }
    var ta = el('textarea'); ta.maxLength = 500; ta.rows = 2; ta.placeholder = T.c_hint; ta.value = d.comment || '';
    ta.setAttribute('aria-label', T.c_add);
    var row = el('div', 'row');
    var save = el('button', 'save', T.c_save); save.type = 'button';
    save.addEventListener('click', function () {
      save.disabled = true;
      fetch('/upload/comment?id=' + d.doc, { method: 'POST', headers: HEAD, body: ta.value, credentials: 'same-origin' })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (j) {
          if (!j) { save.disabled = false; return; }
          d.comment = j.comment; d.comment_by = j.comment ? 'person' : null; comment(d, false); refresh();
        }).catch(function () { save.disabled = false; });
    });
    row.appendChild(save); row.appendChild(link(T.c_cancel, function () { comment(d, false); }));
    box.appendChild(ta); box.appendChild(row); ta.focus();
  }
  function show(id) {
    fetch('/upload/doc/' + id, { credentials: 'same-origin' }).then(function (r) { return r.ok ? r.json() : null; }).then(function (d) {
      if (!d) return;
      $('view-name').textContent = d.name + (d.pages > 1 ? ' · ' + T.s_page + ' ' + d.page + '/' + d.pages : '');
      var img = $('view-img');
      if (d.picture) { img.src = '/upload/picture/' + d.doc; img.hidden = false; } else { img.removeAttribute('src'); img.hidden = true; }
      var st = $('view-state'); st.className = d.state;
      st.textContent = d.state === 'read' ? '' : (d.state === 'failed' ? T.s_failed : T['s_' + d.state] || d.state);
      st.hidden = !st.textContent;
      var dl = $('view-facts'); dl.textContent = '';
      ORDER.forEach(function (k) {
        if (d.fields[k] == null) return;
        dl.appendChild(el('dt', null, T['f_' + k])); dl.appendChild(el('dd', null, value(k, d.fields)));
      });
      if (d.state === 'read' && d.fields.total == null) { dl.appendChild(el('dt', null, T.f_total)); dl.appendChild(el('dd', 'missing', T.s_nototal)); }
      if (d.read_by) { dl.appendChild(el('dt', null, T.read_by)); dl.appendChild(el('dd', 'quiet', d.read_by)); }
      comment(d, false);
      $('view-hint').hidden = d.state !== 'read';
      $('view-text').textContent = d.text; $('view-text').parentNode.hidden = !d.text; $('view-text').parentNode.open = false;
      var v = $('view'); if (!v.open) v.showModal(); v.scrollTop = 0;
    });
  }
  $('view-close').addEventListener('click', function () { $('view').close(); });
  $('view').addEventListener('click', function (e) { if (e.target === $('view')) $('view').close(); });

  function refresh() {
    var q = $('q').value.trim();
    fetch('/upload/list' + (q ? '?q=' + encodeURIComponent(q) : ''), { credentials: 'same-origin' }).then(function (r) {
      if (r.status === 401) { location.reload(); return null; }
      return r.json();
    }).then(function (d) { if (d && q === $('q').value.trim()) { draw(d); if (!q) years(d); } }).catch(function () { clearTimeout(timer); timer = setTimeout(refresh, 8000); });
  }

  // The archive: the years the box has documents from, and everything.
  var picked = false;
  function years(d) {
    var sel = $('arch-year'), had = sel.value, list = (d.years || []).concat(['']);
    $('archive').hidden = !(d.counts.files > 0);
    if (sel.options.length !== list.length) {
      sel.textContent = '';
      list.forEach(function (y) { var o = el('option', null, y || T.arch_all); o.value = y; sel.appendChild(o); });
      if (picked && list.indexOf(had) >= 0) sel.value = had;  // else the newest year
    }
    $('arch-get').href = '/upload/archive' + (sel.value ? '?year=' + sel.value : '');
  }
  $('arch-year').addEventListener('change', function () { picked = true; $('arch-get').href = '/upload/archive' + (this.value ? '?year=' + this.value : ''); });

  $('q').addEventListener('input', function () { clearTimeout(typing); typing = setTimeout(refresh, 250); });
  ['filter', 'sort'].forEach(function (id) { $(id).addEventListener('change', function () { if (last) draw(last); }); });
  ['pick', 'shoot'].forEach(function (id) {
    $(id).addEventListener('change', function (e) { add(e.target.files); e.target.value = ''; });
  });
  refresh();
})();
""".encode()

# The script and the stylesheet are asked for with their fingerprint in the address. A proxy or a
# phone may keep them for as long as it likes (some keep them for hours whatever we say): a new
# version has a new address, and the page itself is never kept.
PAPER, NIGHT, TEAL = "#fbfaf7", "#141413", "#0f766e"
ICON_SIZES = (180, 192, 512)


@functools.lru_cache(maxsize=None)
def icon(size):
    """The home-screen picture: the camera of the page, white on the page's green. Drawn here, so the
    repository holds no binary. Square and without transparency, as phones want it; they round it."""
    from PIL import Image, ImageDraw
    n = size * 4  # drawn large and scaled down for smooth edges
    im = Image.new("RGB", (n, n), TEAL)
    d = ImageDraw.Draw(im)
    u = n * 0.56 / 20  # the camera is 20 units wide and sits inside the middle that a round mask keeps

    def at(x, y):
        return (n / 2 + (x - 12) * u, n / 2 + (y - 12.25) * u)

    d.rounded_rectangle([at(2, 7.5), at(22, 20)], radius=2.4 * u, fill="white")
    d.polygon([at(6.6, 8), at(8.9, 4.5), at(15.1, 4.5), at(17.4, 8)], fill="white")
    for r, colour in ((4.3, TEAL), (2.6, "white")):
        cx, cy = at(12, 13.6)
        d.ellipse([cx - r * u, cy - r * u, cx + r * u, cy + r * u], fill=colour)
    out = io.BytesIO()
    im.resize((size, size), Image.LANCZOS).save(out, "PNG", optimize=True)
    return out.getvalue()


VERSION = hashlib.sha256(CSS + JS + icon(180)).hexdigest()[:12]
