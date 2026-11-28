"""Integration tests for POST /api/v1/admin/documents/extract.

These go through the whole HTTP stack (middleware, auth, routing, error
handlers) but need no database.
"""

from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient

from portfolio_ai.main import create_app

URL = "/api/v1/admin/documents/extract"
TEST_KEY = "test-admin-key-0123456789abcdefghijkl"  # matches conftest default
AUTH = {"X-Admin-API-Key": TEST_KEY}
PDF_TYPE = "application/pdf"
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@pytest.fixture
def make_client(make_settings: Callable) -> Iterator[Callable[..., TestClient]]:
    """Build a client for an app with specific settings."""
    clients: list[TestClient] = []

    def _make(**overrides) -> TestClient:
        client = TestClient(create_app(make_settings(**overrides)))
        clients.append(client)
        return client

    yield _make
    for client in clients:
        client.close()


@pytest.fixture
def api(make_client: Callable) -> TestClient:
    return make_client()


def _assert_error(response, status: int, code: str) -> None:
    assert response.status_code == status
    body = response.json()
    assert set(body) == {"error"}
    assert body["error"]["code"] == code
    assert body["error"]["message"]


# ---------- success ----------
def test_extracts_pdf(api: TestClient, make_pdf: Callable) -> None:
    content = make_pdf(["Ansh Bire\nPython, SQL", "Projects"])

    response = api.post(
        URL, headers=AUTH, files={"file": ("cv.pdf", content, PDF_TYPE)}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["file_name"] == "cv.pdf"
    assert body["file_type"] == "pdf"
    assert body["page_count"] == 2
    assert body["segments"][0] == {
        "page_number": 1,
        "heading": None,
        "text": "Ansh Bire\nPython, SQL",
    }
    assert body["warnings"] == []


def test_extracts_docx(api: TestClient, make_docx: Callable) -> None:
    def build(d) -> None:
        d.add_heading("Experience", level=1)
        d.add_paragraph("Data Specialist Intern")

    response = api.post(
        URL, headers=AUTH, files={"file": ("cv.docx", make_docx(build), DOCX_TYPE)}
    )

    assert response.status_code == 200
    assert response.json()["segments"][0]["heading"] == "Experience"


def test_content_type_header_is_not_trusted(
    api: TestClient, make_pdf: Callable
) -> None:
    """A real PDF labelled with a wrong Content-Type is still accepted:
    the file's bytes decide, not the client's label."""
    response = api.post(
        URL, headers=AUTH, files={"file": ("cv.pdf", make_pdf(["Hi"]), "text/plain")}
    )

    assert response.status_code == 200


# ---------- authentication ----------
def test_missing_key_is_rejected(api: TestClient, make_pdf: Callable) -> None:
    response = api.post(URL, files={"file": ("cv.pdf", make_pdf(["Hi"]), PDF_TYPE)})

    _assert_error(response, 401, "invalid_admin_key")


def test_wrong_key_is_rejected(api: TestClient, make_pdf: Callable) -> None:
    response = api.post(
        URL,
        headers={"X-Admin-API-Key": "wrong" * 10},
        files={"file": ("cv.pdf", make_pdf(["Hi"]), PDF_TYPE)},
    )

    _assert_error(response, 401, "invalid_admin_key")


def test_admin_api_disabled_without_configured_key(
    make_client: Callable, make_pdf: Callable
) -> None:
    api = make_client(admin_api_key=None)

    response = api.post(
        URL, headers=AUTH, files={"file": ("cv.pdf", make_pdf(["Hi"]), PDF_TYPE)}
    )

    _assert_error(response, 503, "admin_api_disabled")


# ---------- invalid uploads ----------
def test_unsupported_type(api: TestClient) -> None:
    response = api.post(
        URL, headers=AUTH, files={"file": ("notes.txt", b"hello", "text/plain")}
    )

    _assert_error(response, 415, "unsupported_file_type")


def test_disguised_file(api: TestClient) -> None:
    response = api.post(
        URL, headers=AUTH, files={"file": ("cv.pdf", b"MZ\x90 exe", PDF_TYPE)}
    )

    _assert_error(response, 415, "unsupported_file_type")


def test_file_too_large(make_client: Callable, make_pdf: Callable) -> None:
    api = make_client(max_upload_size_mb=1)
    content = make_pdf(["Hi"]) + b"\0" * (2 * 1024 * 1024)

    response = api.post(
        URL, headers=AUTH, files={"file": ("cv.pdf", content, PDF_TYPE)}
    )

    _assert_error(response, 413, "file_too_large")


def test_file_just_over_limit_within_multipart_overhead(
    make_client: Callable, make_pdf: Callable
) -> None:
    """Slightly over the limit passes the middleware's allowance for multipart
    overhead, so the route's own exact check must catch it."""
    api = make_client(max_upload_size_mb=1)
    content = make_pdf(["Hi"])
    content += b"\0" * (1024 * 1024 + 10 - len(content))

    response = api.post(
        URL, headers=AUTH, files={"file": ("cv.pdf", content, PDF_TYPE)}
    )

    _assert_error(response, 413, "file_too_large")


def test_encrypted_pdf(api: TestClient, make_encrypted_pdf: Callable) -> None:
    response = api.post(
        URL, headers=AUTH, files={"file": ("cv.pdf", make_encrypted_pdf(), PDF_TYPE)}
    )

    _assert_error(response, 422, "encrypted_document")


def test_scanned_pdf_with_no_text(api: TestClient, make_pdf: Callable) -> None:
    response = api.post(
        URL, headers=AUTH, files={"file": ("scan.pdf", make_pdf([""]), PDF_TYPE)}
    )

    _assert_error(response, 422, "empty_document")


def test_too_many_pages(make_client: Callable, make_pdf: Callable) -> None:
    api = make_client(max_pdf_pages=2)

    response = api.post(
        URL,
        headers=AUTH,
        files={"file": ("cv.pdf", make_pdf(["a", "b", "c"]), PDF_TYPE)},
    )

    _assert_error(response, 422, "document_limit_exceeded")


def test_missing_file_field(api: TestClient) -> None:
    response = api.post(URL, headers=AUTH)

    _assert_error(response, 422, "validation_error")
    assert response.json()["error"]["details"][0]["location"] == ["body", "file"]


# ---------- framework errors use the same format ----------
def test_unknown_route_uses_standard_error_format(api: TestClient) -> None:
    _assert_error(api.get("/does-not-exist"), 404, "not_found")


def test_wrong_method_uses_standard_error_format(api: TestClient) -> None:
    # (GET .../documents/extract now matches GET .../documents/{document_id}
    # and fails UUID validation, so /health is used for a pure 405.)
    _assert_error(api.post("/health"), 405, "method_not_allowed")


def test_openapi_documents_admin_key_security(api: TestClient) -> None:
    schema = api.get("/openapi.json").json()

    assert "AdminApiKey" in schema["components"]["securitySchemes"]
    assert "422" in schema["paths"][URL]["post"]["responses"]


# ---------- chunk / embed previews (Milestone 5) ----------
def _long_pdf(make_pdf: Callable) -> bytes:
    lines = [
        f"Line {i}: built data pipelines and APIs for project {i}." for i in range(80)
    ]
    return make_pdf(["\n".join(lines[:40]), "\n".join(lines[40:])])


def test_plain_extract_has_no_chunks(api: TestClient, make_pdf: Callable) -> None:
    response = api.post(
        URL, headers=AUTH, files={"file": ("cv.pdf", make_pdf(["Hi"]), PDF_TYPE)}
    )

    assert response.json()["chunks"] is None
    assert response.json()["embedding"] is None


def test_chunk_preview(make_client: Callable, make_pdf: Callable) -> None:
    api = make_client(chunk_max_tokens=150, chunk_overlap_tokens=20)

    response = api.post(
        f"{URL}?chunk=true",
        headers=AUTH,
        files={"file": ("cv.pdf", _long_pdf(make_pdf), PDF_TYPE)},
    )

    assert response.status_code == 200
    chunks = response.json()["chunks"]
    assert len(chunks) > 2
    assert {c["page_number"] for c in chunks} == {1, 2}
    assert all(c["token_count"] <= 150 for c in chunks)
    assert all(c["embedding_preview"] is None for c in chunks)
    assert response.json()["embedding"] is None


def test_embed_preview_with_fake_provider(
    make_client: Callable, make_pdf: Callable
) -> None:
    api = make_client(embedding_provider="fake", embedding_dimensions=64)

    response = api.post(
        f"{URL}?embed=true",
        headers=AUTH,
        files={"file": ("cv.pdf", _long_pdf(make_pdf), PDF_TYPE)},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["embedding"] == {
        "provider": "fake",
        "model": "fake-hashing",
        "dimensions": 64,
    }
    assert body["chunks"]  # embed implies chunk
    assert all(len(c["embedding_preview"]) == 8 for c in body["chunks"])


def test_embed_without_provider_key_is_a_clear_error(
    make_client: Callable, make_pdf: Callable
) -> None:
    api = make_client(embedding_provider="voyage", voyage_api_key=None)

    response = api.post(
        f"{URL}?embed=true",
        headers=AUTH,
        files={"file": ("cv.pdf", make_pdf(["Hi"]), PDF_TYPE)},
    )

    _assert_error(response, 503, "embedding_not_configured")
