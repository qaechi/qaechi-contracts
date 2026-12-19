"""The Qaechi wire contract, version 1.

JSON on the wire is camelCase; Python attributes are snake_case. Every message carries
`specVersion`. A reader accepts the major versions it knows and rejects the rest; new optional
fields may be added within a major version, so readers must ignore fields they do not know.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

SPEC_VERSION = "1"

FieldKind = Literal["text", "integer", "number", "date"]
Groundedness = Literal["yes", "no", "unknown"]
Route = Literal["parser", "llm", "stub"]
JobStatus = Literal["queued", "running", "succeeded", "failed"]
FinalStatus = Literal["succeeded", "failed"]
Value = str | int | float | None

ERROR_CODES = (
    "source_not_found",     # the source path does not exist
    "source_too_large",     # over the parser's size limit
    "unsupported_format",   # a file type the parser cannot read
    "invalid_request",      # the job request failed validation
    "timeout",              # the job ran past its time limit
    "rate_limited",         # an upstream model API refused for rate limits
    "upstream_error",       # an upstream model API failed
    "max_attempts",         # the worker gave up after its delivery attempts
    "internal",             # anything else
)
"""Known `ResultEvent.errorCode` values. It is a string, not an enum: new codes may be added
within v1, and a reader must treat a code it does not know as `internal`."""


def to_camel(name: str) -> str:
    head, *rest = name.split("_")
    return head + "".join(word.capitalize() for word in rest)


class Base(BaseModel):
    # extra="ignore": readers skip fields added by newer writers of the same major version.
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="ignore")

    def to_json(self) -> bytes:
        return self.model_dump_json(by_alias=True).encode()


# Requests -------------------------------------------------------------------------------------

class FieldSpec(Base):
    """A field the caller wants extracted."""

    name: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
    kind: FieldKind = "text"
    description: str = Field(default="", max_length=500)
    sensitive: bool = Field(default=False,
                            description="True when the value itself is personal data, such as an "
                                        "ID number: the parser covers the ID numbers it finds in "
                                        "the value as well as in the quote before it stores the "
                                        "result. Names and addresses are not covered. Since 1.4")


class JobRequest(Base):
    """What to parse. Same body as `POST /jobs`."""

    document_id: str = Field(min_length=1, max_length=200)
    source: str = Field(min_length=1, max_length=1000,
                        description="Path relative to the parser's configured source")
    doc_type: str = Field(min_length=1, max_length=64)
    fields: list[FieldSpec] = Field(default_factory=list, max_length=50)
    lines: bool = False
    period: str | None = Field(default=None, max_length=32)
    source_kind: str | None = Field(default=None, max_length=64)
    requested_by: str | None = Field(default=None, max_length=200,
                                     description="Audit only; the parser does not authorize users")
    source_url: str | None = Field(default=None, max_length=2000,
                                   description="Where the source was originally published, for "
                                               "records and links only; the parser never fetches "
                                               "it. Since 1.2")


class JobMessage(Base):
    """Kafka topic `qaechi.parse.jobs`, key = documentId. Any system may publish one."""

    spec_version: Literal["1"] = SPEC_VERSION
    job_id: str = Field(min_length=1, max_length=200)
    request: JobRequest
    run_id: str | None = Field(default=None, min_length=1, max_length=200,
                               description="Batch run this job belongs to; absent for a single job. "
                                           "Since 1.1")


# Results --------------------------------------------------------------------------------------

class Provenance(Base):
    """Where a value came from. `quote` is cut from the source as-is."""

    document_id: str
    chunk_id: int | None = None
    page: int | None = None
    quote: str
    locator: str | None = Field(default=None, max_length=500,
                                description="Position inside the document, e.g. an HTML #anchor "
                                            "or CSS path; absent for paged formats. Since 1.2")
    ocr: bool = Field(default=False,
                      description="True when the page was read by OCR (a scanned PDF page or an "
                                  "image). The quote then matches the OCR text, which may differ "
                                  "from the paper, so send the value for review. Since 1.3")
    masked: bool = Field(default=False,
                         description="True when ID numbers in the quote, or in the value of a "
                                     "sensitive field, were covered before the result was stored. "
                                     "The quote check ran on the full quote first. Since 1.4")


class FieldValue(Base):
    value: Value = None
    confidence: float = Field(default=0.0, ge=0, le=1)
    provenance: Provenance | None = None


class LineItem(Base):
    label: str
    amount: FieldValue


class QuoteCheck(Base):
    checked: int = 0
    not_in_source: list[str] = Field(default_factory=list)


class SecurityReport(Base):
    """What the parser's security checks found in one document: pages and counts, never text."""

    hidden_text_pages: list[int] = Field(default_factory=list,
                                         description="Pages with text no reader sees, left out "
                                                     "of what the model read")
    instruction_pages: list[int] = Field(default_factory=list,
                                         description="Pages with visible lines that address the "
                                                     "model")
    masked_for_model: dict[str, int] = Field(default_factory=dict,
                                             description="ID numbers replaced before a model call, "
                                                         "by kind (rrn, brn, card, ...)")
    masked_in_output: dict[str, int] = Field(default_factory=dict,
                                             description="ID numbers covered in the stored result, "
                                                         "by kind")


class Extraction(Base):
    """A proposal with evidence. `GET /results/{id}`. Callers decide whether to accept it."""

    id: str
    job_id: str | None = None
    document_id: str
    doc_type: str
    route: Route
    parser: str | None = None
    parser_version: str | None = None
    fields: dict[str, FieldValue] = Field(default_factory=dict)
    lines: list[LineItem] = Field(default_factory=list)
    total: FieldValue | None = None
    groundedness: Groundedness = "unknown"
    quote_check: QuoteCheck = Field(default_factory=QuoteCheck)
    stub: bool = Field(default=False, description="True when nothing was read; never real values")
    notes: list[str] = Field(default_factory=list)
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    source_url: str | None = Field(default=None, max_length=2000,
                                   description="The sourceUrl of the request, returned as is. "
                                               "Since 1.2")
    security: SecurityReport | None = Field(default=None,
                                            description="Findings of the security checks; absent "
                                                        "from writers before 1.4. Since 1.4")


class ResultEvent(Base):
    """Kafka topic `qaechi.parse.results`, key = documentId. One per finished job."""

    spec_version: Literal["1"] = SPEC_VERSION
    job_id: str
    document_id: str
    doc_type: str
    status: FinalStatus
    result_id: str | None = Field(default=None, description="Fetch with GET /results/{resultId}")
    route: Route | None = None
    groundedness: Groundedness | None = None
    error: str | None = None
    error_code: str | None = Field(default=None, max_length=64,
                                   description="Machine-readable failure class (see ERROR_CODES); "
                                               "treat unknown values as 'internal'. Since 1.1")
    run_id: str | None = Field(default=None, max_length=200,
                               description="The runId of the job message, returned as is. Since 1.1")
    attempts: int = 0
    finished_at: datetime | None = None


MESSAGES: dict[str, type[Base]] = {
    "job-request": JobRequest,
    "job-message": JobMessage,
    "result-event": ResultEvent,
    "extraction": Extraction,
}
