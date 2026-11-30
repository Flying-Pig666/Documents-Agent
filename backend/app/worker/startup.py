from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.infrastructure.clock import Clock
from app.infrastructure.db.models.artifact import Artifact
from app.infrastructure.db.models.task import Task
from app.infrastructure.db.models.upload import Upload
from app.infrastructure.db.time import as_utc
from app.infrastructure.paths import resolve_relative_path
from app.settings import AppSettings
from app.worker.lease import ACTIVE_TASK_STATUSES, LeaseManager, RecoveredTask
from app.worker.recovery import append_recovery_events

ACTIVE_UPLOAD_STATUSES = frozenset({"staged", "validating", "validated"})


@dataclass(frozen=True, slots=True)
class CleanupReport:
    removed_staging_files: int = 0
    removed_work_files: int = 0
    removed_task_directories: int = 0
    freed_bytes: int = 0
    errors: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class StartupReport:
    recovered: tuple[RecoveredTask, ...] = ()
    deleted_tasks: int = 0
    cleanup: CleanupReport = field(default_factory=CleanupReport)


class StartupCoordinator:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        settings: AppSettings,
        clock: Clock,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._clock = clock

    def run(self) -> StartupReport:
        lease = LeaseManager(
            self._session_factory,
            self._clock,
            worker_id=f"startup-{uuid4()}",
        )
        recovered = lease.recover_expired_leases(
            on_recovered=append_recovery_events,
        )
        deleted_tasks = self._reconcile_deleting_tasks()
        cleanup = self._cleanup_orphans()
        return StartupReport(
            recovered=recovered,
            deleted_tasks=deleted_tasks,
            cleanup=cleanup,
        )

    def _reconcile_deleting_tasks(self) -> int:
        removed = 0
        with self._session_factory() as session:
            tasks = session.scalars(
                select(Task).where(Task.status == "deleting")
            ).all()
            for task in tasks:
                task_dir = resolve_relative_path(
                    self._settings.data_dir,
                    f"tasks/{task.id}",
                )
                try:
                    if task_dir.exists():
                        shutil.rmtree(task_dir)
                except OSError:
                    continue
                session.delete(task)
                removed += 1
            session.commit()
        return removed

    def _cleanup_orphans(self) -> CleanupReport:
        now = self._clock.now()
        removed_staging = 0
        removed_work = 0
        removed_task_dirs = 0
        freed_bytes = 0
        errors: list[str] = []
        staging_dir = self._settings.data_dir / "staging"
        tasks_root = self._settings.data_dir / "tasks"
        staging_dir.mkdir(parents=True, exist_ok=True)
        tasks_root.mkdir(parents=True, exist_ok=True)

        with self._session_factory() as session:
            active_uploads = session.scalars(
                select(Upload).where(Upload.status.in_(ACTIVE_UPLOAD_STATUSES))
            ).all()
            keep_names: set[str] = set()
            for upload in active_uploads:
                expires_at = as_utc(upload.expires_at)
                stored_path = _staging_upload_path(staging_dir, upload.stored_name)
                if expires_at is not None and expires_at <= now:
                    upload.status = "expired"
                    if stored_path.exists():
                        freed_bytes += stored_path.stat().st_size
                        stored_path.unlink(missing_ok=True)
                    continue
                keep_names.add(stored_path.name)

            task_ids = set(session.scalars(select(Task.id)).all())
            live_task_ids = set(
                session.scalars(
                    select(Task.id).where(
                        Task.status.in_(ACTIVE_TASK_STATUSES),
                        Task.lease_owner.is_not(None),
                        Task.lease_expires_at.is_not(None),
                        Task.lease_expires_at > now,
                    )
                ).all()
            )
            artifact_paths = set(session.scalars(select(Artifact.relative_path)).all())
            session.commit()

        for path in staging_dir.iterdir():
            if not path.is_file() or path.name in keep_names:
                continue
            try:
                freed_bytes += path.stat().st_size
                path.unlink()
                removed_staging += 1
            except OSError as exc:
                errors.append(f"{path.name}: {exc}")

        for task_dir in tasks_root.iterdir():
            if not task_dir.is_dir():
                continue
            if task_dir.name not in task_ids:
                try:
                    freed_bytes += _directory_size(task_dir)
                    shutil.rmtree(task_dir)
                    removed_task_dirs += 1
                except OSError as exc:
                    errors.append(f"{task_dir.name}: {exc}")
                continue
            if task_dir.name in live_task_ids:
                continue
            work_dir = task_dir / "work"
            if not work_dir.exists():
                continue
            for path in work_dir.rglob("*"):
                if not path.is_file():
                    continue
                relative = path.relative_to(self._settings.data_dir).as_posix()
                if relative in artifact_paths:
                    continue
                try:
                    freed_bytes += path.stat().st_size
                    path.unlink()
                    removed_work += 1
                except OSError as exc:
                    errors.append(f"{relative}: {exc}")

        return CleanupReport(
            removed_staging_files=removed_staging,
            removed_work_files=removed_work,
            removed_task_directories=removed_task_dirs,
            freed_bytes=freed_bytes,
            errors=tuple(errors),
        )


def _staging_upload_path(staging_dir: Path, stored_name: str) -> Path:
    candidate = Path(stored_name)
    if candidate.parts and candidate.parts[0] == "staging":
        candidate = Path(*candidate.parts[1:])
    return resolve_relative_path(staging_dir, candidate)


def _directory_size(path: Path) -> int:
    total = 0
    for child in path.rglob("*"):
        if child.is_file():
            try:
                total += child.stat().st_size
            except OSError:
                continue
    return total
