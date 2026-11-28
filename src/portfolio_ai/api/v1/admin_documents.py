"""Admin routes for documents.

Routes stay thin: read the HTTP request, call the services, shape the
response. Extraction lives in services/document_extraction.py; chunking and
embedding in services/document_processing.py; storage in
services/document_ingestion.py.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile, status
from sqlalchemy.orm import Session

from portfolio_ai.ai.embeddings import get_embedding_provider
from portfolio_ai.api.v1.uploads import read_upload
from portfolio_ai.core.config import Settings, get_settings
from portfolio_ai.core.security import require_admin
from portfolio_ai.db.session import get_db_session
from portfolio_ai.repositories import documents as repo
from portfolio_ai.schemas.document_extraction import (
    EMBEDDING_PREVIEW_LENGTH,
    ChunkRead,
    DocumentExtractionResponse,
    EmbeddingInfo,
)
from portfolio_ai.schemas.documents import DocumentDetail, DocumentRead
from portfolio_ai.schemas.errors import ErrorResponse
from portfolio_ai.services.document_extraction import extract_document
from portfolio_ai.services.document_ingestion import (
    DocumentNotFoundError,
    delete_document,
    replace_document_content,
)
from portfolio_ai.services.document_processing import (
    chunk_extracted_document,
    embed_chunks,
)

SessionDep = Annotated[Session, Depends(get_db_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]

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
    be chunked and embedded before it is ingested."""
    content = read_upload(file, settings)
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


@router.get(
    "/{document_id}",
    response_model=DocumentDetail,
    summary="Get a stored document with its chunks",
    responses={404: _error("Document not found")},
)
def get_document(document_id: uuid.UUID, session: SessionDep) -> DocumentDetail:
    document = repo.get_document(session, document_id, with_chunks=True)
    if document is None:
        raise DocumentNotFoundError()
    return DocumentDetail.model_validate(document)


@router.put(
    "/{document_id}",
    response_model=DocumentRead,
    summary="Replace a document's file and re-ingest it (old chunks are replaced "
    "atomically)",
    responses={
        404: _error("Document not found"),
        409: _error("This exact file is already stored as another document"),
        413: _error("File larger than the upload limit"),
        415: _error("Not a PDF or DOCX, or contents don't match the extension"),
        422: _error("Empty, corrupt, encrypted or over-limit document"),
        502: _error("Embedding provider failed"),
        503: _error("Admin API disabled, or embeddings not configured"),
    },
)
def replace_document(
    document_id: uuid.UUID,
    file: Annotated[UploadFile, File(description="A .pdf or .docx file")],
    session: SessionDep,
    settings: SettingsDep,
) -> DocumentRead:
    """Upload a new version of a document. Uploading the identical file
    re-processes it (e.g. after changing chunk settings or the embedding
    model). The document keeps its id, title and type."""
    content = read_upload(file, settings)
    document = replace_document_content(
        session,
        document_id=document_id,
        content=content,
        file_name=file.filename,
        settings=settings,
        provider=get_embedding_provider(settings),
    )
    return DocumentRead.model_validate(document)


@router.delete(
    "/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a document and all its chunks",
    responses={404: _error("Document not found")},
)
def remove_document(document_id: uuid.UUID, session: SessionDep) -> Response:
    delete_document(session, document_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
