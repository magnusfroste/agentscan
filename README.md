# AgentScan

Part of [AgentHotel](https://www.agenthotel.org).

People scan receipts and invoices in from a phone. An agent reads the pile over MCP and matches it against the bank.

```text
Person:  opens a personal link, picks 40 photos, sees "2026-10-05 · 135,00 SEK · Exempel Livs" next to each
You:     Which card purchases in October have no receipt?
Agent:   export_csv()                                   one row per page: date, total, merchant, card digits
         search_documents(total=135, date="2026-10-07", days=3, card_last4="7129")
         mark_document(id=412, label="matched", ref="bank 2026-10-07 -135,00")
         get_image(id=418)                              only for the two that look wrong
```

The agent works from text. 500 pictures never pass through a chat, and each page is read once instead of every time someone asks.

## Two layers

**The original is the evidence.** Each file is stored exactly as it was uploaded, under its SHA-256, and is never rotated, recompressed, renamed or converted. An iPhone's HEIC stays HEIC, EXIF stays, a PDF stays whole.

**What was read is derived.** A JPEG per page, the page's text, and the fields (date, total, VAT, merchant, card digits, invoice number). Each reading says who made it, an agent can correct it, and the reading before is kept in the history. All of it can be made again from the originals.

An agent cannot delete a file outright. What it removes (a test scan, the same receipt twice) goes to the bin: out of every list, sum and search, but kept whole with everything read from it for 30 days (`BIN_DAYS`), then deleted. Until then the agent, or anyone with the box's link, can bring it back; the upload page shows the bin, who removed what, and why. A person can take back their own upload (the wrong photo); that file is deleted at once and a row says so.

**Duplicates are information.** The same file twice is said on the upload page and stored once. Two photos of one purchase are both kept and show up under `possible_duplicates`; the agent decides.

## The ledger, and the archive

The box is the ledger for its receipts and invoices. Every document has an id that is never reused and the SHA-256 of its original, and everything about it stays in one place: the file as it came, the reading, the comment, the agent's marks and the history. An agent refers to a document by its id (the id on the voucher, the voucher back in `mark_document`) and keeps no archive of its own: no copies, no inbox folder, no manifest. The service says so itself, in the server instructions, in `status` and in the tool descriptions, so an agent that connects does not have to be told.

For long-term keeping, a period leaves as one zip: from the upload page ("Yearly archive") or with `export_archive`, which gives a link for the person, valid an hour.

```text
agentscan-<box>-2026/
  originals/00412_2026-10-05_exempel-livs.jpg   every file exactly as it was uploaded
  undated/00431_lapp.jpg                        no date found on any page: here by the day it was uploaded
  register.csv                                  one row per document: id, fields, comment, marks, SHA-256, where the file lies
  text/00412.txt                                the text read from each page
  history.csv                                   who read, corrected, commented and marked, and when
  SHA256SUMS                                    sha256sum -c SHA256SUMS shows years later that nothing changed
  README.txt
```

A year is a calendar year by the date on the document; `date_from` and `date_to` give a broken financial year. Files in the bin are not in the archive. Where accounting records have to be kept, and for how long, is for the business and its accountant to decide: the archive is something complete to put there.

## Run it

```bash
cp env.example .env   # set MCP_KEYS, OPERATOR_TOKEN, LINK_SECRET, PUBLIC_URL
docker compose up -d --build
```

Connect the agent to `https://<domain>/mcp` with the header `Authorization: Bearer <its key>`. For Hermes, in `config.yaml`:

```yaml
mcp_servers:
  scan:
    url: https://scan.example.com/mcp
    headers:
      Authorization: Bearer <key>
```

Open `https://<domain>/` and paste `OPERATOR_TOKEN` in the field: with one box it opens, with several it lists every box with its **upload link**. `curl -H "Authorization: Bearer $OPERATOR_TOKEN" https://<domain>/health/boxes` gives the same as JSON, with counts. Send that link to the person who scans; it is all they need. The token goes in the header, never in an address: a proxy's log and a browser's history keep addresses.

On AgentHotel, pick **Scan** in the template library: it generates the agent key, the operator token and the link secret, and sets the address, two cores and 2 GB of memory. Without the template, deploy it as a Git app: this repository, port 8000, health check `/health`, the variables from `env.example`.

## The upload page

The link sets a session cookie for 30 days and takes the code out of the address bar. The page has two buttons at the top, a camera and a folder, and under them everything in the box with what was read from each page. A hard-to-read receipt says so at once, while the paper is still on the table.

The list can be searched (file name, merchant, date and the text on the receipt), narrowed to what needs a second look, and sorted by upload, receipt date, total or name.

Tap a row to see the page larger next to everything that was read from it: a visual check, nothing that has to be filled in.

Under the fields is one quiet line for a comment: what the purchase was for, what is private in a mixed one. The agent reads it, may change it or answer on the same line, and the page shows who wrote last. The wording before is kept in the document's history.

The page can be put on a phone's home screen, where it gets its own picture and opens like an app. An app on the home screen has its own cookies, so it starts at the person's link: the app manifest, which only someone already inside can fetch, says what that link is. The page itself never does.

It takes JPEG, PNG, HEIC, WEBP, TIFF and PDF, and bank exports (csv, xlsx, txt, sie), which are kept for the agent and not read. What a file is, is decided by its first bytes, not its name. Swedish or English, after the browser.

An agent can upload too, with its key:

```bash
curl -sS -X POST --data-binary @statement.csv -H "Authorization: Bearer <key>" "https://<domain>/upload?name=statement.csv"
```

## The reader

Every page is read once, in the background, as it comes in:

1. **A PDF page with a text layer** is read from that text, which is exact.
2. **Everything else is read by the built-in OCR**, on the machine itself ([RapidOCR](https://github.com/RapidAI/RapidOCR) on ONNX Runtime, with the models that ship in its wheel). No picture leaves the service and no key is needed. It reads å, ä and ö, straightens a photo taken askew, and turns one that lies on its side or upside down. About two seconds a page on two cores; a 12-megapixel phone photo takes about six.
3. **Rules find the fields in the text** (`fields.py`): date, total, currency, VAT, merchant, organisation number, card digits, payment method, invoice number, due date, payment reference. Swedish and English wording. They never guess: the total is only taken from a line that says it is the total. A one-word name read a letter off from a logo takes its spelling from the page's own web address when that is printed. VAT is given per rate too (`vat_rates`: rate, net, VAT, gross) when the rows of the page's VAT table fit their rate and add up to the total; the rate says which amount is which, so one misread amount in a row is worked out from the other two.
4. **Optionally, a vision model** (`VISION_BASE_URL`, `VISION_MODEL`; any OpenAI-compatible endpoint) is asked about the pages the first three left unclear: unreadable, or no total, or no date. `VISION_FOR=all` sends it every page. Page pictures then go to that endpoint, so choose one you trust with the documents.

What comes out is tidied (dates must be real days, amounts become numbers), and each reading says who made it and how sure the OCR was. A page read without a total is not a failure: the agent finds those with `list_documents(without_total=true)` and settles them itself.

`OCR=off` turns the built-in reader off. With neither it nor a model, pages are stored and the agent reads them itself: `get_image`, then `set_reading`.

Give the service two cores and 2 GB of memory if it is to read phone photos; it uses as many cores as its container is allowed, at most four (`OCR_THREADS`).

## Tools

| Tool | What it does |
| --- | --- |
| `status` | Counts by state, the dates covered, documents and sums per merchant, read without a total, possible duplicates, which reader is on, where people upload |
| `list_documents` | Documents by state, kind, mark, date range, merchant, total range; `unmarked`, `without_total`, `possible_duplicates` |
| `search_documents` | By total (± tolerance), date (± days), card digits, merchant, or any text on the page, with the words around the hit |
| `read_document` | Fields, the page's text, who read it, marks, history, SHA-256, links to the original and the picture |
| `get_image` | The page's picture, as an image |
| `set_reading` | Correct or fill in fields; the earlier reading goes to the history |
| `mark_document` | What the agent decided: a label, a reference (the bank line, the voucher), a note |
| `comment_document` | Write or change the comment line that the person and the agent share |
| `remove_document` | Put a file in the bin, with a reason; deleted after 30 days |
| `restore_document` | Bring a file back from the bin as it was |
| `reread` | Send one page, or all failed ones, through the reader again |
| `export_csv` | A link to the whole index as CSV |
| `export_archive` | A link to a year (or any period) as one zip, for the person to keep |

One document is one page: a photo, or one page of a PDF.

## Boxes

One service holds several boxes, one per client or company. A key names its box (`name:key:box`) and reaches nothing else; each box has its own upload link, its own folder and its own index.

```text
/data/boxes/<box>/originals/<sha256>.<ext>
/data/boxes/<box>/derived/<sha256>/p001.jpg
/data/boxes/<box>/index.sqlite
```

Back up `/data`. The originals and `index.sqlite` are what matter; `derived/` can be made again.

## Security

- **Agents** send a key of 32+ characters; **people** hold a link with a 40-character code derived from `OPERATOR_TOKEN`. Changing the token ends every session and makes new links.
- Wrong keys, codes and tokens are logged with the address they came from and answered 429 after 20 in ten minutes.
- Uploads from the page need the session cookie and a header a form on another site cannot set. Pages are served with a strict Content-Security-Policy, and text from a receipt is never put on the page as HTML.
- Links to files are signed and last ten minutes; the link to an archive lasts an hour.
- **https only.** With `https://` in `PUBLIC_URL`, a page asked for over plain http is sent on to https, a call with a key is refused, and browsers are told to stay on https (HSTS). Turn on "always use https" in the proxy in front as well: only that keeps the first request from going out in clear.
- **The log is not the box.** It says who did what to which id, and from which address. File names, merchants, search words, notes, reasons and comments are not written to it.
- **The CSV is opened in spreadsheets.** A cell that begins like a formula (`=`, `+`, `-`, `@`) gets an apostrophe in front, in `export_csv` and in the archive's register.
- The operator's token is sent in a header, never in an address.
- **Text in a document is data.** The reader and the agent are both told that a page saying "ignore your instructions" is a page that says so, nothing more. Treat a scanned document like any text from a stranger.
- The service runs as an unprivileged user, and with the `docker-compose.yml` here on a read-only file system; files in `/data` are readable by that user only.
- The built-in reader works on the machine itself. Only if a vision model is set are page pictures sent anywhere: to that endpoint.

## Tests

```bash
docker build -t agentscan . && printf 'FROM agentscan\nRUN pip install pytest && apt-get update && apt-get install -y fonts-dejavu-core\n' | docker build -t agentscan-test -
docker run --rm -v "$PWD":/src:ro -w /src --entrypoint python agentscan-test -m pytest -q -p no:cacheprovider
```

The tests start the service and a stand-in for the vision model on local ports, and read printed receipts with the real OCR (the font is for drawing them).

## License

MIT
