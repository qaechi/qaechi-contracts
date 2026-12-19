# qaechi-contracts

모든 [qaechi](https://qaechi.github.io/ko/) 모듈이 주고받는 메시지와 API 형식입니다. Python 모델과 JSON
Schema로 제공합니다. 이 형식에 맞춰 발행자, 구독자, 클라이언트를 어떤 언어로 만들든 같은 메이저 버전의
qaechi 릴리스와 함께 동작합니다.

[English](README.md) | [모듈 구성](https://qaechi.github.io/ko/modules/)

```bash
pip install qaechi-contracts
```

```python
from qaechi.contracts import JobMessage, JobRequest, ResultEvent, Topics

msg = JobMessage(job_id="4f6c2a0e-...", request=JobRequest(
    document_id="inv-2026-0042", source="invoices/0042.pdf", doc_type="invoice"))
producer.produce(Topics.JOBS, key=msg.request.document_id, value=msg.to_json())

event = ResultEvent.model_validate_json(record.value())   # Topics.RESULTS에서
```

## 들어 있는 것

| 메시지 | 오가는 곳 | 스키마 |
|---|---|---|
| `JobRequest` | `POST /jobs` 본문 | [`job-request`](qaechi/contracts/schemas/v1/job-request.schema.json) |
| `JobMessage` | Kafka `qaechi.parse.jobs`, 키 `documentId`. transactional outbox 같은 어떤 시스템이든 발행 가능 | [`job-message`](qaechi/contracts/schemas/v1/job-message.schema.json) |
| `ResultEvent` | Kafka `qaechi.parse.results`, 키 `documentId`. 끝난 작업마다 하나 | [`result-event`](qaechi/contracts/schemas/v1/result-event.schema.json) |
| `Extraction` | `GET /results/{id}`: 인용과 페이지가 붙은 값 | [`extraction`](qaechi/contracts/schemas/v1/extraction.schema.json) |

헤더: 모든 메시지에 `traceparent`(W3C trace context), DLQ로 보낸 사본에 `qaechi-error`.
기본 토픽 이름은 `Topics`에 있고, 모든 모듈에서 바꿀 수 있습니다.

배치 실행(1.1부터, 모두 선택 필드): `JobMessage.runId`는 작업이 속한 실행을 가리키고, worker가
`ResultEvent.runId`로 그대로 돌려줍니다. `ResultEvent.errorCode`는 기계가 읽는 실패 분류입니다
(`source_not_found`, `timeout`, `rate_limited` 등, `ERROR_CODES` 참고). 열린 문자열이므로 모르는 값은
`internal`로 취급합니다. 배치 작업을 별도 토픽과 worker로 돌릴 때는 관례상 `Topics.BATCH_JOBS`를 씁니다.

웹 문서(1.2부터, 모두 선택 필드): `Provenance.locator`는 HTML `#anchor`나 CSS 경로처럼 쪽 번호가 정해지지
않은 문서 안의 위치를 가리킵니다. `JobRequest.sourceUrl`은 원본이 게시된 주소를 기록하며
`Extraction.sourceUrl`로 그대로 돌아오므로, 값의 근거를 원문 링크로 보여 줄 수 있습니다. parser는
`sourceUrl`을 가져오지 않고 저장된 `source`만 읽습니다.

스캔 문서(1.3부터, 선택 필드): `Provenance.ocr`는 값이 나온 쪽을 OCR로 읽었을 때(텍스트 층이 없는 PDF 쪽이나
이미지 파일) `true`입니다. 이때 인용 확인은 인용문이 OCR 텍스트에 있다는 것만 보장하고, OCR은 숫자를 잘못 읽기도
하므로(`1,284,330`을 `1.284.330`으로) 이 값은 검토로 보냅니다. 필드가 없으면 `false`입니다.

보안(1.4부터, 모두 선택 필드): `FieldSpec.sensitive`를 켜면 파서가 결과를 저장하기 전에 그 필드의 인용문뿐 아니라
값에서도 찾은 식별번호를 가립니다. `Provenance.masked`는 저장된 인용문이나 민감 필드의 값에서 식별번호를
가렸을 때(`900101-1******`) `true`입니다. 인용 확인은 가리기 전의 인용문으로 끝냈으므로 `quoteCheck`는 그대로
믿을 수 있습니다. `Extraction.security`는 파서의 검사 결과를 쪽 번호와 건수로만 알려 줍니다. `hiddenTextPages`,
`instructionPages`, 종류별(`rrn`, `brn` 등) `maskedForModel`과 `maskedInOutput`이 있습니다. 1.4 이전 작성자의
결과에는 없습니다.

## 호환성 규칙

- 모든 메시지에는 `specVersion`이 있습니다. 지금은 **1**입니다.
- 같은 메이저 버전 안에서는 필드를 **추가만** 하고, 추가하는 필드는 선택 항목입니다. 읽는 쪽은 모르는
  필드를 무시하므로, 오래된 구독자도 새 발행자와 계속 동작합니다.
- 호환이 깨지는 변경은 `specVersion: "2"`, 이 패키지의 새 메이저 릴리스, 그리고 qaechi 모듈이 두 버전을
  모두 읽는 전환 기간을 뜻합니다.
- **qaechi-contracts의 메이저 버전이 호환성의 기준입니다.** 같은 메이저 버전을 쓰는 서버와 클라이언트는
  따로 올려도 됩니다.

CI는 변경마다 두 가지를 확인합니다. 커밋된 JSON Schema가 모델과 같은지, 그리고 가장 최근에 배포된
`qaechi-parser`가 내보내는 메시지가 스키마를 통과하는지입니다.

## 다른 언어

다른 언어는 JSON Schema(draft 2020-12)를 기준으로 합니다. `quicktype`이나 `datamodel-code-generator` 같은
도구로 타입을 생성하세요. Java(`io.github.qaechi:qaechi-contracts`)와 TypeScript(`@qaechi/contracts`)
패키지는 예정되어 있습니다.

## 라이선스

Apache-2.0. [LICENSE](LICENSE)를 참고하세요.
