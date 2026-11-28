"""T21: the read Job executor for TXT, MD and CSV inputs.

A read Job is the only job type that may finish without publishing an artifact
(``Design.md`` 10.10): it answers from the input, cites the snapshot locators it
used, and records exactly one ``validation_results`` row with no ``artifact_id``.

The extractor is deterministic — no model call — so M1 stays reproducible under
the Fake Model Gateway and costs nothing per run.
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.api.errors import ErrorCode
from app.api.schemas.events import (
    ToolFinishedEventData,
    ToolStartedEventData,
    ValidationFinishedEventData,
)
from app.api.schemas.tasks import MessageRole
from app.application.events import append_event
from app.documents.tables.csv_adapter import (
    CsvDialectUncertainError,
    CsvDocument,
    parse_csv_document,
)
from app.documents.text.decoder import TextDecodingError, decode_text
from app.documents.text.document import parse_text_document
from app.infrastructure.clock import Clock
from app.infrastructure.db.models.job import ValidationResult
from app.infrastructure.db.models.task import Message
from app.infrastructure.db.models.upload import UploadedFile
from app.infrastructure.paths import PathForbiddenError, resolve_relative_path
from app.worker.executor import JobExecutionOutcome, JobExecutionRequest

READ_JOB_TYPE = "read"
READ_TOOL_NAME = "document.read"
READ_VALIDATOR = "read.extraction"
EXCERPT_LINES = 5
EXCERPT_RECORDS = 5

SUPPORTED_READ_FORMATS = frozenset({"txt", "md", "csv"})


@dataclass(frozen=True, slots=True)
class SourceCitation:
    """One user-visible source locator, expressed without any file path."""

    file_name: str
    locator: str
    detail: str


@dataclass(frozen=True, slots=True)
class ReadExtraction:
    summary: str
    citations: tuple[SourceCitation, ...]
    evidence: dict[str, object]


class ReadJobExecutor:
    """Executes ``read`` jobs from uploaded TXT/MD/CSV files."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        clock: Clock,
        data_dir: Path,
    ) -> None:
        self._session_factory = session_factory
        self._clock = clock
        self._data_dir = data_dir

    async def execute(self, request: JobExecutionRequest) -> JobExecutionOutcome:
        if request.job_type != READ_JOB_TYPE:
            return JobExecutionOutcome.failed(
                ErrorCode.TOOL_FAILED.value,
                f"读取执行器不处理 {request.job_type} 类型的 Job",
            )
        uploads = self._load_inputs(request)
        if uploads is None:
            return JobExecutionOutcome.failed(
                ErrorCode.JOB_INPUT_UNAVAILABLE.value,
                "读取 Job 缺少可用输入",
            )

        started = time.perf_counter()
        self._emit_tool_started(request)
        citations: list[SourceCitation] = []
        blocks: list[str] = []
        for upload, frozen_digest in uploads:
            extracted = self._extract(upload, frozen_digest)
            if isinstance(extracted, JobExecutionOutcome):
                return extracted
            summary, found = extracted
            blocks.append(summary)
            citations.extend(found)

        answer = "\n\n".join(blocks)
        duration_ms = int((time.perf_counter() - started) * 1000)
        evidence: dict[str, object] = {
            "citations": [
                {
                    "file_name": citation.file_name,
                    "locator": citation.locator,
                    "detail": citation.detail,
                }
                for citation in citations
            ],
            "source_count": len(uploads),
            "answer_length": len(answer),
        }
        self._persist_answer_and_validation(request, answer, evidence, duration_ms)
        return JobExecutionOutcome.succeeded(
            f"已读取 {len(uploads)} 个文件并给出带来源定位的回答",
        )

    # ------------------------------------------------------------- inputs

    def _load_inputs(
        self,
        request: JobExecutionRequest,
    ) -> list[tuple[UploadedFile, str]] | None:
        frozen = {
            input_id: digest
            for kind, input_id, _role, digest in request.frozen_inputs
            if kind == "upload"
        }
        if not frozen:
            return None
        with self._session_factory() as session:
            rows = {
                row.id: row
                for row in session.scalars(
                    select(UploadedFile)
                    .where(UploadedFile.id.in_(frozen))
                    .order_by(UploadedFile.created_at.asc(), UploadedFile.id.asc()),
                ).all()
            }
        ordered: list[tuple[UploadedFile, str]] = []
        for input_id, digest in frozen.items():
            row = rows.get(input_id)
            if row is None:
                return None
            ordered.append((row, digest))
        return ordered

    def _read_bytes(self, upload: UploadedFile) -> bytes | JobExecutionOutcome:
        try:
            path = resolve_relative_path(self._data_dir, upload.stored_name)
        except PathForbiddenError:
            return JobExecutionOutcome.failed(
                ErrorCode.PATH_FORBIDDEN.value,
                "输入文件路径不可用",
            )
        try:
            data = path.read_bytes()
        except OSError:
            return JobExecutionOutcome.failed(
                ErrorCode.JOB_INPUT_UNAVAILABLE.value,
                f"输入文件已不可读：{upload.original_name}",
            )
        return data

    @staticmethod
    def _hash_matches(data: bytes, frozen: str, recorded: str) -> bool:
        """The bytes must still match what the plan froze, and so must the record."""

        if not frozen:
            return True
        digest = hashlib.sha256(data).hexdigest()
        return digest == frozen and recorded == frozen

    # -------------------------------------------------------------- extract

    def _extract(
        self,
        upload: UploadedFile,
        frozen_digest: str,
    ) -> tuple[str, list[SourceCitation]] | JobExecutionOutcome:
        if upload.format not in SUPPORTED_READ_FORMATS:
            return JobExecutionOutcome.failed(
                ErrorCode.UNSUPPORTED_FILE_TYPE.value,
                f"读取 Job 暂不支持 {upload.format} 格式",
            )
        data = self._read_bytes(upload)
        if isinstance(data, JobExecutionOutcome):
            return data
        if not self._hash_matches(data, frozen_digest, upload.sha256):
            return JobExecutionOutcome.failed(
                ErrorCode.JOB_INPUT_UNAVAILABLE.value,
                f"输入文件哈希与计划期冻结值不一致：{upload.original_name}",
            )
        try:
            if upload.format == "csv":
                return _describe_csv(upload.original_name, parse_csv_document(data))
            return _describe_text(upload.original_name, data)
        except TextDecodingError as exc:
            return JobExecutionOutcome.failed(exc.code.value, str(exc))
        except CsvDialectUncertainError as exc:
            return JobExecutionOutcome.failed(exc.code.value, str(exc))

    # ------------------------------------------------------------ side effects

    def _emit_tool_started(self, request: JobExecutionRequest) -> None:
        with self._session_factory() as session:
            append_event(
                session,
                task_id=request.task_id,
                turn_id=request.turn_id,
                job_id=request.job_id,
                event_type="tool.started",
                severity="info",
                message="开始读取文档",
                data=ToolStartedEventData(tool_name=READ_TOOL_NAME),
                created_at=self._clock.now(),
            )
            session.commit()

    def _persist_answer_and_validation(
        self,
        request: JobExecutionRequest,
        answer: str,
        evidence: dict[str, object],
        duration_ms: int,
    ) -> None:
        now = self._clock.now()
        with self._session_factory() as session:
            session.add(
                Message(
                    task_id=request.task_id,
                    turn_id=request.turn_id,
                    role=MessageRole.ASSISTANT.value,
                    content=answer,
                    metadata_json={
                        "job_id": request.job_id,
                        "kind": "read_answer",
                        "evidence": evidence,
                    },
                    created_at=now,
                ),
            )
            session.add(
                ValidationResult(
                    task_id=request.task_id,
                    turn_id=request.turn_id,
                    job_id=request.job_id,
                    job_attempt_id=request.attempt_id,
                    artifact_id=None,
                    validator=READ_VALIDATOR,
                    status="passed",
                    severity="info",
                    summary="读取结果包含来源定位，未生成任何产物",
                    evidence_json=evidence,
                    created_at=now,
                ),
            )
            append_event(
                session,
                task_id=request.task_id,
                turn_id=request.turn_id,
                job_id=request.job_id,
                event_type="tool.finished",
                severity="success",
                message="文档读取完成",
                data=ToolFinishedEventData(
                    tool_name=READ_TOOL_NAME,
                    status="succeeded",
                    duration_ms=duration_ms,
                ),
                created_at=now,
            )
            append_event(
                session,
                task_id=request.task_id,
                turn_id=request.turn_id,
                job_id=request.job_id,
                event_type="validation.finished",
                severity="success",
                message="读取验证通过",
                data=ValidationFinishedEventData(
                    validator=READ_VALIDATOR,
                    status="passed",
                ),
                created_at=now,
            )
            session.commit()


def _describe_text(
    file_name: str,
    data: bytes,
) -> tuple[str, list[SourceCitation]]:
    decoded = decode_text(data)
    document = parse_text_document(decoded.text)
    excerpt = document.lines[:EXCERPT_LINES]
    last_line = excerpt[-1].number if excerpt else 1
    body = "\n".join(line.text for line in excerpt)
    citation = SourceCitation(
        file_name=file_name,
        locator=f"line:1-{last_line}",
        detail=f"共 {len(document.lines)} 行、{document.character_count} 字符",
    )
    summary = (
        f"《{file_name}》{citation.detail}（编码 {decoded.encoding}）。\n"
        f"[{file_name} {citation.locator}]\n{body}"
    )
    return summary, [citation]


def _describe_csv(
    file_name: str,
    document: CsvDocument,
) -> tuple[str, list[SourceCitation]]:
    header = "、".join(document.column_names) or "（无表头）"
    records = document.records[:EXCERPT_RECORDS]
    rows = [" | ".join(record.values) for record in records]
    last_line = records[-1].line_end if records else 1
    citation = SourceCitation(
        file_name=file_name,
        locator=f"line:1-{last_line}",
        detail=(
            f"分隔符 {document.dialect.delimiter!r}、"
            f"{len(document.records)} 行记录、列 {header}"
        ),
    )
    summary = (
        f"《{file_name}》{citation.detail}。\n"
        f"[{file_name} {citation.locator}]\n" + "\n".join(rows)
    )
    return summary, [citation]
