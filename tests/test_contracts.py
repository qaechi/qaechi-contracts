import json
import os
from datetime import datetime, timezone

import pytest
from jsonschema import Draft202012Validator

from qaechi.contracts import (
    ERROR_CODES,
    Extraction,
    FieldSpec,
    FieldValue,
    JobMessage,
    JobRequest,
    Provenance,
    ResultEvent,
    SecurityReport,
    Topics,
    schema_path,
)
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


# 1.1: optional runId and errorCode for batch runs ----------------------------------------------

def test_run_id_and_error_code_round_trip():
    msg = JobMessage(job_id="qb-r1-0-a1", run_id="r1",
                     request=JobRequest(document_id="d", source="a.pdf", doc_type="invoice"))
    body = json.loads(msg.to_json())
    assert body["runId"] == "r1"
    validator("job-message").validate(body)

    event = ResultEvent(job_id="qb-r1-0-a1", run_id="r1", document_id="d", doc_type="invoice",
                        status="failed", error="source not found: a.pdf",
                        error_code="source_not_found")
    body = json.loads(event.to_json())
    assert body["runId"] == "r1" and body["errorCode"] == "source_not_found"
    validator("result-event").validate(body)


def test_messages_without_the_1_1_fields_still_validate():
    old = {"specVersion": "1", "jobId": "j",
           "request": {"documentId": "d", "source": "s", "docType": "t"}}
    validator("job-message").validate(old)
    assert JobMessage.model_validate(old).run_id is None
    event = ResultEvent.model_validate({"specVersion": "1", "jobId": "j", "documentId": "d",
                                        "docType": "t", "status": "failed", "error": "x"})
    assert event.error_code is None and event.run_id is None


def test_error_code_is_an_open_string():
    # Not an enum: a code added later must not break older readers.
    event = ResultEvent(job_id="j", document_id="d", doc_type="t", status="failed",
                        error_code="added_later")
    validator("result-event").validate(json.loads(event.to_json()))
    assert "internal" in ERROR_CODES and len(set(ERROR_CODES)) == len(ERROR_CODES)


def test_batch_topic_name():
    assert Topics.BATCH_JOBS == "qaechi.batch.jobs"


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


@needs_parser
def test_released_parser_reads_a_1_1_job_message():
    # A batch coordinator adds runId; a parser that predates 1.1 must still run the job.
    from qaechi.parser import jobqueue

    msg = JobMessage(job_id="qb-r1-0-a1", run_id="r1",
                     request=JobRequest(document_id="d-1", source="ledger.csv", doc_type="ledger"))
    job_id, req = jobqueue.decode_job(msg.to_json())
    assert job_id == "qb-r1-0-a1" and req.document_id == "d-1"


# 1.2: optional locator and sourceUrl for web documents -----------------------------------------

def test_locator_and_source_url_round_trip():
    req = JobRequest(document_id="d", source="crawl/www.example.org/ab.html", doc_type="notice",
                     source_url="https://www.example.org/notice/view?id=7")
    body = json.loads(JobMessage(job_id="j", request=req).to_json())
    assert body["request"]["sourceUrl"] == "https://www.example.org/notice/view?id=7"
    validator("job-message").validate(body)
    validator("job-request").validate(body["request"])

    result = Extraction(
        id="r", document_id="d", doc_type="notice", route="llm",
        source_url=req.source_url, created_at=datetime.now(timezone.utc),
        fields={"title": FieldValue(value="Notice", confidence=0.9, provenance=Provenance(
            document_id="d", page=2, quote="Notice", locator="#section-2"))})
    body = json.loads(result.to_json())
    assert body["sourceUrl"] == req.source_url
    assert body["fields"]["title"]["provenance"]["locator"] == "#section-2"
    validator("extraction").validate(body)
    assert Extraction.model_validate(body) == result


def test_messages_without_the_1_2_fields_still_validate():
    prov = Provenance.model_validate({"documentId": "d", "page": 1, "quote": "x"})
    assert prov.locator is None
    req = JobRequest.model_validate({"documentId": "d", "source": "s", "docType": "t"})
    assert req.source_url is None


def test_locator_and_source_url_have_length_limits():
    with pytest.raises(ValueError):
        Provenance(document_id="d", quote="x", locator="#" * 501)
    with pytest.raises(ValueError):
        JobRequest(document_id="d", source="s", doc_type="t", source_url="h" * 2001)


# 1.3: optional ocr flag on provenance ----------------------------------------------------------

def test_ocr_flag_round_trips_and_defaults_to_false():
    result = Extraction(
        id="r", document_id="d", doc_type="invoice", route="llm",
        created_at=datetime.now(timezone.utc),
        fields={"total": FieldValue(value=1284330, confidence=0.8, provenance=Provenance(
            document_id="d", page=3, quote="합계 1,284,330", ocr=True))})
    body = json.loads(result.to_json())
    assert body["fields"]["total"]["provenance"]["ocr"] is True
    validator("extraction").validate(body)
    assert Extraction.model_validate(body) == result

    # A 1.2 writer leaves the field out: not OCR.
    assert Provenance.model_validate({"documentId": "d", "page": 1, "quote": "x"}).ocr is False


# 1.4: sensitive fields, masked quotes and the security report ----------------------------------

def test_sensitive_field_spec_round_trips_and_defaults_to_false():
    req = JobRequest(document_id="d", source="s.pdf", doc_type="contract", fields=[
        FieldSpec(name="resident_no", sensitive=True), FieldSpec(name="amount", kind="integer")])
    body = json.loads(req.to_json())
    assert body["fields"][0]["sensitive"] is True and body["fields"][1]["sensitive"] is False
    validator("job-request").validate(body)
    assert JobRequest.model_validate(body) == req
    # A 1.3 writer leaves it out: not sensitive.
    assert FieldSpec.model_validate({"name": "x"}).sensitive is False


def test_masked_quote_and_security_report_round_trip():
    result = Extraction(
        id="r", document_id="d", doc_type="contract", route="llm",
        created_at=datetime.now(timezone.utc),
        fields={"resident_no": FieldValue(value="900101-1******", confidence=0.9, provenance=Provenance(
            document_id="d", page=1, quote="주민등록번호: 900101-1******", masked=True))},
        security=SecurityReport(hidden_text_pages=[2], instruction_pages=[3],
                                masked_for_model={"rrn": 1, "brn": 2}, masked_in_output={"rrn": 1}))
    body = json.loads(result.to_json())
    assert body["fields"]["resident_no"]["provenance"]["masked"] is True
    assert body["security"] == {"hiddenTextPages": [2], "instructionPages": [3],
                                "maskedForModel": {"rrn": 1, "brn": 2}, "maskedInOutput": {"rrn": 1}}
    validator("extraction").validate(body)
    assert Extraction.model_validate(body) == result


def test_writers_before_1_4_still_read():
    body = {"id": "r", "documentId": "d", "docType": "t", "route": "parser",
            "createdAt": "2026-12-18T00:00:00Z",
            "fields": {"x": {"value": 1, "provenance": {"documentId": "d", "quote": "1"}}}}
    validator("extraction").validate(body)
    result = Extraction.model_validate(body)
    assert result.security is None and result.fields["x"].provenance.masked is False


def test_security_report_rejects_text_where_counts_belong():
    with pytest.raises(ValueError):
        SecurityReport(masked_in_output={"rrn": "900101-1234567"})
