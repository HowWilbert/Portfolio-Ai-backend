"""Admin routes for documents.

Routes stay thin: read the HTTP request, call the services, shape the
response. Extraction lives in services/document_extraction.py; chunking and
embedding in services/document_processing.py.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, UploadFile

from portfolio_ai.ai.embeddings import get_embedding_provider
from portfolio_ai.core.config import Settings, get_settings
from portfolio_ai.core.security import require_admin
from portfolio_ai.ingestion.exceptions import FileTooLargeError
from portfolio_ai.schemas.document_extraction import (
    EMBEDDING_PREVIEW_LENGTH,
    ChunkRead,
    DocumentExtractionResponse,
    EmbeddingInfo,
)
from portfolio_ai.schemas.errors import ErrorResponse
from portfolio_ai.services.document_extraction import extract_document
from portfolio_ai.services.document_processing import (
    chunk_extracted_document,
    embed_chunks,
)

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
    summary="Extract text from a PDF or DOCX, optionally chunk and embed it "
    "(preview; nothing is stored)",
    responses={
        401: _error("Missing or invalid X-Admin-API-Key"),
        413: _error("File larger than the upload limit"),
        415: _error("Not a PDF or DOCX, or contents don't match the extension"),
        422: _error("Empty, corrupt, encrypted or over-limit document"),
        502: _error("Embedding provider failed (embed=true)"),
        503: _error("Admin API disabled, or embeddings not configured (embed=true)"),
    },
)
def extract_document_text(
    file: Annotated[UploadFile, File(description="A .pdf or .docx file")],
    settings: Annotated[Settings, Depends(get_settings)],
    chunk: Annotated[
        bool, Query(description="Also split the text into retrieval chunks")
    ] = False,
    embed: Annotated[
        bool,
        Query(
            description="Also embed each chunk (implies chunk=true; calls the "
            "embedding provider)"
        ),
    ] = False,
) -> DocumentExtractionResponse:
    """Upload a document and get back its extracted, normalised text with page
    numbers (PDF) or section headings (DOCX). Optionally preview how it will
    be chunked and embedded before it is ingested (Milestone 6)."""
    # Read at most one byte past the limit: enough to know it's too large
    # without loading an arbitrarily large file into memory.
    content = file.file.read(settings.max_upload_size_bytes + 1)
    if len(content) > settings.max_upload_size_bytes:
        raise FileTooLargeError(
            f"The file exceeds the maximum upload size of "
            f"{settings.max_upload_size_mb} MB."
        )

    document = extract_document(content, file.filename, settings)
    response = DocumentExtractionResponse.model_validate(document)
    if not (chunk or embed):
        return response

    chunks = chunk_extracted_document(document, settings)
    previews: list[list[float] | None] = [None] * len(chunks)
    if embed:
        provider = get_embedding_provider(settings)
        embedded = embed_chunks(document, chunks, provider)
        previews = [item.vector[:EMBEDDING_PREVIEW_LENGTH] for item in embedded]
        response.embedding = EmbeddingInfo(
            provider=provider.name, model=provider.model, dimensions=provider.dimensions
        )

    response.chunks = [
        ChunkRead(
            index=c.index,
            text=c.text,
            token_count=c.token_count,
            page_number=c.page_number,
            heading=c.heading,
            embedding_preview=preview,
        )
        for c, preview in zip(chunks, previews, strict=True)
    ]
    return response
