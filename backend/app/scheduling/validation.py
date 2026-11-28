"""Deterministic Job DAG validation (``Design.md`` 5.4 and 5.9 item 1).

Validation happens before anything is written to the database, so an invalid
plan can never leave partial rows behind. The same pass also produces the
deterministic topological order the single Worker executes in.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from app.api.errors import ErrorCode
from app.api.schemas.tasks import JobType
from app.api.schemas.uploads import SupportedFormat
from app.scheduling.capabilities import CapabilityDirectory
from app.scheduling.errors import PlanValidationError
from app.scheduling.plan import JobDag, PlanJob, PlanLimits


@dataclass(frozen=True, slots=True)
class ValidatedPlan:
    """A plan that passed every rule, plus its derived scheduling facts."""

    dag: JobDag
    order: tuple[str, ...]
    depths: Mapping[str, int]

    def depth_of(self, job_id: str) -> int:
        return self.depths[job_id]


def validate_plan(
    dag: JobDag,
    *,
    limits: PlanLimits,
    capabilities: CapabilityDirectory,
) -> ValidatedPlan:
    """Validate the DAG and return its deterministic execution order."""

    jobs = dag.jobs
    if not 1 <= len(jobs) <= limits.max_jobs:
        raise PlanValidationError(
            ErrorCode.JOB_LIMIT_EXCEEDED,
            f"Job 数量必须在 1 至 {limits.max_jobs} 之间",
            details={"actual": len(jobs), "limit": limits.max_jobs},
        )

    by_id = _index_unique_jobs(jobs)
    _check_dependencies_resolve(jobs, by_id)
    order, depths = _topological_order(jobs, by_id)
    _check_depth(depths, limits)
    _check_artifact_slots(jobs)
    _check_job_shape(jobs, by_id)
    _check_capabilities(jobs, by_id, capabilities)
    return ValidatedPlan(dag=dag, order=order, depths=depths)


def _index_unique_jobs(jobs: list[PlanJob]) -> dict[str, PlanJob]:
    by_id: dict[str, PlanJob] = {}
    duplicates: list[str] = []
    for job in jobs:
        if job.job_id in by_id:
            duplicates.append(job.job_id)
            continue
        by_id[job.job_id] = job
    if duplicates:
        raise PlanValidationError(
            ErrorCode.VALIDATION_FAILED,
            "同一计划内的 Job ID 必须唯一",
            details={"duplicate_job_ids": sorted(set(duplicates))},
        )
    return by_id


def _check_dependencies_resolve(
    jobs: list[PlanJob],
    by_id: dict[str, PlanJob],
) -> None:
    dangling = [
        {"job_id": job.job_id, "depends_on": dependency}
        for job in jobs
        for dependency in job.depends_on
        if dependency not in by_id
    ]
    if dangling:
        raise PlanValidationError(
            ErrorCode.JOB_INPUT_UNAVAILABLE,
            "Job 依赖引用了不存在的 Job",
            details={"dangling_dependencies": dangling},
        )


def _topological_order(
    jobs: list[PlanJob],
    by_id: dict[str, PlanJob],
) -> tuple[tuple[str, ...], dict[str, int]]:
    """Kahn traversal with a stable queue ordered by plan position.

    Returns the execution order and the longest dependency chain leading into
    each job (a job with no dependencies has depth 0).
    """

    position = {job.job_id: index for index, job in enumerate(jobs)}
    dependencies = {job.job_id: list(job.depends_on) for job in jobs}
    dependents: dict[str, list[str]] = {job.job_id: [] for job in jobs}
    for job in jobs:
        for dependency in job.depends_on:
            dependents[dependency].append(job.job_id)

    depths: dict[str, int] = {}
    ready = sorted(
        (job.job_id for job in jobs if not dependencies[job.job_id]),
        key=position.__getitem__,
    )
    for job_id in ready:
        depths[job_id] = 0

    order: list[str] = []
    queue = list(ready)
    while queue:
        job_id = queue.pop(0)
        order.append(job_id)
        for dependent in dependents[job_id]:
            depths[dependent] = max(
                depths.get(dependent, 0),
                depths[job_id] + 1,
            )
            dependencies[dependent].remove(job_id)
            if not dependencies[dependent]:
                queue.append(dependent)
        queue.sort(key=position.__getitem__)

    if len(order) != len(by_id):
        remaining = sorted(set(by_id) - set(order))
        raise PlanValidationError(
            ErrorCode.JOB_DEPENDENCY_CYCLE,
            "Job 依赖存在环",
            details={"job_ids": remaining},
        )
    return tuple(order), depths


def _check_depth(depths: dict[str, int], limits: PlanLimits) -> None:
    too_deep = {
        job_id: depth
        for job_id, depth in depths.items()
        if depth > limits.max_dependency_depth
    }
    if too_deep:
        worst_job = max(too_deep, key=lambda job_id: too_deep[job_id])
        raise PlanValidationError(
            ErrorCode.JOB_DEPENDENCY_DEPTH_EXCEEDED,
            f"依赖深度超过 {limits.max_dependency_depth}",
            details={
                "limit": limits.max_dependency_depth,
                "actual": too_deep[worst_job],
                "job_id": worst_job,
            },
        )


def _check_artifact_slots(jobs: list[PlanJob]) -> None:
    seen: dict[str, str] = {}
    conflicts: list[dict[str, str]] = []
    for job in jobs:
        if job.output is None:
            continue
        slot = job.output.artifact_slot
        if slot in seen:
            conflicts.append({"artifact_slot": slot, "job_id": job.job_id})
            continue
        seen[slot] = job.job_id
    if conflicts:
        raise PlanValidationError(
            ErrorCode.VALIDATION_FAILED,
            "同一轮次内目标产物槽必须唯一",
            details={"duplicate_artifact_slots": conflicts},
        )


def _check_job_shape(jobs: list[PlanJob], by_id: dict[str, PlanJob]) -> None:
    problems: list[dict[str, str]] = []
    for job in jobs:
        if job.job_type is JobType.READ:
            if job.output is not None:
                problems.append(
                    {"job_id": job.job_id, "problem": "read_job_must_not_publish"},
                )
            if not job.input_refs:
                problems.append(
                    {"job_id": job.job_id, "problem": "read_job_requires_input"},
                )
            continue
        if job.output is None:
            problems.append(
                {"job_id": job.job_id, "problem": "delivery_job_requires_output"},
            )
        if not job.input_refs and job.job_type is not JobType.GENERATE_FROM_SCRATCH:
            problems.append(
                {"job_id": job.job_id, "problem": "delivery_job_requires_input"},
            )
        for ref in job.input_refs:
            if ref.kind == "job_artifact" and ref.id not in by_id:
                problems.append(
                    {
                        "job_id": job.job_id,
                        "problem": f"job_artifact_ref_unknown:{ref.id}",
                    },
                )
            if ref.kind == "job_artifact" and ref.id not in job.depends_on:
                problems.append(
                    {
                        "job_id": job.job_id,
                        "problem": (
                            "job_artifact_ref_must_be_declared_dependency:"
                            f"{ref.id}"
                        ),
                    },
                )
    if problems:
        raise PlanValidationError(
            ErrorCode.VALIDATION_FAILED,
            "Job 结构不符合计划规则",
            details={"problems": problems},
        )


def _check_capabilities(
    jobs: list[PlanJob],
    by_id: dict[str, PlanJob],
    capabilities: CapabilityDirectory,
) -> None:
    for job in jobs:
        if not capabilities.supports_tool(job.operation.tool):
            raise PlanValidationError(
                ErrorCode.UNSUPPORTED_CONVERSION
                if job.job_type is JobType.CONVERT
                else ErrorCode.VALIDATION_FAILED,
                f"工具未注册: {job.operation.tool}",
                details={"job_id": job.job_id, "tool": job.operation.tool},
            )
        if job.job_type is not JobType.CONVERT:
            continue
        target = job.output.format if job.output is not None else None
        declared_source = _declared_source_format(job)
        actual_source = _artifact_source_format(job, by_id)
        if (
            declared_source is not None
            and actual_source is not None
            and declared_source is not actual_source
        ):
            raise PlanValidationError(
                ErrorCode.VALIDATION_FAILED,
                "转换 Job 声明的源格式与前驱产物不一致",
                details={
                    "job_id": job.job_id,
                    "declared_source_format": declared_source.value,
                    "actual_source_format": actual_source.value,
                },
            )
        source = actual_source or declared_source
        if target is None or source is None:
            raise PlanValidationError(
                ErrorCode.VALIDATION_FAILED,
                "转换 Job 必须声明源格式和目标格式",
                details={"job_id": job.job_id},
            )
        if not capabilities.supports_conversion(source, target):
            raise PlanValidationError(
                ErrorCode.UNSUPPORTED_CONVERSION,
                f"不支持的转换对: {source.value} -> {target.value}",
                details={
                    "job_id": job.job_id,
                    "source_format": source.value,
                    "target_format": target.value,
                },
            )


def _declared_source_format(job: PlanJob) -> SupportedFormat | None:
    declared = job.operation.arguments.get("source_format")
    if isinstance(declared, str):
        try:
            return SupportedFormat(declared)
        except ValueError:
            return None
    return None


def _artifact_source_format(
    job: PlanJob,
    by_id: dict[str, PlanJob],
) -> SupportedFormat | None:
    formats: set[SupportedFormat] = set()
    for ref in job.input_refs:
        if ref.kind != "job_artifact":
            continue
        predecessor = by_id.get(ref.id)
        if predecessor is not None and predecessor.output is not None:
            formats.add(predecessor.output.format)
    if not formats:
        return None
    if len(formats) != 1:
        raise PlanValidationError(
            ErrorCode.VALIDATION_FAILED,
            "单个转换 Job 只能绑定一种源格式",
            details={
                "job_id": job.job_id,
                "source_formats": sorted(item.value for item in formats),
            },
        )
    return next(iter(formats))
