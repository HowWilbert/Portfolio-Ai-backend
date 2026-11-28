"""Word (.docx) text extraction using python-docx.

What is extracted, in this order:
1. Page headers (often where resumes put name and contact details).
2. The body: paragraphs AND tables, in document order, split into sections
   at each Heading/Title paragraph.
3. Text boxes, which many resume templates use for sidebars and which
   python-docx's normal API does not expose.
4. Page footers.

DOCX is a flowing format with no fixed pages, so segments carry section
headings rather than page numbers.

Security: python-docx parses XML with entity resolution disabled, preventing
XML entity attacks. The archive is checked for zip bombs before parsing.
"""

import io
import zipfile

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph
from lxml.etree import XMLSyntaxError

from portfolio_ai.ingestion.exceptions import DocumentParsingError
from portfolio_ai.ingestion.types import FileType, ParsedContent, TextSegment
from portfolio_ai.ingestion.validation import check_docx_archive

HEADER_LABEL = "Page header"
FOOTER_LABEL = "Page footer"
TEXT_BOX_LABEL = "Text boxes"


def _is_heading(paragraph: Paragraph) -> bool:
    style_name = paragraph.style.name if paragraph.style is not None else ""
    return style_name == "Title" or style_name.startswith("Heading")


def _table_text(table: Table) -> str:
    """One line per row, cells separated by " | ".

    Merged cells appear repeatedly in python-docx's row.cells, so each
    underlying cell element is only output once per row.
    """
    lines = []
    for row in table.rows:
        seen = set()
        cells = []
        for cell in row.cells:
            if id(cell._tc) in seen:
                continue
            seen.add(id(cell._tc))
            if cell.text.strip():
                cells.append(cell.text.strip())
        if cells:
            lines.append(" | ".join(cells))
    return "\n".join(lines)


def _block_texts(container) -> list[str]:
    """Text of paragraphs and tables in a header/footer, in order."""
    texts = []
    for block in container.iter_inner_content():
        text = block.text if isinstance(block, Paragraph) else _table_text(block)
        if text.strip():
            texts.append(text)
    return texts


class DocxParser:
    file_type = FileType.DOCX

    def __init__(self, max_uncompressed_bytes: int) -> None:
        self.max_uncompressed_bytes = max_uncompressed_bytes

    def parse(self, content: bytes) -> ParsedContent:
        check_docx_archive(content, self.max_uncompressed_bytes)

        try:
            document = Document(io.BytesIO(content))
        except (zipfile.BadZipFile, KeyError, ValueError, XMLSyntaxError) as exc:
            raise DocumentParsingError() from exc

        segments: list[TextSegment] = []

        headers, footers = self._headers_and_footers(document)
        if headers:
            segments.append(TextSegment(text="\n".join(headers), heading=HEADER_LABEL))

        segments.extend(self._body_sections(document))

        text_boxes = self._text_boxes(document)
        if text_boxes:
            segments.append(
                TextSegment(text="\n".join(text_boxes), heading=TEXT_BOX_LABEL)
            )

        if footers:
            segments.append(TextSegment(text="\n".join(footers), heading=FOOTER_LABEL))

        return ParsedContent(segments=segments, page_count=None)

    @staticmethod
    def _body_sections(document) -> list[TextSegment]:
        """Split the body into sections, starting a new one at each heading."""
        sections: list[TextSegment] = []
        heading: str | None = None
        lines: list[str] = []

        def close_section() -> None:
            if lines:
                sections.append(TextSegment(text="\n".join(lines), heading=heading))

        for block in document.iter_inner_content():
            if isinstance(block, Paragraph):
                if _is_heading(block) and block.text.strip():
                    close_section()
                    heading, lines = block.text.strip(), []
                elif block.text.strip():
                    lines.append(block.text)
            else:
                table_text = _table_text(block)
                if table_text:
                    lines.append(table_text)

        close_section()
        return sections

    @staticmethod
    def _headers_and_footers(document) -> tuple[list[str], list[str]]:
        """Unique header and footer text across all document sections.

        A section that inherits ("is linked to") the previous section's header
        has the same content, so duplicates are skipped.
        """
        headers: list[str] = []
        footers: list[str] = []
        for section in document.sections:
            for part, collected in (
                (section.header, headers),
                (section.footer, footers),
            ):
                if part.is_linked_to_previous:
                    continue
                for text in _block_texts(part):
                    if text not in collected:
                        collected.append(text)
        return headers, footers

    @staticmethod
    def _text_boxes(document) -> list[str]:
        """Text inside text boxes (<w:txbxContent>) anywhere in the body.

        Word often stores each text box twice (a modern version and a legacy
        fallback for old readers), so identical text is only kept once.
        """
        texts: list[str] = []
        for box in document.element.body.iter(qn("w:txbxContent")):
            paragraphs = [
                "".join(node.text or "" for node in p.iter(qn("w:t")))
                for p in box.iter(qn("w:p"))
            ]
            text = "\n".join(p for p in paragraphs if p.strip())
            if text and text not in texts:
                texts.append(text)
        return texts
