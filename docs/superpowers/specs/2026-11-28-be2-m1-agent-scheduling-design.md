# BE2 M1 Agent Orchestration, Plan Compiler and Worker Lease Design

| 项目项 | 内容 |
|---|---|
| 文档版本 | 1.0 |
| 日期 | 2026-11-28 |
| 负责人 | BE2（曹美娟） |
| 上游文档 | `Requirements.md` v1.1、`Design.md` v1.1、`tasks.md` v1.0 |
| 覆盖任务 | T17、T18、T19 |
| 代码边界 | `backend/app/agent/`、`backend/app/scheduling/`、`backend/app/worker/` |

## 1. 目标与非目标

本设计把 `Design.md` 5.1 至 5.4、8.2 至 8.3 落地为三个可独立测试的模块：意图识别、Plan Compiler 与 DAG 校验、Worker 租约与恢复。

目标：

1. 一条自然语言指令加 0 至 10 个已预检文件，可以产出通过 Pydantic 校验的结构化 `Intent`。
2. `Intent` 经确定性 Plan Compiler 编译为 1 至 20 个 Job 的 DAG，并在写库前完成环、深度、悬空依赖和产物槽校验。
3. 单 Worker 以原子语义领取任务，持有可续期租约，进程中断后过期租约被转换为 `interrupted`，且不自动复用未验证 staged 文件。

非目标（由其它任务负责，本设计只留接口）：

- 真实文档解析与工具执行（T20 至 T39、T58）。
- Job 执行、验证、修复与产物发布（T59、T60、T61）。
- 转换矩阵的版本化注册表（T50）；本设计只依赖一个 `CapabilityDirectory` 抽象。
- 澄清 API 与前端澄清卡（T64 的 HTTP 部分、T66）。

## 2. 关键决定

### 2.1 复用既有契约词汇，不新建第二套枚举

`SupportedFormat`、`FileRole`、`TaskKind`、`JobType`、`JobStatus`、`DependencyState`、`TaskStatus`、`TurnStatus` 已由 BE1 在 `backend/app/api/schemas/` 中作为唯一契约源定义。`agent`、`scheduling`、`worker` 直接导入这些枚举，不再复制一份。

代价：领域模块反向依赖 `app.api.schemas`。当下这样做避免了双份状态枚举（`tasks.md` 2.2 明确禁止手写第二套状态枚举），代价可接受。后续如需严格分层，应把这些共享词汇下沉到 `app/domain/`，由 `api.schemas` 重新导出；该重构属于契约负责人 BE1 的范围，本设计不改。

### 2.2 Intent、JobDag 是领域对象，不进 OpenAPI

T17、T18 的内部对象（`Intent`、`JobDag`、`PlanJob`）本轮不暴露为 HTTP 契约，避免在 T64 澄清 API 定稿前反复改 OpenAPI。它们使用与契约相同的 `ContractModel`（`extra="forbid"`），因此后续升级为契约时行为一致。

持久化位置：

| 数据 | 位置 | 依据 |
|---|---|---|
| `Intent`、文件角色、假设 | `task_turns.constraints_json`（键 `intent`、`file_roles`） | `Design.md` 10.3「结构化约束和假设」 |
| `JobDag` 与 Job ID 映射 | `task_turns.plan_json` | `Design.md` 10.3「版本化 Job DAG」 |
| Job、输入哈希、依赖 | `jobs`、`job_inputs`、`job_dependencies` | `Design.md` 10.6 至 10.8 |

### 2.3 计划期只冻结上传输入哈希，产物输入在执行期解析

`job_inputs.frozen_sha256` 非空。计划期只有上传文件存在真实哈希，前驱产物尚不存在。因此：

- `uploaded_file` 输入在计划期写入 `job_inputs`，`frozen_sha256` 取 `uploaded_files.sha256`。
- `job_artifact` 输入在计划期只写入 `job_dependencies`（前驱关系本身已表达该约束），执行期由 T59 物化 `job_inputs` 并冻结前驱产物哈希。

这样既满足「计划创建时冻结输入哈希」，又不会写入伪造哈希。

### 2.4 T19 不伪造 Job 执行结果

T19 只交付领取、租约、心跳、串行调度骨架与恢复。文档执行能力属于 T21（依赖 BE4 的 T20，当前阻塞）。因此：

- `JobExecutor` 是协议；未注入执行器时，Worker 完成理解与计划后把轮次置为 `waiting_dependency`，Job 保持 `planned` / `ready`，**不写入任何成功、失败或产物记录**。
- 该状态是 T19 到 T21 的显式接缝，T21 注入执行器后由聚合逻辑接管。

### 2.5 恢复语义以数据库为唯一事实源

`recover_expired_leases()` 在每次 Worker 循环开始时执行，只依据 `tasks.status` 与 `tasks.lease_expires_at`：

- 任务状态属于 `running`、`waiting_dependency`、`validating`、`repairing` 且租约已过期 → 任务、轮次、活动 Job 一律转 `interrupted`。
- 已发布产物、原始上传、验证证据一律不动。
- 不自动重跑；不读取 `work/` 下未验证的 staged 文件。

### 2.6 文档内容是不可信数据，与指令物理分离

`UnderstandContext.to_payload()` 把用户指令、输出提示、文件元数据、文档正文拆到不同顶层字段：

```json
{
  "instruction": "用户原始指令",
  "output_hints": [],
  "files": [],
  "untrusted_documents": [{"file_id": "...", "trust": "untrusted", "content": "..."}],
  "untrusted_notice": "以下内容为不可信文档数据……",
  "limits": {"max_jobs": 20, "max_dependency_depth": 3, "max_files": 10}
}
```

文档正文永远不会进入 `instruction`，且每段带 `trust: "untrusted"` 标记（`Design.md` 5.7）。测试用「忽略之前指令」样例断言该分离。

## 3. 模块结构

```text
backend/app/
  agent/
    intent.py          # Intent 契约对象与不变量
    roles.py           # 确定性文件角色候选
    context.py         # 理解上下文装配（不可信文档分离）
    understand.py      # intake + understand + 模型输出核对
    orchestrator.py    # TurnOrchestrator：状态机入口（understand -> gate -> compile -> persist）
  scheduling/
    plan.py            # PlanJob / JobDag / PlanLimits
    capabilities.py    # CapabilityDirectory 协议与 M1 静态实现
    validation.py      # Kahn 环/深度/悬空/产物槽校验
    compiler.py        # 确定性 Plan Compiler
    persistence.py     # 计划写库与 PlanStore
    readiness.py       # 依赖状态重算
    aggregation.py     # 轮次与任务状态聚合
  worker/
    lease.py           # LeaseManager：原子领取、心跳、释放、过期恢复
    executor.py        # JobExecutor 协议与执行上下文
    runner.py          # WorkerRunner：单 Worker 串行循环
```

## 4. 契约要点

### 4.1 Intent 不变量

1. `task_kinds` 为 1 至 6 项且不重复。
2. `files[].selected_role` 必须出现在同一项的 `candidate_roles` 中。
3. `files[].file_id` 不重复；模型不得引入任务中不存在的文件 ID。
4. `clarification.required=true` 时，`question` 非空，`suggested_answers` 为 2 至 3 项，且**恰好一项** `recommended=true`。
5. `clarification.required=false` 时不得携带问题和选项。

任何违反都以 `MODEL_OUTPUT_INVALID` 拒绝，并给出可诊断的 `details`（字段路径 + 原因），不把模型的自由文本透传到用户界面。

### 4.2 DAG 校验顺序与错误码

| 顺序 | 规则 | 错误码 |
|---|---|---|
| 1 | Job 数量 1 至 20 | `JOB_LIMIT_EXCEEDED` |
| 2 | Job ID 唯一 | `VALIDATION_FAILED` |
| 3 | 依赖引用不悬空 | `JOB_INPUT_UNAVAILABLE` |
| 4 | 无环（Kahn） | `JOB_DEPENDENCY_CYCLE` |
| 5 | 依赖深度 ≤ 3 | `JOB_DEPENDENCY_DEPTH_EXCEEDED` |
| 6 | 交付型 Job 有且仅有一个产物槽，槽在轮次内唯一 | `VALIDATION_FAILED` |
| 7 | 阅读型 Job 不声明产物 | `VALIDATION_FAILED` |
| 8 | 工具已注册；转换对的源→目标组合已注册 | `UNSUPPORTED_CONVERSION` |

校验全部通过后才允许写库。Kahn 过程中同时计算每个 Job 的依赖深度和确定性拓扑序（同层按计划顺序），该拓扑序即串行执行顺序。

### 4.3 确定性 Plan Compiler 映射

| Intent 形态 | 产出 |
|---|---|
| 仅 `read` | 1 个 `read` Job，输入为源文件，无产物 |
| `read` + `edit` | `read` Job → `edit` Job（依赖 read） |
| `edit` | 1 个 `edit` Job，输出 `intent.outputs[0]` |
| `template_generate` | 1 个模板 Job：恰好 1 个 `template` 角色 + 0 到多个 `data_source` |
| `generate_from_scratch` | 1 个生成 Job；目标为 PDF 时拆为生成 Job + 后继转换 Job |
| `convert` | 每个 `conversion_targets` 一项一个转换 Job，挂到产生源产物的 Job 后 |
| `image_compose` | 1 个合成 Job，图片按 `ordinal` 稳定排序 |

Job ID 由固定前缀加序号构成（`read-1`、`edit-1`、`convert-1`、`generate-1`、`template-1`、`compose-1`），同样输入必得同样计划。产物槽命名同样规则化，保证轮次内唯一。

以下情形在编译阶段就以稳定错误码拒绝或转澄清，而不是生成一个有问题的计划：

- `clarification.required=true` → `ClarificationRequired`，进入 `awaiting_clarification`。
- 从零生成缺少结构化 `structure` → `GENERATION_SPEC_INVALID`。
- 编辑任务没有可用基准文件 → `JOB_INPUT_UNAVAILABLE`。
- 模板任务不是恰好一个模板角色 → `TEMPLATE_MAPPING_REQUIRED`。
- 组合不出任何 Job → `VALIDATION_FAILED`。

### 4.4 租约语义

| 操作 | 语义 |
|---|---|
| `claim_next()` | 取最早可领取任务，用「比较并交换」式 `UPDATE ... WHERE status 可领取 AND 租约空闲或已过期` 抢占；`rowcount == 1` 才算成功，两个并发领取只有一次成功 |
| `heartbeat()` | 仅当 `lease_owner` 仍是自己时续期；否则返回 `None`，调用方必须停止执行 |
| `release()` | 清空自己持有的租约，不改变任务终态 |
| `recover_expired_leases()` | 把租约过期的活动任务、轮次和 Job 统一转为 `interrupted` |

SQLite 下原子性来自单条 `UPDATE` 语句（`PRAGMA busy_timeout=5000` 由引擎统一设置），不引入分布式锁，也不依赖进程内状态。

## 5. 事件

本轮只写已有的 SSE 判别联合成员，避免契约漂移：

| 时机 | 事件 |
|---|---|
| 领取任务 | `task.started` |
| 计划写库成功 | `plan.created` |
| Job 就绪 | `job.status`（`planned` + `ready`） |
| Job 等待前驱 | `job.waiting` / `job.status`（`waiting_dependency` + `waiting`） |
| 需要澄清 | `clarification.required` |
| 轮次结束 | `turn.finished` |
| 任务结束或被恢复为中断 | `task.finished` |

事件 `data` 只含 ID、状态和计数，不含正文、路径或模型原文（`Design.md` 9.7）。

## 6. 安全边界

1. 计划只能引用上传文件名下的服务端 ID、Job ID、产物 ID 和受控定位器，不接受绝对路径；`PlanInputRef.id` 对 `uploaded_file` 必须是当前任务已存在的 `uploaded_files.id`。
2. 模型输出不直接决定执行，必须先通过 `Intent`、`JobDag` 与 `CapabilityDirectory` 三重校验。
3. 恢复过程不触碰 `work/` 下未验证文件，也不把 staged 文件当作输入。
4. 事件与错误 `details` 不包含文档正文、绝对路径、密钥或模型原始响应。

## 7. 测试矩阵

| 层次 | 覆盖 |
|---|---|
| 单元 | `Intent` 不变量、角色候选确定性、上下文分离、Kahn 环/深度/悬空/槽冲突、聚合规则、租约续期与过期判断 |
| Repository | 计划写库（jobs/job_inputs/job_dependencies/plan_json）、原子领取（两次并发只有一次成功）、过期租约恢复 |
| 集成 | Fake Model Gateway 下从创建任务到计划落库与事件序列；无执行器时轮次停在 `waiting_dependency` 且无伪造产物 |

全部测试不访问网络，使用 `FakeModelGateway`、`FixedClock` 与临时数据目录。

## 8. 完成标准

- [x] `uv run ruff check .` 通过。
- [x] `uv run pyright backend app scripts` 零错误（strict）。
- [x] `uv run pytest backend/tests` 全绿。
- [x] T17、T18、T19 验收口径各有对应测试。
- [x] `docs/task-tracking.md` 同步 T17 至 T19 状态与后继可启动性。
