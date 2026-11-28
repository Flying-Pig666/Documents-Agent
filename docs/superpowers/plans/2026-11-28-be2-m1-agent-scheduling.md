# BE2 M1 Agent, Plan Compiler and Worker Lease Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver T17, T18 and T19 so a queued task can be understood into a validated `Intent`, compiled into a validated Job DAG with frozen inputs, and scheduled by a single Worker that holds a renewable lease and recovers cleanly after a crash.

**Architecture:** Three layers under `backend/app`: `agent/` (intake, understanding, ambiguity gate, turn orchestration), `scheduling/` (plan objects, capability view, deterministic compiler, Kahn validation, persistence, readiness, aggregation) and `worker/` (lease, execution port, serial scheduling loop). Everything below them — contracts, SQLAlchemy models, migrations, event transport — already exists from BE1 and is reused unchanged.

**Tech Stack:** Python 3.11, uv, Pydantic 2, SQLAlchemy 2, SQLite, Pytest, Ruff, Pyright strict.

**Spec:** `docs/superpowers/specs/2026-11-28-be2-m1-agent-scheduling-design.md`

## Global Constraints

- Branch is `feat/be2-t17-t19-agent-scheduling`; `master` is never modified directly.
- Only `backend/app/agent/`, `backend/app/scheduling/`, `backend/app/worker/` and `backend/tests/` plus docs are touched. HTTP, Pydantic contracts, OpenAPI and migrations belong to BE1 and stay untouched, so no frontend contract regeneration is required.
- No network access in tests: `FakeModelGateway` plus a temporary data directory.
- Event payloads may only use the existing SSE discriminated union members; no contract drift.
- Determinism: identical intent plus identical files must yield an identical plan, order and artifact slots.
- An invalid plan must be rejected before a single row is written.
- A Worker must never keep execution state in memory: status, readiness, leases and events are all persisted.

---

### Task 1: T17 Intent contract and deterministic file roles

**Files:**
- Create: `backend/app/agent/intent.py`
- Create: `backend/app/agent/roles.py`
- Create: `backend/app/agent/context.py`
- Create: `backend/tests/test_agent_intent.py`

**Interfaces:**
- Consumes: `app.api.schemas.tasks.TaskKind`, `app.api.schemas.uploads.FileRole`, `SupportedFormat`, `UploadPreflight`, `app.api.schemas.common.ContractModel`.
- Produces: `Intent`, `IntentFile`, `FileRoleCandidate`, `SuggestedAnswer`, `ClarificationIntent`, `intake_errors(instruction, upload_count)`.
- Produces: `FileProfile`, `profile_from_uploaded_file(...)`, `detect_role_candidates(profile)`, `primary_role`, `selected_role_for`, `files_with_role`.
- Produces: `UntrustedDocument`, `UnderstandContext.to_payload()`, `build_context(...)`.

- [x] **Step 1: Write the failing contract tests**

`backend/tests/test_agent_intent.py` covers: duplicate `task_kinds`, `selected_role` outside `candidate_roles`, clarification with 1 option / 2 recommendations / non-exclusive options / a question without `required`, generation without `generate_from_scratch`, undeclared generation sources, intake limits, and determinism of role candidates for txt/docx-with-template/png/pdf.

- [x] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest backend/tests/test_agent_intent.py -q`
Expected: collection error, `app.agent.intent` does not exist.

- [x] **Step 3: Add the Intent contract**

`Intent` enforces `1..6` unique `task_kinds`, unique `file_id`, `generate_from_scratch` for requested generation, and a `ClarificationIntent` that requires a question plus 2–3 exclusive options with exactly one `recommended=True`.

- [x] **Step 4: Add deterministic role candidates**

`detect_role_candidates` derives roles from format and preflight facts only: template candidate first for Office files with template markers, `reference_image` for image formats, `data_source` for CSV/XLSX, `source_file` for everything readable, and `conversion_input` where a conversion is plausible. Ordering is stable: confidence descending, then fixed role priority.

- [x] **Step 5: Add the untrusted-context builder**

`UnderstandContext.to_payload()` returns flat, mutually exclusive keys: `instruction`, `output_hints`, `base_refs`, `previous_goal`, `files`, `untrusted_documents`, `untrusted_notice`, `limits`. Every document entry carries `trust="untrusted"`, and `build_context` rejects document excerpts whose file id is not an input.

- [x] **Step 6: Run the tests**

Run: `uv run pytest backend/tests/test_agent_intent.py -q`
Expected: 17 passed.

---

### Task 2: T17 Understanding service and turn orchestration

**Files:**
- Create: `backend/app/agent/understand.py`
- Create: `backend/app/agent/orchestrator.py`
- Create: `backend/tests/test_agent_understand.py`
- Create: `backend/tests/support/__init__.py`
- Create: `backend/tests/support/agent_fixtures.py`

**Interfaces:**
- Consumes: `ModelGateway.understand(context, Intent)`, `app.infrastructure.model_gateway.ModelGatewayError`.
- Produces: `UnderstandRequest`, `UnderstandOutcome`, `UnderstandService.understand(...)`, `reconcile_intent(intent, files)`.
- Produces: `TurnOrchestrator.plan_turn(task_id, turn_id) -> TurnPlanResult`, `JobPlanEntry`, `ClarificationRequest`.

- [x] **Step 1: Write the failing tests**

`backend/tests/test_agent_understand.py` covers: a clean read instruction, document text never entering `instruction`, unknown file ids, roles outside the deterministic candidates, schema failure mapping to `MODEL_OUTPUT_INVALID`, transport faults mapping to the same stable code, undeclared files falling back with a recorded assumption, intake rejection before the model is called, and clarification pass-through.

- [x] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest backend/tests/test_agent_understand.py -q`
Expected: collection error, `app.agent.understand` does not exist.

- [x] **Step 3: Implement intake + understand**

`UnderstandService` validates intake first, builds the context, calls the gateway once, and maps `ModelGatewayError` onto `DomainError(MODEL_OUTPUT_INVALID)` with the model error code and schema problems in `details`.

- [x] **Step 4: Implement reconciliation**

`reconcile_intent` rejects file ids that do not belong to the task and roles that are not deterministic candidates, and records an assumption for every file the model omitted instead of silently dropping it.

- [x] **Step 5: Implement turn orchestration**

`TurnOrchestrator.plan_turn` runs `intake -> understand -> file roles -> ambiguity gate -> compile -> persist`, writes `intent`, `file_roles` and `assumptions` into `turns.constraints_json`, writes `task_kinds`, creates a `clarifications` row when the gate trips, and returns the persisted job entries the Worker needs for events. A turn whose `plan_json` already exists returns `already_planned=True` instead of replanning.

- [x] **Step 6: Run the tests**

Run: `uv run pytest backend/tests/test_agent_understand.py -q`
Expected: 9 passed.

---

### Task 3: T18 Plan Compiler, DAG validation and plan persistence

**Files:**
- Create: `backend/app/scheduling/plan.py`
- Create: `backend/app/scheduling/capabilities.py`
- Create: `backend/app/scheduling/errors.py`
- Create: `backend/app/scheduling/validation.py`
- Create: `backend/app/scheduling/compiler.py`
- Create: `backend/app/scheduling/persistence.py`
- Create: `backend/app/scheduling/readiness.py`
- Create: `backend/app/scheduling/aggregation.py`
- Create: `backend/tests/test_plan_compiler.py`
- Create: `backend/tests/test_dag_validation.py`

**Interfaces:**
- Produces: `PlanLimits`, `PlanJob`, `PlanInputRef`, `PlanOutput`, `PlanOperation`, `JobDag`.
- Produces: `CapabilityDirectory` protocol, `StaticCapabilityDirectory.m1_default()`.
- Produces: `validate_plan(dag, limits=..., capabilities=...) -> ValidatedPlan` with `order` and `depths`.
- Produces: `PlanCompiler.compile(CompileInput) -> ValidatedPlan`.
- Produces: `PlanStore.persist(task=..., turn=..., plan=..., now=...) -> PersistedPlan`.
- Produces: `recompute_readiness(session, turn_id=...)`, `read_turn_jobs`, `read_dependencies`, `ready_jobs`.
- Produces: `aggregate_turn_status`, `aggregate_task_status`, `aggregate_counts`.

- [x] **Step 1: Write the failing compiler tests**

`backend/tests/test_plan_compiler.py` covers read/edit/template/compose/convert shapes, the PDF generate-then-convert split, determinism, clarification blocking, and the four rejection paths (`JOB_INPUT_UNAVAILABLE`, `GENERATION_SPEC_INVALID`, `TEMPLATE_MAPPING_REQUIRED`, read without files).

- [x] **Step 2: Write the failing validation tests**

`backend/tests/test_dag_validation.py` covers the 20-job limit, an empty plan, cycles via Kahn, depth 3 allowed and depth 4 rejected, dangling dependencies, duplicate artifact slots, read jobs that try to publish, delivery jobs without output, unregistered tools, unregistered conversion pairs, duplicate job ids and self dependencies, plus a branching plan that must keep a stable order.

- [x] **Step 3: Implement plan objects and the capability view**

`PlanJob` rejects self dependencies and duplicate `depends_on`. `StaticCapabilityDirectory.m1_default()` carries the six M1 tools and a provisional M1 subset of the conversion matrix, explicitly marked as replaceable by the versioned registry from T50.

- [x] **Step 4: Implement validation**

`validate_plan` checks, in order: job count, unique ids, dangling dependencies, Kahn cycle detection with depth computation, depth limit, artifact-slot uniqueness, job shape (read vs delivery), and tool/conversion registration. It returns the deterministic topological order sorted by plan position.

- [x] **Step 5: Implement the compiler**

The compiler maps intent to jobs deterministically. Job ids come from fixed prefixes plus an index (`read-1`, `edit-1`, `template-1`, `generate-1`, `compose-1`, `convert-N`), and artifact slots follow `{job_id}-output`.

- [x] **Step 6: Implement persistence and readiness**

`PlanStore` writes `jobs`, `job_inputs` (uploads only, with frozen SHA-256), `job_dependencies` and `turns.plan_json`, rejecting cross-task upload references. `recompute_readiness` recomputes `dependency_state` from persisted facts: no parents or all-success parents means `ready`, a failure parent means `blocked`, otherwise `waiting`.

- [x] **Step 7: Run the tests**

Run: `uv run pytest backend/tests/test_plan_compiler.py backend/tests/test_dag_validation.py -q`
Expected: 27 passed.

---

### Task 4: T19 Worker lease, recovery and serial loop

**Files:**
- Create: `backend/app/worker/lease.py`
- Create: `backend/app/worker/executor.py`
- Create: `backend/app/worker/runner.py`
- Update: `backend/app/worker/__init__.py`
- Create: `backend/tests/test_worker_lease.py`
- Create: `backend/tests/test_worker_runner.py`

**Interfaces:**
- Produces: `LeaseManager.claim_next()`, `.heartbeat(task_id)`, `.release(task_id)`, `.holds_lease(task_id)`, `.recover_expired_leases()`, `ClaimedTask`, `RecoveredTask`.
- Produces: `JobExecutor` protocol, `JobExecutionRequest`, `JobExecutionOutcome`.
- Produces: `WorkerRunner.run_once()`, `.run_forever(max_cycles=...)`, `.stop()`, `WorkerCycleResult`.

- [x] **Step 1: Write the failing lease tests**

`backend/tests/test_worker_lease.py` covers: a claim succeeding exactly once, a claim requiring a free lease, oldest-first ordering, heartbeat only for the owner, release making the task claimable again, expired leases becoming `interrupted` together with their turns and jobs, live leases untouched, and released tasks not being interrupted.

- [x] **Step 2: Write the failing runner tests**

`backend/tests/test_worker_runner.py` covers: planning a read task and persisting the DAG with frozen input hashes, a second cycle reusing the plan without new plan events, clarification pausing the turn, a model failure marking the turn failed with a stable code, serial execution and aggregation, a dependent job running after its predecessor, a failed predecessor blocking the successor, an idle cycle, and startup recovery of an abandoned task.

- [x] **Step 3: Implement the lease manager**

Claiming selects the oldest claimable rows and then performs a compare-and-swap `UPDATE ... WHERE status IN (...) AND (lease_owner IS NULL OR lease_expires_at <= now)`, accepting only `rowcount == 1`. Heartbeat extends only a lease the caller still owns. Recovery interrupts tasks with an active status whose lease expired, plus their interruptible turns and active jobs, and never touches published artifacts or staging files.

- [x] **Step 4: Implement the execution port**

`JobExecutor` receives ids, the execution spec and frozen inputs, and returns a structured outcome. When no executor is registered the Worker plans and stops: no fabricated success, failure or artifact is ever written.

- [x] **Step 5: Implement the serial loop**

`run_once` recovers, claims, emits `task.started` once per turn, plans, emits `plan.created` / `job.waiting` / `job.status` / `clarification.required`, dispatches ready jobs one at a time with a heartbeat before each, aggregates, and always releases the lease. Non-terminal turns emit no closing events, so a waiting turn cannot spam the event stream.

- [x] **Step 6: Run the tests**

Run: `uv run pytest backend/tests/test_worker_lease.py backend/tests/test_worker_runner.py -q`
Expected: 20 passed.

---

### Task 5: T19 wrap-up: quality gates and tracking

**Files:**
- Create: `docs/superpowers/specs/2026-11-28-be2-m1-agent-scheduling-design.md`
- Create: `docs/superpowers/plans/2026-11-28-be2-m1-agent-scheduling.md`
- Update: `docs/task-tracking.md`

- [x] **Step 1: Run every quality gate**

```bash
uv run ruff check .
uv run pyright backend app scripts
uv run pytest backend/tests
```

Expected: `All checks passed!`, `0 errors`, `157 passed, 1 skipped`.

- [x] **Step 2: Update the task tracking table**

T17, T18 and T19 move to `待评审` with their PR reference, the header statistics are recomputed, and the successor note explains that T21 still waits on the blocked T20.

- [x] **Step 3: Commit each task separately and open a PR**

Run: `git push -u origin feat/be2-t17-t19-agent-scheduling`, then open a pull request to `master` that references T17, T18 and T19.

---

## Verification Evidence

| Gate | Command | Result |
|---|---|---|
| Lint | `uv run ruff check .` | All checks passed |
| Types | `uv run pyright backend app scripts` | 0 errors (strict) |
| Tests | `uv run pytest backend/tests` | 157 passed, 1 skipped |

## Follow-ups Not In This Plan

- T21 materialises `job_inputs` for `job_artifact` references at execution time, which is why the plan currently stores those as dependency edges only.
- T50 replaces `StaticCapabilityDirectory.m1_default()` with the versioned conversion registry.
- T59 adds warning inheritance along dependency chains, which `aggregate_turn_status` already tolerates but does not yet propagate.
- T63/T64 add the clarification answer/cancel endpoints on top of the `clarifications` rows this plan already writes.
