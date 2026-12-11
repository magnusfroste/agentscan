"""The page a person uploads from, on a phone. One HTML page, one script, one stylesheet.

Nothing here is secret: the page is only reached with a session, and the script and stylesheet
hold no data. Text that came out of a receipt is put on the page with textContent, never as HTML.
"""
import hashlib
import html
import json

TEXT = {
    "sv": {
        "title": "Skanna till {box}", "title_main": "Skanna in kvitton",
        "lead": "Välj foton och PDF:er, eller fota ett kvitto. Filerna sparas precis som de är.",
        "pick": "Välj filer", "shoot": "Fota ett kvitto",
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
        "home": "Hit skannar man kvitton och fakturor. Öppna den personliga länk du har fått.",
        "close": "Stäng", "all_text": "All text på sidan", "read_by": "Läst av", "check": "Stämmer det inte? Rätta inget här: den som stämmer av ser bilden och rättar.",
        "f_date": "Datum", "f_total": "Belopp", "f_vat": "Varav moms", "f_merchant": "Motpart", "f_org_number": "Org.nr",
        "f_card_last4": "Kort", "f_payment_method": "Betalsätt", "f_kind": "Typ", "f_invoice_number": "Nummer",
        "f_due_date": "Förfaller", "f_payment_ref": "Betalreferens",
        "v_card": "kort", "v_cash": "kontant", "v_swish": "Swish", "v_invoice": "faktura", "v_other": "annat",
        "v_receipt": "kvitto", "v_credit_note": "kreditfaktura", "v_statement": "kontoutdrag",
        "remove": "Ta bort", "confirm": "Ta bort filen? Den raderas.", "empty": "Inget uppladdat ännu.",
        "expired": "Öppna din personliga länk igen", "expired_text": "Sidan nås bara med länken du fått. Öppna den en gång till.",
    },
    "en": {
        "title": "Scan to {box}", "title_main": "Scan receipts",
        "lead": "Choose photos and PDFs, or take a picture of a receipt. Files are kept exactly as they are.",
        "pick": "Choose files", "shoot": "Photograph a receipt",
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
        "home": "This is where receipts and invoices are scanned in. Open the personal link you were given.",
        "close": "Close", "all_text": "All text on the page", "read_by": "Read by", "check": "Not right? Nothing to fix here: whoever reconciles sees the picture and corrects it.",
        "f_date": "Date", "f_total": "Total", "f_vat": "Of which VAT", "f_merchant": "Merchant", "f_org_number": "Org. number",
        "f_card_last4": "Card", "f_payment_method": "Paid by", "f_kind": "Kind", "f_invoice_number": "Number",
        "f_due_date": "Due", "f_payment_ref": "Payment reference",
        "v_card": "card", "v_cash": "cash", "v_swish": "Swish", "v_invoice": "invoice", "v_other": "other",
        "v_receipt": "receipt", "v_credit_note": "credit note", "v_statement": "statement",
        "remove": "Remove", "confirm": "Remove the file? It is deleted.", "empty": "Nothing uploaded yet.",
        "expired": "Open your personal link again", "expired_text": "This page is only reached with the link you were given. Open it once more.",
    },
}

ACCEPT = "image/*,.heic,.heif,image/heic,image/heif,application/pdf,.pdf,.csv,.xlsx,.txt,.sie,.se"


def language(header, forced=""):
    if forced in TEXT:
        return forced
    return "sv" if (header or "").lower().lstrip().startswith("sv") else "en"


def upload_page(box, lang):
    t = TEXT[lang]
    title = t["title_main"] if box == "main" else t["title"].format(box=box)
    tips = "".join(f"<li>{html.escape(x)}</li>" for x in t["tip"])
    return f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex">
<title>{html.escape(title)}</title><link rel="stylesheet" href="/static/app.css?v={VERSION}"></head>
<body data-lang="{lang}" data-t="{html.escape(json.dumps(t, ensure_ascii=False), quote=True)}">
<main>
<h1>{html.escape(title)}</h1>
<p class="lead">{html.escape(t["lead"])}</p>
<div class="actions">
<label class="button primary">{html.escape(t["pick"])}<input id="pick" class="hide" type="file" multiple accept="{ACCEPT}"></label>
<label class="button">{html.escape(t["shoot"])}<input id="shoot" class="hide" type="file" accept="image/*" capture="environment"></label>
</div>
<p id="progress" role="status" aria-live="polite"></p>
<div id="errors" role="alert"></div>
<p id="counts"></p>
<ul id="list"></ul>
<details><summary>{html.escape(t["tips"])}</summary><ul class="tips">{tips}</ul></details>
</main>
<dialog id="view" aria-labelledby="view-name">
<div class="bar"><span id="view-name"></span><button id="view-close" type="button">{html.escape(t["close"])}</button></div>
<div class="sheet"><img id="view-img" alt=""><div class="side">
<p id="view-state"></p><dl id="view-facts"></dl><p class="hint" id="view-hint">{html.escape(t["check"])}</p>
<details><summary>{html.escape(t["all_text"])}</summary><pre id="view-text"></pre></details>
</div></div></dialog><script src="/static/app.js?v={VERSION}"></script></body></html>""".encode()


def message_page(lang, title, text):
    return f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex">
<title>{html.escape(title)}</title><link rel="stylesheet" href="/static/app.css?v={VERSION}"></head>
<body><main><h1>{html.escape(title)}</h1><p class="lead">{html.escape(text)}</p></main></body></html>""".encode()


CSS = b""":root{--bg:#fbfaf7;--fg:#1c1b19;--muted:#6b6862;--line:#e3dfd6;--card:#fff;--accent:#0f766e;--accent-fg:#fff;--warn:#b45309;--bad:#b91c1c}
@media (prefers-color-scheme:dark){:root{--bg:#141413;--fg:#eceae4;--muted:#a09c93;--line:#2e2c29;--card:#1d1c1a;--accent:#2dd4bf;--accent-fg:#06221f;--warn:#fbbf24;--bad:#f87171}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:17px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:40rem;margin:0 auto;padding:1.25rem 1rem 4rem}
h1{font-size:1.5rem;line-height:1.2;margin:.5rem 0 .25rem}
.lead{color:var(--muted);margin:0 0 1.25rem}
.actions{display:grid;gap:.6rem}
.button{display:block;text-align:center;padding:.95rem 1rem;border:1px solid var(--line);border-radius:.8rem;background:var(--card);font-weight:600;cursor:pointer}
.button.primary{background:var(--accent);color:var(--accent-fg);border-color:var(--accent)}
.button:focus-within{outline:3px solid var(--accent);outline-offset:2px}
.hide{position:absolute;width:1px;height:1px;opacity:0;overflow:hidden}
#progress{min-height:1.5rem;margin:1rem 0 0;font-weight:600}
#errors{margin:.5rem 0 0;color:var(--bad);overflow-wrap:anywhere}
#errors strong{display:block}
#errors:empty{display:none}
#counts{color:var(--muted);margin:.75rem 0;font-variant-numeric:tabular-nums}
#list{list-style:none;margin:0;padding:0;display:grid;gap:.5rem}
#list li{display:grid;grid-template-columns:3.5rem 1fr auto;gap:.75rem;align-items:center;background:var(--card);border:1px solid var(--line);border-radius:.8rem;padding:.5rem}
#list img,#list .ph{width:3.5rem;height:3.5rem;object-fit:cover;border-radius:.5rem;background:var(--line)}
#list .name{font-size:.85rem;color:var(--muted);overflow-wrap:anywhere}
#list .what{font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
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
"""

JS = r"""(function () {
  var T = JSON.parse(document.body.dataset.t), lang = document.body.dataset.lang;
  var $ = function (id) { return document.getElementById(id); };
  var queue = [], active = 0, done = 0, total = 0, failed = [], timer = null;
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
    if (r.state === 'read') return [r.date, r.total != null ? money(r.total, r.currency) : T.s_nototal, r.merchant].filter(Boolean).join(' · ');
    if (r.state === 'failed') return T.s_failed;
    return T['s_' + r.state] || r.state;
  }
  function draw(data) {
    var c = data.counts;
    $('counts').textContent = c.files ? [c.files + ' ' + T.files, c.read ? c.read + ' ' + T.read : null,
      c.unreadable ? c.unreadable + ' ' + T.unreadable : null, c.queued ? c.queued + ' ' + T.queued : null,
      c.stored ? c.stored + ' ' + T.stored : null].filter(Boolean).join(' · ') : '';
    var list = $('list'); list.textContent = '';
    if (!data.rows.length) list.appendChild(el('li', 'empty', T.empty));
    data.rows.forEach(function (r) {
      var li = el('li', r.state), pic;
      if (r.doc && r.picture) { pic = el('img'); pic.alt = ''; pic.loading = 'lazy'; pic.src = '/upload/thumb/' + r.doc; } else pic = el('div', 'ph');
      var mid = el('div');
      mid.appendChild(el('div', 'what', what(r)));
      mid.appendChild(el('div', 'name', r.name + (r.pages > 1 ? ' · ' + T.s_page + ' ' + r.page + '/' + r.pages : '')));
      li.appendChild(pic); li.appendChild(mid);
      if (r.doc) {
        li.classList.add('open'); li.tabIndex = 0; li.setAttribute('role', 'button');
        li.addEventListener('click', function () { show(r.doc); });
        li.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); show(r.doc); } });
      }
      if (r.mine && (r.page === 1 || !r.doc)) {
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
    if (k === 'total' || k === 'vat') return money(f[k], k === 'total' || f.currency ? f.currency : null);
    if (k === 'card_last4') return '•••• ' + f[k];
    if (k === 'payment_method' || k === 'kind') return T['v_' + f[k]] || f[k];
    return f[k];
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
      $('view-hint').hidden = d.state !== 'read';
      $('view-text').textContent = d.text; $('view-text').parentNode.hidden = !d.text; $('view-text').parentNode.open = false;
      var v = $('view'); if (!v.open) v.showModal(); v.scrollTop = 0;
    });
  }
  $('view-close').addEventListener('click', function () { $('view').close(); });
  $('view').addEventListener('click', function (e) { if (e.target === $('view')) $('view').close(); });

  function refresh() {
    fetch('/upload/list', { credentials: 'same-origin' }).then(function (r) {
      if (r.status === 401) { location.reload(); return null; }
      return r.json();
    }).then(function (d) { if (d) draw(d); }).catch(function () { clearTimeout(timer); timer = setTimeout(refresh, 8000); });
  }

  ['pick', 'shoot'].forEach(function (id) {
    $(id).addEventListener('change', function (e) { add(e.target.files); e.target.value = ''; });
  });
  refresh();
})();
""".encode()

# The script and the stylesheet are asked for with their fingerprint in the address. A proxy or a
# phone may keep them for as long as it likes (some keep them for hours whatever we say): a new
# version has a new address, and the page itself is never kept.
VERSION = hashlib.sha256(CSS + JS).hexdigest()[:12]
