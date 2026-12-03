"""Default Kafka topics and headers. Every module lets you rename the topics."""

from __future__ import annotations

from importlib import resources
from pathlib import Path


class Topics:
    JOBS = "qaechi.parse.jobs"            # JobMessage, key = documentId
    RESULTS = "qaechi.parse.results"      # ResultEvent, key = documentId
    JOBS_DLQ = "qaechi.parse.jobs.dlq"    # job messages a worker could not read
    SINK_DLQ = "qaechi.sink.dlq"          # result events a sink could not write
    BATCH_JOBS = "qaechi.batch.jobs"      # optional: batch jobs on their own topic and workers (1.1)


class Headers:
    TRACEPARENT = "traceparent"           # W3C trace context: one trace across services
    ERROR = "qaechi-error"                # why a message was sent to a DLQ


def schema_path(name: str, version: str = "v1") -> Path:
    """Path of a bundled JSON Schema, e.g. schema_path("job-message")."""
    ref = resources.files("qaechi.contracts") / "schemas" / version / f"{name}.schema.json"
    with resources.as_file(ref) as path:
        return Path(path)
