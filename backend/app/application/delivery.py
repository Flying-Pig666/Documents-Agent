from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import cast
from uuid import UUID, uuid4

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.schemas.tasks import DeleteOperation, DeleteOperationStatus
from app.infrastructure.db.models.artifact import Artifact, ResultGroup
from app.infrastructure.db.models.task import Task
from app.infrastructure.paths import resolve_relative_path
from app.settings import AppSettings

DELIVERABLE_KINDS = {"result", "intermediate", "page_image", "export"}


class ArtifactUnavailableError(LookupError):
    pass


class ResultGroupUnavailableError(LookupError):
    pass


class DeliveryTaskNotFoundError(LookupError):
    pass


class TaskDeletionError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class ArtifactDownload:
    path: Path
    filename: str
    media_type: str
    sha256: str
    size_bytes: int


@dataclass(frozen=True, slots=True)
class GeneratedArchive:
    path: Path
    filename: str
    sha256: str
    size_bytes: int


_MEDIA_TYPES = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "pdf": "application/pdf",
    "csv": "text/csv; charset=utf-8",
    "md": "text/markdown; charset=utf-8",
    "txt": "text/plain; charset=utf-8",
    "png": "image/png",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
    "zip": "application/zip",
}


class DeliveryService:
    def __init__(self, session: Session, settings: AppSettings) -> None:
        self._session = session
        self._settings = settings

    def artifact_download(self, artifact_id: UUID) -> ArtifactDownload:
        artifact = self._session.get(Artifact, str(artifact_id))
        if (
            artifact is None
            or artifact.state != "published"
            or artifact.kind not in DELIVERABLE_KINDS
        ):
            raise ArtifactUnavailableError(str(artifact_id))
        path = resolve_relative_path(self._settings.data_dir, artifact.relative_path)
        self._verify_file(path, artifact.sha256, artifact.size_bytes)
        return ArtifactDownload(
            path=path,
            filename=self._artifact_name(artifact),
            media_type=_MEDIA_TYPES.get(artifact.format, "application/octet-stream"),
            sha256=artifact.sha256,
            size_bytes=artifact.size_bytes,
        )

    def result_group_archive(self, result_group_id: UUID) -> GeneratedArchive:
        group = self._session.get(ResultGroup, str(result_group_id))
        if group is None or group.state != "published":
            raise ResultGroupUnavailableError(str(result_group_id))
        artifacts = self._ordered_group_artifacts(group)
        if not artifacts:
            raise ResultGroupUnavailableError(str(result_group_id))
        manifest = {
            "archive_version": 1,
            "result_group_id": group.id,
            "task_id": group.task_id,
            "job_id": group.job_id,
            "label": group.label,
            "target_format": group.target_format,
            "files": [
                self._manifest_item(artifact, order)
                for order, artifact in enumerate(artifacts, start=1)
            ],
        }
        return self._build_zip(
            f"result-group-{group.id}.zip",
            artifacts,
            manifest,
        )

    def task_archive(self, task_id: UUID) -> GeneratedArchive:
        task = self._session.get(Task, str(task_id))
        if task is None:
            raise DeliveryTaskNotFoundError(str(task_id))
        artifacts = self._session.scalars(
            select(Artifact)
            .where(
                Artifact.task_id == str(task_id),
                Artifact.state == "published",
                Artifact.kind.in_(DELIVERABLE_KINDS),
            )
            .order_by(Artifact.created_at.asc(), Artifact.id.asc())
        ).all()
        if not artifacts:
            raise ArtifactUnavailableError(str(task_id))
        manifest = {
            "archive_version": 1,
            "task_id": task.id,
            "title": task.title,
            "status": task.status,
            "created_at": _iso_utc(task.created_at),
            "artifacts": [
                self._manifest_item(artifact, order)
                for order, artifact in enumerate(artifacts, start=1)
            ],
        }
        return self._build_zip(f"task-{task.id}.zip", artifacts, manifest)

    def delete_task(self, task_id: UUID) -> DeleteOperation:
        task = self._session.get(Task, str(task_id))
        if task is None:
            raise DeliveryTaskNotFoundError(str(task_id))
        task.status = "deleting"
        self._session.commit()
        task_dir = resolve_relative_path(
            self._settings.data_dir,
            f"tasks/{task.id}",
        )
        try:
            if task_dir.exists():
                shutil.rmtree(task_dir)
        except OSError as exc:
            raise TaskDeletionError("任务文件暂时无法删除") from exc
        self._session.delete(task)
        self._session.commit()
        return DeleteOperation(
            operation_id=uuid4(),
            status=DeleteOperationStatus.COMPLETED,
            target="task",
            deleted_task_count=1,
        )

    def delete_all_tasks(self) -> DeleteOperation:
        tasks = self._session.scalars(select(Task)).all()
        for task in tasks:
            task.status = "deleting"
        self._session.commit()
        try:
            for task in tasks:
                task_dir = resolve_relative_path(
                    self._settings.data_dir,
                    f"tasks/{task.id}",
                )
                if task_dir.exists():
                    shutil.rmtree(task_dir)
        except OSError as exc:
            raise TaskDeletionError("部分任务文件暂时无法删除") from exc
        self._session.execute(delete(Task))
        self._session.commit()
        return DeleteOperation(
            operation_id=uuid4(),
            status=DeleteOperationStatus.COMPLETED,
            target="all_tasks",
            deleted_task_count=len(tasks),
        )

    def _ordered_group_artifacts(self, group: ResultGroup) -> list[Artifact]:
        artifacts = self._session.scalars(
            select(Artifact).where(
                Artifact.result_group_id == group.id,
                Artifact.state == "published",
                Artifact.kind.in_(DELIVERABLE_KINDS),
            )
        ).all()
        by_id = {artifact.id: artifact for artifact in artifacts}
        ordered: list[Artifact] = []
        manifest = cast(dict[str, object], group.manifest_json)
        files = manifest.get("files", [])
        if not isinstance(files, list):
            files = []
        files = cast(list[object], files)
        for raw_item in files:
            if not isinstance(raw_item, dict):
                continue
            item = cast(dict[object, object], raw_item)
            artifact = by_id.pop(str(item.get("artifact_id", "")), None)
            if artifact is not None:
                ordered.append(artifact)
        ordered.extend(
            sorted(by_id.values(), key=lambda artifact: (artifact.created_at, artifact.id))
        )
        return ordered

    def _build_zip(
        self,
        filename: str,
        artifacts: Sequence[Artifact],
        manifest: Mapping[str, object],
    ) -> GeneratedArchive:
        staging = self._settings.data_dir / "staging"
        staging.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            prefix="archive-",
            suffix=".zip",
            dir=staging,
            delete=False,
        ) as handle:
            output_path = Path(handle.name)
        used_names: set[str] = set()
        archive_names = {
            artifact.id: _unique_name(self._artifact_name(artifact), used_names)
            for artifact in artifacts
        }
        manifest_with_names = _manifest_with_archive_names(manifest, archive_names)
        try:
            with zipfile.ZipFile(
                output_path,
                "w",
                compression=zipfile.ZIP_DEFLATED,
            ) as archive:
                for artifact in artifacts:
                    source = resolve_relative_path(
                        self._settings.data_dir,
                        artifact.relative_path,
                    )
                    self._verify_file(source, artifact.sha256, artifact.size_bytes)
                    archive.write(source, arcname=archive_names[artifact.id])
                archive.writestr(
                    "manifest.json",
                    json.dumps(
                        manifest_with_names,
                        ensure_ascii=False,
                        indent=2,
                        sort_keys=True,
                    ),
                )
        except Exception:
            output_path.unlink(missing_ok=True)
            raise
        sha256, size_bytes = self._hash_file(output_path)
        return GeneratedArchive(
            path=output_path,
            filename=filename,
            sha256=sha256,
            size_bytes=size_bytes,
        )

    def _manifest_item(self, artifact: Artifact, order: int) -> dict[str, object]:
        return {
            "order": order,
            "artifact_id": artifact.id,
            "name": self._artifact_name(artifact),
            "kind": artifact.kind,
            "format": artifact.format,
            "page_number": artifact.metadata_json.get("page_number"),
            "sha256": artifact.sha256,
            "size_bytes": artifact.size_bytes,
            "state": artifact.state,
            "source_artifact_ids": artifact.metadata_json.get(
                "source_artifact_ids",
                [],
            ),
        }

    @staticmethod
    def _artifact_name(artifact: Artifact) -> str:
        configured = artifact.metadata_json.get("file_name")
        if isinstance(configured, str) and configured.strip():
            return Path(configured).name
        return f"{artifact.id}.{artifact.format}"

    @staticmethod
    def _verify_file(path: Path, expected_sha256: str, expected_size: int) -> None:
        if not path.is_file():
            raise ArtifactUnavailableError("产物文件不存在")
        if path.stat().st_size != expected_size:
            raise ArtifactUnavailableError("产物大小与记录不一致")
        sha256, _ = DeliveryService._hash_file(path)
        if sha256 != expected_sha256:
            raise ArtifactUnavailableError("产物哈希与记录不一致")

    @staticmethod
    def _hash_file(path: Path) -> tuple[str, int]:
        digest = hashlib.sha256()
        size = 0
        with path.open("rb") as source:
            while chunk := source.read(1024 * 1024):
                size += len(chunk)
                digest.update(chunk)
        return digest.hexdigest(), size


def _unique_name(name: str, used_names: set[str]) -> str:
    candidate = name
    counter = 2
    while candidate in used_names:
        path = Path(name)
        candidate = f"{path.stem}-{counter}{path.suffix}"
        counter += 1
    used_names.add(candidate)
    return candidate


def _manifest_with_archive_names(
    manifest: Mapping[str, object],
    archive_names: Mapping[str, str],
) -> dict[str, object]:
    result = dict(manifest)
    for key in ("files", "artifacts"):
        values = result.get(key)
        if not isinstance(values, list):
            continue
        updated: list[object] = []
        for raw_item in cast(list[object], values):
            if not isinstance(raw_item, dict):
                updated.append(raw_item)
                continue
            item = dict(cast(dict[object, object], raw_item))
            item["archive_name"] = archive_names.get(
                str(item.get("artifact_id", "")),
                "",
            )
            updated.append(item)
        result[key] = updated
    return result


def _iso_utc(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
