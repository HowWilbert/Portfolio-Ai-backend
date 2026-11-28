# Document Ingestion — Text Extraction

How uploaded PDF and DOCX files are validated and turned into clean text with
location metadata. Implemented in Milestone 4. Chunking (Milestone 5) and
storage (Milestone 6) build on this.

## Pipeline

```
HTTP upload ──► MaxBodySizeMiddleware      reject oversized bodies before they are stored
            ──► route (api/v1/admin_documents.py)
                  read at most limit + 1 bytes
            ──► services/document_extraction.py
                  1. safe_file_name        strip directory parts from the client's name
                  2. check_file_size       empty? over MAX_UPLOAD_SIZE_MB?
                  3. detect_file_type      magic bytes must agree with the extension
                  4. parser.parse          PdfParser | DocxParser  -> raw segments
                  5. normalize_text        per segment
                  6. drop empty segments   none left -> empty_document
            ──► ExtractedDocument (file name, type, size, pages, segments, warnings)
```

| Module | Responsibility |
|---|---|
| `core/middleware.py` | Request body size limit (Content-Length and streamed byte count) |
| `ingestion/validation.py` | File name sanitising, size, type detection, zip-bomb guard |
| `ingestion/parsers/base.py` | `DocumentParser` interface |
| `ingestion/parsers/pdf_parser.py` | PDF extraction (pypdfium2, [ADR-0004](../02-architecture/ADR/0004-pypdfium2-for-pdf-extraction.md)) |
| `ingestion/parsers/docx_parser.py` | DOCX extraction (python-docx) |
| `ingestion/normalize.py` | Text normalisation |
| `ingestion/types.py` | `TextSegment`, `ParsedContent`, `ExtractedDocument` |
| `ingestion/exceptions.py` | Typed errors mapped to API error codes |
| `services/document_extraction.py` | Orchestrates the pipeline; no HTTP knowledge |

## Untrusted input: threats and defences

Uploaded files are untrusted (handoff §7.4).

| Threat | Defence |
|---|---|
| Huge upload filling memory/disk | Middleware rejects a declared `Content-Length` over the limit before reading, and counts streamed bytes for chunked uploads. The route reads at most limit + 1 bytes. |
| Disguised file (`virus.exe` renamed `cv.pdf`) | Type is detected from magic bytes (`%PDF-`, or a ZIP containing `word/document.xml`) and must match the extension. Client `Content-Type` is ignored. |
| Zip bomb (tiny DOCX expanding to gigabytes) | Before parsing, the ZIP's declared uncompressed sizes are summed (max `MAX_DOCX_UNCOMPRESSED_MB`) and entries counted (max 1000). Python's `zipfile` refuses to decompress beyond a member's declared size, so the declared total is a reliable bound. |
| Huge PDF | Page limit `MAX_PDF_PAGES`, checked before extracting any text. |
| XML entity attacks (XXE, "billion laughs") in DOCX | python-docx parses with entity resolution disabled. |
| Path traversal via file name | Directory parts are stripped; the name is only ever used as a label. |
| Concurrency crash in PDFium | PDFium is not thread-safe; all PDFium calls run under one process-wide lock. |
| Prompt injection inside document text | Out of scope for extraction: text is preserved exactly as data. Handled where text reaches the LLM (Milestone 8). |
| Sensitive data in logs | Only file facts are logged (name, type, size, counts), never contents. |

Unauthenticated requests are rejected with 401, but only after FastAPI has
parsed the body; the body-size middleware bounds that cost to the upload limit.

## Parsers

### PDF (`PdfParser`)

- One segment per page, with `page_number` (1-based).
- Pages with no extractable text produce a warning (likely scanned images).
- Errors: password-protected → `encrypted_document`; corrupt → `invalid_document`;
  over page limit → `document_limit_exceeded`.

### DOCX (`DocxParser`)

Extraction order:

1. **Page headers** (segment heading `Page header`) — resumes often keep name
   and contact details here. Headers linked to a previous section are skipped.
2. **Body**, split into sections at each `Title` / `Heading N` paragraph; the
   heading text becomes the segment's `heading`. Paragraphs and **tables** are
   kept in document order; table rows become `cell | cell | cell`, with merged
   cells output once.
3. **Text boxes** (segment heading `Text boxes`) — common in resume templates
   but invisible to python-docx's normal API; read from `<w:txbxContent>`
   elements, de-duplicated (Word stores each box twice).
4. **Page footers** (segment heading `Page footer`).

DOCX has no fixed pages, so `page_number` is always null.

## Normalisation (`normalize_text`)

Applied to every segment's text and heading. Idempotent.

| Step | Example |
|---|---|
| Unicode NFKC | ligature "ﬁ" → "fi"; non-breaking space (U+00A0) → space; full-width letters → ASCII |
| Remove control (Cc) and format (Cf) characters, except newline | zero-width space (U+200B) and soft hyphen (U+00AD) removed |
| Line endings | `\r\n`, `\r` → `\n` |
| Horizontal whitespace | runs of spaces/tabs → one space; lines trimmed |
| Bullets | leading `•`, `◦`, `▪`, `–`, … → `- `; a bullet alone on its line is dropped |
| Blank lines | 3+ newlines → one blank line |

Deliberately **not** done: joining PDF lines into paragraphs, removing
end-of-line hyphens (would corrupt "end-to-end"), changing case.

## Configuration

| Setting | Default | Purpose |
|---|---|---|
| `MAX_UPLOAD_SIZE_MB` | 10 | Maximum upload size |
| `MAX_PDF_PAGES` | 100 | Maximum PDF pages |
| `MAX_DOCX_UNCOMPRESSED_MB` | 50 | Maximum total uncompressed DOCX contents |
| `ADMIN_API_KEY` | unset (disabled) | Required for the admin upload endpoint |

## Known limitations

- **No OCR:** scanned / image-only PDFs yield no text (`empty_document`, or
  per-page warnings).
- **NFKC side effects:** superscripts and similar characters are flattened
  ("R²" → "R2").
- **PDF layout:** text follows PDFium's reading order; multi-column layouts
  may interleave columns. No heading detection for PDFs.
- **DOCX:** nested tables inside table cells, footnotes, comments and
  embedded objects are not extracted.
- **Legacy formats:** `.doc` is rejected with a "save as .docx" message.
