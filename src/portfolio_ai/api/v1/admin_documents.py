"""Admin routes for documents.

Routes stay thin: read the HTTP request, call the service, shape the response.
All extraction logic lives in services/document_extraction.py.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, File, UploadFile

from portfolio_ai.core.config import Settings, get_settings
from portfolio_ai.core.security import require_admin
from portfolio_ai.ingestion.exceptions import FileTooLargeError
from portfolio_ai.schemas.document_extraction import DocumentExtractionResponse
from portfolio_ai.schemas.errors import ErrorResponse
from portfolio_ai.services.document_extraction import extract_document

router = APIRouter(
    prefix="/admin/documents",
    tags=["admin: documents"],
    # Every route in this router requires the admin API key.
    dependencies=[Depends(require_admin)],
)


def _error(description: str) -> dict:
    return {"model": ErrorResponse, "description": description}


@router.post(
    "/extract",
    response_model=DocumentExtractionResponse,
    summary="Extract text from a PDF or DOCX (preview; nothing is stored)",
    responses={
        401: _error("Missing or invalid X-Admin-API-Key"),
        413: _error("File larger than the upload limit"),
        415: _error("Not a PDF or DOCX, or contents don't match the extension"),
        422: _error("Empty, corrupt, encrypted or over-limit document"),
        503: _error("Admin API disabled (no ADMIN_API_KEY configured)"),
    },
)
def extract_document_text(
    file: Annotated[UploadFile, File(description="A .pdf or .docx file")],
    settings: Annotated[Settings, Depends(get_settings)],
) -> DocumentExtractionResponse:
    """Upload a document and get back its extracted, normalised text with page
    numbers (PDF) or section headings (DOCX). Useful for checking how a
    document will be read before it is ingested (Milestone 6)."""
    # Read at most one byte past the limit: enough to know it's too large
    # without loading an arbitrarily large file into memory.
    content = file.file.read(settings.max_upload_size_bytes + 1)
    if len(content) > settings.max_upload_size_bytes:
        raise FileTooLargeError(
            f"The file exceeds the maximum upload size of "
            f"{settings.max_upload_size_mb} MB."
        )

    document = extract_document(content, file.filename, settings)
    return DocumentExtractionResponse.model_validate(document)
