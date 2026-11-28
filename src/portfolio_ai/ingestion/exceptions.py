"""Errors raised while validating or extracting text from uploaded documents."""

from portfolio_ai.core.exceptions import AppError


class DocumentError(AppError):
    """Base class for document ingestion errors."""

    status_code = 422
    code = "invalid_document"
    default_message = "The document could not be processed."


class UnsupportedFileTypeError(DocumentError):
    status_code = 415
    code = "unsupported_file_type"
    default_message = "Only PDF (.pdf) and Word (.docx) files are supported."


class FileTooLargeError(DocumentError):
    status_code = 413
    code = "file_too_large"
    default_message = "The uploaded file is too large."


class DocumentLimitExceededError(DocumentError):
    """The file is within the size limit but exceeds another safety limit
    (e.g. too many pages, or a DOCX that expands too much when unzipped)."""

    code = "document_limit_exceeded"
    default_message = "The document exceeds a processing limit."


class EncryptedDocumentError(DocumentError):
    code = "encrypted_document"
    default_message = (
        "The document is password-protected. Remove the password and upload again."
    )


class EmptyDocumentError(DocumentError):
    code = "empty_document"
    default_message = (
        "No extractable text was found. Scanned or image-only documents are "
        "not supported (no OCR)."
    )


class DocumentParsingError(DocumentError):
    """The file has the right type but is corrupt or malformed."""

    code = "invalid_document"
    default_message = "The document is corrupt or could not be read."
