# ADR-0004: pypdfium2 instead of PyMuPDF for PDF text extraction

- **Status:** Accepted
- **Date:** 2026-11-28

## Context

The handoff's initial technology table lists **PyMuPDF** for PDF extraction.
Before implementing Milestone 4 we checked the licences of the candidate
libraries:

| Library | Licence |
|---|---|
| PyMuPDF 2.2 | **AGPL-3.0**, or a paid commercial licence from Artifex |
| pypdfium2 5.15 | BSD-3-Clause / Apache-2.0 (permissive) |
| python-docx 1.2 (DOCX) | MIT |

AGPL-3.0 is a strong copyleft licence that also covers network use: running
Portfolio AI as a web service that includes PyMuPDF would oblige us to offer
the complete source code of the whole application to its users under the
AGPL, unless a commercial licence is purchased. The product goal is "a real
product that could eventually be used by HR teams", which may require keeping
the source private or selling the product.

Our requirement is plain text per page from text-based PDFs (resumes, project
reports), plus page numbers for citations.

## Decision

Use **pypdfium2** (Python bindings for PDFium, the PDF engine in Chrome) for
PDF text extraction. Keep **python-docx** for DOCX.

The parser is isolated behind the `DocumentParser` interface
(`ingestion/parsers/base.py`), so the PDF library can be replaced by changing
one module.

## Alternatives considered

- **PyMuPDF (as originally agreed).** Excellent extraction and rich layout
  data (fonts, blocks) that could help detect headings. Rejected because of the
  AGPL obligation described above; would be reconsidered if the project
  commits permanently to open source or buys a commercial licence.
- **pypdf.** Permissive and pure Python, but noticeably weaker text
  extraction on complex layouts and slower on large documents. (Used only as a
  development dependency to generate encrypted test PDFs.)
- **pdfplumber / pdfminer.six.** Permissive with good layout analysis, but
  much slower; their extra layout features aren't needed yet.

## Consequences

**Easier**

- No copyleft obligations from PDF extraction; the product can be licensed freely.
- Fast, well-maintained engine with prebuilt wheels for macOS and Linux.

**Harder / to watch**

- **PDFium is not thread-safe.** FastAPI runs synchronous endpoints in a
  thread pool, so all PDFium calls are serialised with a process-wide lock
  (`pdf_parser.py`). Concurrent PDF uploads are processed one at a time. If
  this becomes a bottleneck, move extraction to a separate worker process.
- Fewer layout features than PyMuPDF: no font-based heading detection for
  PDFs. Revisit if chunking quality (Milestone 5) suffers from missing
  structure.
- Passwords are detected by matching PDFium's error message text
  ("password"), which could change between versions; covered by a unit test.
