"""qaechi-contracts: the messages and API shapes shared by every Qaechi module.

    from qaechi.contracts import JobMessage, ResultEvent, Topics

The JSON Schemas for other languages ship in this package (`qaechi/contracts/schemas/v1/`) and
are published at https://github.com/qaechi/qaechi-contracts/tree/main/qaechi/contracts/schemas.
"""

from .models import (
    ERROR_CODES,
    SPEC_VERSION,
    Extraction,
    FieldSpec,
    FieldValue,
    JobMessage,
    JobRequest,
    LineItem,
    Provenance,
    QuoteCheck,
    ResultEvent,
    SecurityReport,
)
from .topics import Headers, Topics, schema_path

__version__ = "1.3.0"  # x-release-please-version

__all__ = [
    "ERROR_CODES",
    "SPEC_VERSION",
    "Extraction",
    "FieldSpec",
    "FieldValue",
    "Headers",
    "JobMessage",
    "JobRequest",
    "LineItem",
    "Provenance",
    "QuoteCheck",
    "ResultEvent",
    "SecurityReport",
    "Topics",
    "schema_path",
]
