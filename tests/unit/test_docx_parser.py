"""Unit tests for DOCX text extraction."""

import io
import zipfile
from collections.abc import Callable

import pytest
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

from portfolio_ai.ingestion.exceptions import DocumentParsingError
from portfolio_ai.ingestion.parsers import DocxParser
from portfolio_ai.ingestion.parsers.docx_parser import (
    FOOTER_LABEL,
    HEADER_LABEL,
    TEXT_BOX_LABEL,
)


@pytest.fixture
def parser() -> DocxParser:
    return DocxParser(max_uncompressed_bytes=50 * 1024 * 1024)


def test_splits_body_into_sections_at_headings(
    parser: DocxParser, make_docx: Callable
) -> None:
    def build(d) -> None:
        d.add_paragraph("Intro paragraph before any heading")
        d.add_heading("Experience", level=1)
        d.add_paragraph("Data Specialist Intern")
        d.add_heading("Projects", level=2)
        d.add_paragraph("Network Security")

    result = parser.parse(make_docx(build))

    assert [(s.heading, s.text) for s in result.segments] == [
        (None, "Intro paragraph before any heading"),
        ("Experience", "Data Specialist Intern"),
        ("Projects", "Network Security"),
    ]
    assert result.page_count is None
    assert all(s.page_number is None for s in result.segments)


def test_tables_are_extracted_in_document_order(
    parser: DocxParser, make_docx: Callable
) -> None:
    def build(d) -> None:
        d.add_paragraph("Before table")
        table = d.add_table(rows=2, cols=2)
        table.cell(0, 0).text, table.cell(0, 1).text = "Skill", "Level"
        table.cell(1, 0).text, table.cell(1, 1).text = "Python", "Advanced"
        d.add_paragraph("After table")

    text = parser.parse(make_docx(build)).segments[0].text

    assert text == "Before table\nSkill | Level\nPython | Advanced\nAfter table"


def test_merged_table_cells_are_not_repeated(
    parser: DocxParser, make_docx: Callable
) -> None:
    def build(d) -> None:
        table = d.add_table(rows=1, cols=3)
        merged = table.cell(0, 0).merge(table.cell(0, 1))
        merged.text = "Merged"
        table.cell(0, 2).text = "Single"

    assert parser.parse(make_docx(build)).segments[0].text == "Merged | Single"


def test_headers_and_footers_are_extracted(
    parser: DocxParser, make_docx: Callable
) -> None:
    def build(d) -> None:
        d.sections[0].header.paragraphs[0].text = "Ansh Bire | contact details"
        d.sections[0].footer.paragraphs[0].text = "Page footer text"
        d.add_paragraph("Body")

    segments = parser.parse(make_docx(build)).segments

    assert segments[0].heading == HEADER_LABEL
    assert segments[0].text == "Ansh Bire | contact details"
    assert segments[-1].heading == FOOTER_LABEL


def test_text_boxes_are_extracted_once(parser: DocxParser, make_docx: Callable) -> None:
    """Resume templates often put sidebars in text boxes, which Word stores
    twice (modern + legacy fallback). The text must appear exactly once."""
    box_xml = (
        f"<w:txbxContent {nsdecls('w')}><w:p><w:r><w:t>Sidebar: Python, SQL"
        "</w:t></w:r></w:p></w:txbxContent>"
    )

    def build(d) -> None:
        paragraph = d.add_paragraph("Body")
        paragraph._p.append(parse_xml(box_xml))
        paragraph._p.append(parse_xml(box_xml))  # the legacy duplicate

    segments = parser.parse(make_docx(build)).segments
    boxes = [s for s in segments if s.heading == TEXT_BOX_LABEL]

    assert len(boxes) == 1
    assert boxes[0].text == "Sidebar: Python, SQL"


def test_empty_document_produces_no_segments(
    parser: DocxParser, make_docx: Callable
) -> None:
    assert parser.parse(make_docx(lambda d: None)).segments == []


def test_corrupt_docx_is_rejected(parser: DocxParser) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", b"<not valid xml")

    with pytest.raises(DocumentParsingError):
        parser.parse(buffer.getvalue())
