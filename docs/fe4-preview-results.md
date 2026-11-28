# FE4 预览、结果与视觉质量交付说明

| 项目项 | 内容 |
|---|---|
| 负责人 | FE4（预览、结果与视觉质量） |
| 任务基线 | [`tasks.md`](../tasks.md) T05（协作）、T24、T41、T68；协作 T84、T89 |
| 需求基线 | `Requirements.md` FR-DLV-001~008、AC-021、AC-037/038、AC-040、AC-044、NFR-UX-002/004 |
| 设计基线 | `Design.md` §6.12、§9.8、§12.2~12.7、§14.4、§15.3 |
| 文件边界 | `frontend/src/features/preview/`、`frontend/src/features/results/`、`frontend/src/styles/` |

## 0. 交付方式：纯新增，不改动任何既有文件

本分支**只新增文件**，不修改任何已有文件的任何一个字符。由此带来两处约定：

1. **右栏接入是一行改动，留给 FE1 或合并时执行**（见第 1 节）。这样 PR 不触碰 `src/App.tsx`，
   也不会与 FE1/FE2 正在改动的中栏、路由产生冲突。
2. 因为不能改 `src/lib/api/routes.ts` 与 `src/lib/api/types.ts`（FE3/DI2 的共享契约层），
   本模块自带两个薄适配文件，**不产生第二套契约**：
   - `features/preview/artifactRoutes.ts`：只基于共享的 `API_BASE` 构造产物/结果组地址；
   - `features/results/contractTypes.ts`：只把 generated schema 里已存在的模型收敛成短名字。

## 1. 启用步骤（合并时由 FE1 或评审人执行）

```tsx
// frontend/src/App.tsx
import { ResultsPanel } from './features/results/ResultsPanel';

// 把 right 插槽的占位块整体替换为：
right={<ResultsPanel taskId={taskId} />}
```

可选两步：

```ts
// A. 令牌接入 Ant Design 主题（T05）：把 src/app/theme.ts 改为
export { appThemeFromTokens as appTheme } from '../styles/themeBridge';

// B. 跟踪表：T41、T68 由「阻塞」改为「待评审」，T84 备注 FE4 已交付验收清单
```

未接入前：代码与测试均已就位，`ResultsPanel` 不会被渲染，也不影响其他模块。

## 2. 交付范围

| 任务 | 交付内容 | 主要位置 |
|---|---|---|
| T05（FE4 协作部分） | 视觉令牌唯一来源、响应式断点契约、主题桥接、令牌一致性测试 | `styles/tokens.ts`、`tokens.css`、`themeBridge.ts`、`tokens.test.ts` |
| T24 | 安全文本预览、CSV/表格只读预览、结果区骨架、预览接口 UUID 校验 | `features/preview/safeText.ts`、`csvPreview.ts`、`TextPreview.tsx`、`TablePreview.tsx`、`previewApi.ts`、`features/results/ResultsPanel.tsx` |
| T41 | PageViewer、ThumbnailRail、Excel/CSV 分页表格、图片缩略图与 OCR 区域、预览切换、错误降级 | `features/preview/PageViewer.tsx`、`ThumbnailRail.tsx`、`ImagePreview.tsx`、`PreviewPanel.tsx`、`PreviewUnavailable.tsx`、`previewStore.ts` |
| T68 | 转换摘要、结果血缘、中间产物、结果组顺序、警告常驻与下载入口 | `features/results/lineage.ts`、`resultModel.ts`、`downloads.ts`、`ResultCard.tsx`、`ConversionSummary.tsx`、`LineageChain.tsx`、`ValidationSummary.tsx` |
| T84 / T89（协作） | 1280/1440/960/375 布局约束与视觉验收清单 | 本文第 6 节；`styles/tokens.test.ts`；`preview.css`/`results.css` 的 `@media` 段 |

## 3. 数据与契约边界

只用现有契约字段，不新增后端 DTO：

| 使用方 | 契约来源 | 说明 |
|---|---|---|
| 结果区 | `GET /api/v1/tasks/{task_id}` → `TaskDetail` | Job、`artifacts`、`result_groups`、`recent_events`、`aggregate` |
| 单产物下载 | `GET /api/v1/artifacts/{artifact_id}/download` | 只传 UUID；文件名以服务端 `Content-Disposition` 为准（FR-DLV-007） |
| 结果组下载 | `GET /api/v1/result-groups/{result_group_id}/download` | ZIP 内含 `manifest.json` |
| 批量下载 | `GET /api/v1/tasks/{task_id}/archive` | 只包含允许交付的产物 |
| 预览 | `GET /api/v1/artifacts/{artifact_id}/preview`、`.../preview/pages/{page}` | **待 BE3 T40 交付** |

约束落实：

- **不拼下载路径**：`artifactRoutes.ts` 只用 UUID 拼接（tasks.md §2.2）。
- **预览只接受 UUID**：`preview/ids.ts` 在发请求前校验，非法标识直接进入可见降级状态（T24 验收）。
- **未发布不可下载**：`lineage.isArtifactDeliverable()` 以 `state === 'published'` 为准，并排除
  `preview` / `page_image` 内部渲染产物与 `working` 工作副本。
- **被阻塞无伪下载**：`jobDeliveryState()` 对 `blocked` / `failed` / `interrupted` / 进行中一律不给按钮（T68 验收）。

### 3.1 契约缺口（已在代码中显式降级，不猜测）

| 缺口 | 现状 | 前端处理 | 责任任务 |
|---|---|---|---|
| 预览端点 `preview` / `preview/pages/{page}` | `backend/openapi.json` 中尚不存在 | `previewTypes.ts` 按 §6.12/§9.8 声明形状并做防御式归一化；T40 合并后换成生成类型 | BE3 T40 |
| 工作表切换 `?sheet=` | 设计未固定查询参数 | 以可选查询参数发送，服务端忽略时退化为整表分页 | BE3 T40 |
| 转换保真与损失项 | `ArtifactSummary` 无此字段 | 仅当预览清单 `conversion.fidelity/losses` 提供时显示，否则「以验证摘要为准」 | BE4 T60 |
| 结构化验证结果 | 详情只有事件摘要与 `aggregate` | 从 `validation.finished` 事件摘要渲染 | BE4 T60 |
| 原稿预览 | 预览以 artifact ID 为入口，`uploaded_files` 无对应预览产物 | 原稿视图展示原件事实信息并明确提示契约边界；有 `working` 产物时提供「预览工作副本」 | BE3 T40 |

## 4. 安全口径（T24 / AC-040 / Design.md §14.4）

1. **不产生 HTML**：`safeText.ts` 输出结构化块 + 行内段，全部由 React 文本节点渲染；本模块**没有任何** `dangerouslySetInnerHTML`。
2. **白名单行内格式**：加粗、斜体、行内代码、链接；`<script>`、`<img onerror>`、`<iframe>` 等一律作为可见文本。
3. **禁用外部资源**：Markdown 图片语法不生成 `<img>`（会触发外部请求），只显示「已省略外部图片」。
4. **链接协议白名单**：仅放行 `http:` / `https:` 且带 `rel="noopener noreferrer nofollow"`；`javascript:` / `data:` / `file:` / 相对路径降级为文本并提示「链接已禁用」。
5. **表格值恒为文本**：CSV/XLSX 单元格只渲染 `<span>`，以 `=`、`+`、`-`、`@`、制表符、回车起始的值标记为文本模式并常驻提示，永不生成可点击公式或链接。
6. **不泄露路径**：界面不渲染本地路径与完整正文；错误只带稳定原因码与 `request_id`。

## 5. 测试与质量命令

新增 14 个测试文件、100 个用例（纯逻辑 61 + jsdom 组件 39）；与全仓其他模块合计 **119 个用例全部通过**：

| 测试文件 | 覆盖口径 |
|---|---|
| `styles/tokens.test.ts` | 令牌与 CSS 值一致、`shell.css` 不得漂移、无 `vw` 字号、无负字距、断点与面板模式 |
| `features/preview/ids.test.ts` | UUID 校验、页码归一化与夹取 |
| `features/preview/safeText.test.ts` | 块级解析、HTML 转义、图片省略、链接协议白名单、TXT 模式 |
| `features/preview/csvPreview.test.ts` | 公式注入判定、链接判定、列类型推断、分页归一化、脏数据 |
| `features/preview/previewApi.test.ts` | UUID 前置拒绝、路由不含文件名、状态码→原因映射、清单归一化 |
| `features/preview/TextPreview.test.tsx` | 无 `script` / `img` / `iframe` / `onerror`、链接白名单、源码行号、空态 |
| `features/preview/TablePreview.test.tsx` | 危险值纯文本、零链接、风险提示常驻、分页与工作表切换、空表 |
| `features/preview/PreviewPanel.test.tsx` | 404 降级 + 替代下载 + 重试、非法 ID 不发请求、四种预览器选择、警告常驻 |
| `features/results/lineage.test.ts` | 产物分类、可交付判定、关系映射、AC-037 血缘、悬空引用、Job 交付状态 |
| `features/results/downloads.test.ts` | 只按 UUID 生成入口、未发布拒绝、结果组与归档 |
| `features/results/resultModel.test.ts` | AC-037/038/044、中间产物、结果组顺序、验证摘要、脏数据 |
| `features/results/ResultsPanel.test.tsx` | 双产物下载、转换摘要与血缘、阻塞无下载、警告双处可见、原稿视图、空态与错误态 |

合并前命令（`README.md` 口径）：

```powershell
pnpm --dir frontend lint
pnpm --dir frontend typecheck
pnpm --dir frontend test
pnpm --dir frontend build
```

> 环境提示：本机 Windows 上 `pnpm install` 的 `esbuild` postinstall 会因无法捕获子进程输出而失败，
> 用 `pnpm --dir frontend install --ignore-scripts` 可完成安装；`@esbuild/win32-x64` 二进制仍在，
> Vite/Vitest 通过 JS API 正常工作。CI（Linux）不受影响。

## 6. 视觉验收清单（T84 协作，1280 / 1440 / 960 / 375）

| 断点 | 期望行为 | 本模块实现 |
|---|---|---|
| `>= 1440px` | 左栏 248px，中栏 44%，右栏占剩余 | 右栏内容全部 `min-width: 0`，表格横向滚动不撑开面板 |
| `1280–1439px` | 左栏 232px，中栏最小 420px，右栏可收缩 | 结果卡标题/文件名 `text-overflow: ellipsis`；下载按钮换行不挤占预览 |
| `960–1279px` | 右栏转底部抽屉，左栏保留 | `results-panel` 收窄内边距；`results-summary-time` 取消右对齐 |
| `< 960px` | 中央单栏，预览经抽屉访问 | 缩略图栏横排、文本导航折叠、结果卡头部竖排；`validation-entry-time` 隐藏 |

已用本机 Edge 无头浏览器在 1440 / 1280 / 960 / 375 四档实截图核对：三栏不重叠、右栏抽屉正常、
375 走单栏（该宽度下右栏显示由 FE1 的 T89 抽屉接管）。建议 DI3 在 T84 复跑并归档截图。

## 7. 与其他模块的边界

- 多轮工作副本提示、对话内结果卡片属于 FE3（T44/T65），本模块只提供右栏结果区，
  共用同一 `TaskDetail` 数据源，不重复实现 SSE。
- 预览刷新按钮触发清单重取；SSE 驱动的自动刷新由 FE3 的缓存更新触发
  `['preview-manifest', artifactId]` 与 `['task-detail', taskId]` 失效。
- 正式夹具（`tests/fixtures/`、`data/fixture/`）属于 DI1；本模块的 `taskDetailFixture.ts`
  只是单元测试用的 `TaskDetail` 构造器，不进入交付夹具目录。

## 8. 后续 P1

T104（DI3 主导，FE4 协作）：待人工复核清单。当前已在 `ImagePreview` 展示 OCR 置信度、
在 `ValidationSummary` 汇总警告；汇总入口待结构化 `validation_results` 契约补齐后接入。
