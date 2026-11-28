from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from app.api.dependencies import get_session
from app.api.errors import AppError, ErrorCode
from app.api.schemas.tasks import DeleteOperation
from app.application.delivery import (
    ArtifactUnavailableError,
    DeliveryService,
    DeliveryTaskNotFoundError,
    GeneratedArchive,
    ResultGroupUnavailableError,
    TaskDeletionError,
)
from app.settings import AppSettings

router = APIRouter(prefix="/api/v1", tags=["delivery"])


@router.get("/artifacts/{artifact_id}/download")
def download_artifact(
    artifact_id: UUID,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> FileResponse:
    settings = cast(AppSettings, request.app.state.settings)
    try:
        download = DeliveryService(session, settings).artifact_download(artifact_id)
    except ArtifactUnavailableError as exc:
        raise AppError(
            code=ErrorCode.ARTIFACT_NOT_AVAILABLE,
            message="产物不可下载",
            status_code=404,
        ) from exc
    return FileResponse(
        download.path,
        media_type=download.media_type,
        filename=download.filename,
        headers={
            "ETag": f'"{download.sha256}"',
            "Cache-Control": "private, max-age=0, must-revalidate",
        },
    )


def _archive_response(archive: GeneratedArchive) -> FileResponse:
    return FileResponse(
        archive.path,
        media_type="application/zip",
        filename=archive.filename,
        headers={
            "ETag": f'"{archive.sha256}"',
            "Cache-Control": "private, max-age=0, must-revalidate",
        },
        background=BackgroundTask(_remove_archive, archive.path),
    )


def _remove_archive(path: Path) -> None:
    path.unlink(missing_ok=True)


@router.get("/result-groups/{result_group_id}/download")
def download_result_group(
    result_group_id: UUID,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> FileResponse:
    settings = cast(AppSettings, request.app.state.settings)
    try:
        archive = DeliveryService(session, settings).result_group_archive(
            result_group_id
        )
    except (ResultGroupUnavailableError, ArtifactUnavailableError) as exc:
        raise AppError(
            code=ErrorCode.RESULT_GROUP_UNAVAILABLE,
            message="结果组不可下载",
            status_code=404,
        ) from exc
    return _archive_response(archive)


@router.get("/tasks/{task_id}/archive")
def download_task_archive(
    task_id: UUID,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> FileResponse:
    settings = cast(AppSettings, request.app.state.settings)
    try:
        archive = DeliveryService(session, settings).task_archive(task_id)
    except DeliveryTaskNotFoundError as exc:
        raise AppError(
            code=ErrorCode.TASK_NOT_FOUND,
            message="任务不存在",
            status_code=404,
        ) from exc
    except ArtifactUnavailableError as exc:
        raise AppError(
            code=ErrorCode.ARTIFACT_NOT_AVAILABLE,
            message="任务没有可归档产物",
            status_code=404,
        ) from exc
    return _archive_response(archive)


@router.delete("/tasks/{task_id}", response_model=DeleteOperation, status_code=202)
def delete_task(
    task_id: UUID,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> DeleteOperation:
    settings = cast(AppSettings, request.app.state.settings)
    return _delete_result(
        DeliveryService(session, settings).delete_task,
        task_id,
    )


@router.delete("/tasks", response_model=DeleteOperation, status_code=202)
def delete_all_tasks(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> DeleteOperation:
    settings = cast(AppSettings, request.app.state.settings)
    return _delete_result(DeliveryService(session, settings).delete_all_tasks)


def _delete_result(
    operation: Callable[..., DeleteOperation],
    *args: UUID,
) -> DeleteOperation:
    try:
        return operation(*args)
    except DeliveryTaskNotFoundError as exc:
        raise AppError(
            code=ErrorCode.TASK_NOT_FOUND,
            message="任务不存在",
            status_code=404,
        ) from exc
    except TaskDeletionError as exc:
        raise AppError(
            code=ErrorCode.TASK_NOT_READY,
            message=str(exc),
            status_code=409,
        ) from exc
