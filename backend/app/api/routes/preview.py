from __future__ import annotations

from typing import Annotated, NoReturn, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request, Response
from sqlalchemy.orm import Session

from app.api.dependencies import get_session
from app.api.errors import AppError, ErrorCode
from app.api.schemas.preview import PreviewManifest, PreviewTablePage
from app.application.preview import (
    OfficePreviewRenderer,
    PreviewArtifactDeletedError,
    PreviewArtifactNotFoundError,
    PreviewArtifactUnavailableError,
    PreviewContentError,
    PreviewPageContent,
    PreviewPageNotFoundError,
    PreviewService,
    PreviewUnsupportedError,
)
from app.settings import AppSettings

router = APIRouter(prefix="/api/v1", tags=["preview"])

_CACHE_HEADERS = {
    "Cache-Control": "private, max-age=0, must-revalidate",
    "X-Content-Type-Options": "nosniff",
}


def _service(request: Request, session: Session) -> PreviewService:
    settings = cast(AppSettings, request.app.state.settings)
    office_gate = cast(OfficePreviewRenderer, request.app.state.office_gate)
    return PreviewService(session, settings, office_gate=office_gate)


def _raise_preview_error(exc: Exception) -> NoReturn:
    if isinstance(exc, PreviewArtifactDeletedError):
        raise AppError(
            code=ErrorCode.ARTIFACT_NOT_AVAILABLE,
            message="产物已被删除",
            status_code=410,
        ) from exc
    if isinstance(exc, PreviewContentError):
        raise AppError(
            code=exc.code,
            message=exc.message,
            status_code=422,
            details=exc.details,
        ) from exc
    if isinstance(
        exc,
        (
            PreviewArtifactNotFoundError,
            PreviewArtifactUnavailableError,
            PreviewPageNotFoundError,
            PreviewUnsupportedError,
        ),
    ):
        raise AppError(
            code=ErrorCode.ARTIFACT_NOT_AVAILABLE,
            message="产物暂不可预览",
            status_code=404,
        ) from exc
    raise exc


@router.get("/artifacts/{artifact_id}/preview", response_model=PreviewManifest)
def get_preview(
    artifact_id: UUID,
    request: Request,
    response: Response,
    session: Annotated[Session, Depends(get_session)],
) -> PreviewManifest:
    try:
        manifest = _service(request, session).manifest(artifact_id)
    except Exception as exc:
        _raise_preview_error(exc)
    response.headers.update(_CACHE_HEADERS)
    response.headers["ETag"] = f'"{manifest.content_sha256}"'
    return manifest


@router.get(
    "/artifacts/{artifact_id}/preview/pages/{page}",
    response_model=PreviewTablePage,
    responses={
        200: {
            "description": "Preview table page JSON or image bytes.",
            "content": {
                "image/png": {
                    "schema": {"type": "string", "format": "binary"},
                },
                "image/jpeg": {
                    "schema": {"type": "string", "format": "binary"},
                },
                "image/webp": {
                    "schema": {"type": "string", "format": "binary"},
                },
            },
        },
    },
)
def get_preview_page(
    artifact_id: UUID,
    page: Annotated[int, Path(ge=1)],
    request: Request,
    response: Response,
    session: Annotated[Session, Depends(get_session)],
    sheet: Annotated[str | None, Query(max_length=255)] = None,
) -> PreviewTablePage | Response:
    try:
        result = _service(request, session).page(
            artifact_id,
            page,
            sheet=sheet,
        )
    except Exception as exc:
        _raise_preview_error(exc)
    if isinstance(result, PreviewPageContent):
        return Response(
            content=result.content,
            media_type=result.media_type,
            headers={
                **_CACHE_HEADERS,
                "ETag": f'"{result.sha256}"',
            },
        )
    response.headers.update(_CACHE_HEADERS)
    return result


@router.get(
    "/tasks/{task_id}/uploads/{upload_id}/preview",
    response_model=PreviewManifest,
)
def get_original_preview(
    task_id: UUID,
    upload_id: UUID,
    request: Request,
    response: Response,
    session: Annotated[Session, Depends(get_session)],
) -> PreviewManifest:
    try:
        manifest = _service(request, session).original_manifest(
            task_id=task_id,
            upload_id=upload_id,
        )
    except Exception as exc:
        _raise_preview_error(exc)
    response.headers.update(_CACHE_HEADERS)
    response.headers["ETag"] = f'"{manifest.content_sha256}"'
    return manifest


@router.get(
    "/tasks/{task_id}/uploads/{upload_id}/preview/pages/{page}",
    response_model=PreviewTablePage,
    responses={
        200: {
            "description": "Original preview table page JSON or image bytes.",
            "content": {
                "image/png": {
                    "schema": {"type": "string", "format": "binary"},
                },
                "image/jpeg": {
                    "schema": {"type": "string", "format": "binary"},
                },
                "image/webp": {
                    "schema": {"type": "string", "format": "binary"},
                },
            },
        },
    },
)
def get_original_preview_page(
    task_id: UUID,
    upload_id: UUID,
    page: Annotated[int, Path(ge=1)],
    request: Request,
    response: Response,
    session: Annotated[Session, Depends(get_session)],
    sheet: Annotated[str | None, Query(max_length=255)] = None,
) -> PreviewTablePage | Response:
    try:
        result = _service(request, session).original_page(
            task_id=task_id,
            upload_id=upload_id,
            page=page,
            sheet=sheet,
        )
    except Exception as exc:
        _raise_preview_error(exc)
    if isinstance(result, PreviewPageContent):
        return Response(
            content=result.content,
            media_type=result.media_type,
            headers={
                **_CACHE_HEADERS,
                "ETag": f'"{result.sha256}"',
            },
        )
    response.headers.update(_CACHE_HEADERS)
    return result
