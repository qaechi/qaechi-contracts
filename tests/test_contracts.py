import json
import os
from datetime import datetime, timezone

import pytest
from jsonschema import Draft202012Validator

from qaechi.contracts import JobMessage, JobRequest, ResultEvent, Topics, schema_path
from qaechi.contracts.export import main as export_main


def validator(name: str) -> Draft202012Validator:
    schema = json.loads(schema_path(name).read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def test_committed_schemas_match_the_models():
    assert export_main(["--check"]) == 0


def test_job_message_round_trip_is_camel_case():
    msg = JobMessage(job_id="j-1", request=JobRequest(document_id="inv-1", source="a.pdf",
                                                      doc_type="invoice"))
    body = json.loads(msg.to_json())
    assert body["specVersion"] == "1" and body["request"]["documentId"] == "inv-1"
    assert JobMessage.model_validate_json(msg.to_json()) == msg
    validator("job-message").validate(body)


def test_readers_ignore_fields_added_later():
    body = {"specVersion": "1", "jobId": "j", "documentId": "d", "docType": "t",
            "status": "succeeded", "addedInV1_5": True}
    assert ResultEvent.model_validate(body).status == "succeeded"


def test_unknown_major_version_is_rejected():
    with pytest.raises(ValueError):
        JobMessage.model_validate({"specVersion": "2", "jobId": "j",
                                   "request": {"documentId": "d", "source": "s",
                                               "docType": "t"}})
    assert not validator("job-message").is_valid({"specVersion": "2", "jobId": "j",
                                                  "request": {}})


def test_result_event_schema():
    event = ResultEvent(job_id="j", document_id="d", doc_type="invoice", status="failed",
                        error="timeout", attempts=3, finished_at=datetime.now(timezone.utc))
    validator("result-event").validate(json.loads(event.to_json()))


def test_topics_have_stable_defaults():
    assert Topics.JOBS == "qaechi.parse.jobs" and Topics.RESULTS == "qaechi.parse.results"


# Compatibility with the released parser: CI installs qaechi-parser and sets this flag.
needs_parser = pytest.mark.skipif(not os.getenv("QAECHI_TEST_PARSER_COMPAT"),
                                  reason="set QAECHI_TEST_PARSER_COMPAT=1 with qaechi-parser installed")


@needs_parser
def test_parser_messages_validate(tmp_path, monkeypatch):
    from qaechi.parser import jobqueue
    from qaechi.parser.pipeline import parse_file
    from qaechi.parser.schemas import Job
    from qaechi.parser.schemas import JobRequest as ParserRequest

    req = ParserRequest(document_id="d-1", source="ledger.csv", doc_type="ledger")
    validator("job-message").validate(json.loads(jobqueue.encode_job("j-1", req)))

    job = Job(job_id="j-1", status="succeeded", document_id="d-1", doc_type="ledger",
              created_at=datetime.now(timezone.utc), finished_at=datetime.now(timezone.utc),
              result_id="r-1", attempts=1)
    validator("result-event").validate(json.loads(jobqueue.encode_result(job, "parser", "yes")))

    csv = tmp_path / "ledger.csv"
    csv.write_text("Item,Qty,Amount\nDesign,1,1200\nTotal,,1200\n", encoding="utf-8")
    result = parse_file(str(csv), "ledger")
    body = result.model_dump(mode="json", by_alias=True)
    validator("extraction").validate(body)
    assert JobMessage.model_validate_json(jobqueue.encode_job("j-1", req)).job_id == "j-1"
