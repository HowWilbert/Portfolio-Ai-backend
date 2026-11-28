"""Admin routes for candidates and their documents."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, UploadFile, status
from sqlalchemy.orm import Session

from portfolio_ai.ai.embeddings import get_embedding_provider
from portfolio_ai.api.v1.uploads import read_upload
from portfolio_ai.core.config import Settings, get_settings
from portfolio_ai.core.security import require_admin
from portfolio_ai.db.session import get_db_session
from portfolio_ai.models.enums import DocumentType
from portfolio_ai.repositories import documents as repo
from portfolio_ai.schemas.documents import CandidateSummary, DocumentRead
from portfolio_ai.schemas.errors import ErrorResponse
from portfolio_ai.services.document_ingestion import (
    CandidateNotFoundError,
    ingest_document,
)

router = APIRouter(
    prefix="/admin/candidates",
    tags=["admin: candidates"],
    dependencies=[Depends(require_admin)],
)

SessionDep = Annotated[Session, Depends(get_db_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


def _error(description: str) -> dict:
    return {"model": ErrorResponse, "description": description}


@router.get("", response_model=list[CandidateSummary], summary="List candidates")
def list_candidates(session: SessionDep) -> list[CandidateSummary]:
    return [CandidateSummary.model_validate(c) for c in repo.list_candidates(session)]


@router.post(
    "/{candidate_id}/documents",
    response_model=DocumentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Ingest a document: extract, chunk, embed and store it",
    responses={
        401: _error("Missing or invalid X-Admin-API-Key"),
        404: _error("Candidate not found"),
        409: _error("This exact file was already ingested for the candidate"),
        413: _error("File larger than the upload limit"),
        415: _error("Not a PDF or DOCX, or contents don't match the extension"),
        422: _error("Empty, corrupt, encrypted or over-limit document"),
        502: _error("Embedding provider failed"),
        503: _error("Admin API disabled, or embeddings not configured"),
    },
)
def upload_document(
    candidate_id: uuid.UUID,
    file: Annotated[UploadFile, File(description="A .pdf or .docx file")],
    session: SessionDep,
    settings: SettingsDep,
    document_type: Annotated[DocumentType, Form()] = DocumentType.OTHER,
    title: Annotated[
        str | None, Form(max_length=300, description="Defaults to the file name")
    ] = None,
) -> DocumentRead:
    """Store a document so it can be searched. Nothing is stored if any step
    fails (e.g. the embedding provider is unavailable)."""
    content = read_upload(file, settings)
    document = ingest_document(
        session,
        candidate_id=candidate_id,
        content=content,
        file_name=file.filename,
        document_type=document_type,
        title=title,
        settings=settings,
        provider=get_embedding_provider(settings),
    )
    return DocumentRead.model_validate(document)


@router.get(
    "/{candidate_id}/documents",
    response_model=list[DocumentRead],
    summary="List a candidate's documents",
    responses={404: _error("Candidate not found")},
)
def list_candidate_documents(
    candidate_id: uuid.UUID, session: SessionDep
) -> list[DocumentRead]:
    if repo.get_candidate(session, candidate_id) is None:
        raise CandidateNotFoundError()
    return [
        DocumentRead.model_validate(d)
        for d in repo.list_documents(session, candidate_id)
    ]
