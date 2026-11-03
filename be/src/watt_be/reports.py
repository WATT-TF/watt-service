"""운영보고서 수동 생성 흐름(BE 전달 자료 2-2·2-3절). 입출력은 주입받은 저장소·알림 출처·본문 함수로만 한다.

시작 기록 커밋 → data build_report_body(검증 3단계 포함) → 중복 검사 칸 채움 → 계약 스키마 재검증 → 검증 완료 기록
→ 문서 + 저장 완료 기록(한 트랜잭션). 시작 기록 뒤의 실패는 모두 실패 기록(stage·error_code)으로 닫는다.

- 본문 숫자는 data 함수만 만든다. be는 고치지 않고 duplicate_key 검사 결과만 채운다(수동은 중복 제약 없음 → not_applicable,
  자동은 고유 키 유일 인덱스가 막는다 → pass).
- 사용자가 없으면(user=None) 자동 보고서다(report-backfill, trigger=backfill, 작성자 WATT AGENT). 같은 고유 키가 이미 있으면
  넣지 않고 기존 문서에 skipped_duplicate 를 남긴다.
- 요청 검증(기간·설비)도 data 함수 안에서 일어나 시작 기록 뒤에야 알 수 있다 → 실패 기록 stage=request 로 닫는다.
  절(sections)은 be가 먼저 걸러 기록 없이 422로 돌려준다.
- 기준일·알림 출처는 지금 시계(basis.Clock)를 따른다. 리플레이면 mode="replay"·as_of=가상 기준일(공개 상한 = 기준일 − 1),
  알림은 리플레이 뷰. 비상 경로(off)면 mode="normal", 알림은 서비스 적재.

출력(export)은 저장된 본문을 그대로 그린다(HTML·PDF = report_export, 한글 HWPX = report_hwpx 월간 개조식 보고서).
출력마다 새 attempt_id 로 exported | failed(export_html·export_pdf·export_hwpx).
저장된 본문은 출력이 실패해도 그대로 둔다.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from typing import Any
from uuid import UUID, uuid4

from watt_contracts import report_body_errors
from watt_data.report import ReportCheckFailed, ReportRequestError, build_report_body

from . import report_export, report_hwpx
from .basis import Clock
from .doc_builders import report_document
from .documents import StoredDocument
from .report_alerts import ReportAlertSource
from .report_hwpx_fields import Author
from .report_store import ReportEvent, ReportStore
from .users import User

log = logging.getLogger("watt_be")
OPTIONAL_SECTIONS = ("daily", "facility")  # 끌 수 있는 절. 나머지는 늘 들어간다(계약 sections.always)
MANUAL_DUPLICATE = {"check": "duplicate_key", "label": "동시 생성 중복(고유 키)", "result": "not_applicable",
                    "detail": {"reason": "수동 생성"}}  # fmt: skip
AUTO_DUPLICATE = {"check": "duplicate_key", "label": "동시 생성 중복(고유 키)", "result": "pass",
                  "detail": {"reason": "자동 보고서 고유 키 유일 인덱스로 막음"}}  # fmt: skip
MAX_SCHEMA_ERRORS = 20  # 실패 기록 detail 에 남길 스키마 위반 수


@dataclass(frozen=True)
class ReportRequest:
    kind: str  # weekly | monthly
    period_start: date
    facility_ids: tuple[str, ...] | None  # None = 종료일까지 기록이 있는 설비 전부
    sections: tuple[str, ...] = OPTIONAL_SECTIONS


@dataclass(frozen=True)
class ReportCreated:
    document_id: int
    attempt_id: UUID
    created: bool = True  # 자동 보고서가 이미 있어 건너뛰었으면 False(document_id 는 기존 문서)


class ReportFailure(Exception):
    """API 오류로 바꿀 실패. check = data 검증 실패의 {stage, error_code}."""

    def __init__(self, status: int, code: str, message: str, check: dict[str, str] | None = None) -> None:
        super().__init__(f"{status} {code}: {message}")
        self.status, self.code, self.message, self.check = status, code, message, check


@dataclass(frozen=True)
class ExportFile:
    content: bytes
    media_type: str
    filename: str


BuildBody = Callable[..., dict]
EXPORT_FORMATS = ("html", "pdf", "hwpx")


def _with_duplicate_check(body: Mapping[str, Any], auto: bool) -> dict[str, Any]:
    filled = AUTO_DUPLICATE if auto else MANUAL_DUPLICATE
    checks = [dict(filled) if c.get("check") == "duplicate_key" else c for c in body["verification"]]
    return {**body, "verification": checks}


class ReportService:
    def __init__(
        self,
        store: ReportStore,
        alerts: ReportAlertSource,
        build: BuildBody = build_report_body,
        render_html: Callable[[Mapping[str, Any], Author | None], str] = report_export.render_html,
        render_pdf: Callable[[str], bytes] = report_export.render_pdf,
        render_hwpx: Callable[[Mapping[str, Any], Author], bytes] = report_hwpx.render_hwpx,
    ) -> None:
        self._store, self._alerts, self._build = store, alerts, build
        self._render_html, self._render_pdf, self._render_hwpx = render_html, render_pdf, render_hwpx

    def export(self, doc: StoredDocument, fmt: str, user: User, *, preview: bool = False) -> ExportFile:
        """저장된 보고서 1건 → HTML·PDF·HWPX. 형식은 라우터가 EXPORT_FORMATS 로 거른다. 작성자 줄(HWPX·PDF) = 문서 작성자.

        preview(화면 미리 보기)는 exported 를 남기지 않는다. 실패는 남기되 detail.preview 로 출력 실패와 구별한다.
        """
        body = doc.body or {}
        period = (body.get("period") or {}).get("start")
        base = ReportEvent(uuid4(), "exported", "export", doc.report_kind, date.fromisoformat(period) if period else None,
                           (doc.source or {}).get("report_key"), doc.id, user.id)  # fmt: skip
        author = Author(doc.author_name, doc.author_team)  # 한글·PDF 작성자 줄 = 문서 작성자
        hwpx = fmt == "hwpx"
        stage = "export_hwpx" if hwpx else "export_html"
        version = report_hwpx.TEMPLATE_VERSION if hwpx else report_export.TEMPLATE_VERSION
        try:
            if hwpx:
                content = self._render_hwpx(body, author)
                media = report_hwpx.MEDIA_TYPE
            else:
                html = self._render_html(body, author)
                content, media = html.encode("utf-8"), "text/html; charset=utf-8"
            if fmt == "pdf":
                stage = "export_pdf"
                content, media = self._render_pdf(html), "application/pdf"
        except report_export.UnsupportedReport as exc:
            raise ReportFailure(501, "not_implemented", f"{exc} 보고서의 {fmt.upper()} 출력은 아직 없습니다") from exc
        except Exception as exc:
            log.exception("보고서 출력 실패 document=%s format=%s", doc.id, fmt)
            self._event(replace(base, event="failed", stage=stage, error_code="export_failed", message=type(exc).__name__,
                                detail={"format": fmt, "preview": True} if preview else {"format": fmt}))  # fmt: skip
            raise ReportFailure(500, "export_failed", "보고서를 출력하지 못했습니다") from exc
        if not preview:
            self._event(replace(base, detail={"format": fmt, "template_version": version,
                                              "bytes": len(content)}))  # fmt: skip
        return ExportFile(content, media, report_export.filename(body, fmt))

    def create(self, req: ReportRequest, user: User | None, data_basis: dict[str, Any], clock: Clock) -> ReportCreated:
        """user=None 이면 자동 보고서(report-backfill)."""
        bad = sorted(set(req.sections) - set(OPTIONAL_SECTIONS))
        if bad:
            raise ReportFailure(422, "section_invalid", f"끌 수 있는 절은 daily·facility 뿐입니다: {bad}")
        alerts = self._alerts.snapshot(clock)  # 비상 경로에서 서비스 적재가 없으면 LoadNotAvailable(라우터가 503)
        attempt, trigger, user_id = uuid4(), "manual" if user else "backfill", user.id if user else None
        base = ReportEvent(attempt, "started", trigger, req.kind, req.period_start, user_id=user_id)
        try:
            self._store.add_event(base)
        except Exception as exc:
            log.exception("보고서 시작 기록 실패")
            raise ReportFailure(503, "storage_unavailable", "실행 기록을 남길 수 없습니다") from exc
        body = self._body(req, alerts, base, clock)
        key = body["basis"]["report_key"]
        self._event(ReportEvent(attempt, "validated", trigger, req.kind, req.period_start, key, user_id=user_id,
                                detail={"verification": body["verification"]}))  # fmt: skip
        doc = report_document(body, alerts, user, data_basis, str(attempt))
        saved = ReportEvent(attempt, "saved", trigger, req.kind, req.period_start, key, user_id=user_id)
        try:
            if user is None:
                document_id, created = self._store.save_auto(doc, saved)
                return ReportCreated(document_id, attempt, created)
            return ReportCreated(self._store.save(doc, saved), attempt)
        except Exception as exc:
            log.exception("보고서 저장 실패 attempt=%s", attempt)
            self._fail(base, "save", "storage_unavailable", "저장 실패")
            raise ReportFailure(503, "storage_unavailable", "보고서를 저장하지 못했습니다") from exc

    def _body(self, req: ReportRequest, alerts, base: ReportEvent, clock: Clock) -> dict[str, Any]:  # noqa: ANN001
        ids: Sequence[str] | None = list(req.facility_ids) if req.facility_ids is not None else None
        mode = {"mode": "replay", "as_of": clock.as_of_date} if clock.replay else {"mode": "normal"}
        try:
            body = self._build(req.kind, req.period_start, ids, list(req.sections), alerts=alerts, **mode)
        except ReportRequestError as exc:
            self._fail(base, "request", exc.code, exc.message)
            raise ReportFailure(422, exc.code, exc.message) from exc
        except ReportCheckFailed as exc:
            self._fail(base, exc.stage, exc.error_code, "data 검증 실패", exc.detail)
            raise ReportFailure(422, "report_check_failed", "보고서 검증에 실패했습니다",
                                {"stage": exc.stage, "error_code": exc.error_code}) from exc  # fmt: skip
        except Exception as exc:
            log.exception("보고서 본문 생성 오류 attempt=%s", base.attempt_id)
            self._fail(base, "build", "internal_error", type(exc).__name__)
            raise ReportFailure(500, "report_failed", "보고서를 만들지 못했습니다") from exc
        body = _with_duplicate_check(body, auto=base.trigger == "backfill")
        errors = report_body_errors(body)
        if errors:
            self._fail(base, "schema_check", "schema_invalid", "본문이 계약 v1.0과 다름",
                       {"errors": errors[:MAX_SCHEMA_ERRORS], "count": len(errors)})  # fmt: skip
            raise ReportFailure(500, "report_schema_invalid", "보고서 본문이 계약과 맞지 않습니다")
        return body

    def _fail(self, base: ReportEvent, stage: str, code: str, message: str, detail: dict | None = None) -> None:
        self._event(ReportEvent(base.attempt_id, "failed", base.trigger, base.report_kind, base.period_start,
                                user_id=base.user_id, stage=stage, error_code=code, message=message,
                                detail=detail))  # fmt: skip

    def _event(self, event: ReportEvent) -> None:
        """시작 뒤의 기록. DB 가 실패해도 요청 처리는 이어 가고 구조화된 서버 로그에 남긴다(2-2절 5번)."""
        try:
            self._store.add_event(event)
        except Exception:
            log.exception("보고서 실행 기록 실패 attempt=%s event=%s stage=%s", event.attempt_id, event.event,
                          event.stage)  # fmt: skip
