import { StatusIcon } from './StatusIcon';
import { describeArtifactState, describeJobStatus } from './resultStatus';
import type { ResultArtifactView } from './resultModel';

export interface LineageChainProps {
  view: ResultArtifactView;
  /** 点击上游节点时切换预览目标 */
  onPreviewNode?: (artifactId: string) => void;
  compact?: boolean;
}

/**
 * 产物血缘链（T68）：展示「原件 → 中间产物 → 最终产物」的父子关系。
 * 只使用后端返回的 artifact ID 与 Job 依赖，不猜测文件路径。
 */
export function LineageChain({ view, onPreviewNode, compact = false }: LineageChainProps) {
  const steps = [...view.ancestors].reverse();
  if (steps.length === 0 && view.childIds.length === 0) {
    return null;
  }

  const state = describeArtifactState(view.state);
  const jobState = view.jobStatus === null ? null : describeJobStatus(view.jobStatus);

  return (
    <div className={compact ? 'lineage-chain compact' : 'lineage-chain'} aria-label="产物血缘">
      <ol className="lineage-steps">
        {steps.map((step) => (
          <li key={`ancestor-${step.nodeId}`} className="lineage-step">
            <span className="lineage-format">{step.format.toUpperCase()}</span>
            <span className="lineage-label" title={step.label}>
              {step.label}
            </span>
            {onPreviewNode === undefined ? null : (
              <button
                type="button"
                className="lineage-link"
                onClick={() => onPreviewNode(step.nodeId)}
              >
                查看
              </button>
            )}
          </li>
        ))}
        <li key={`self-${view.artifactId}`} className="lineage-step current">
          <span className="lineage-format">{view.format.toUpperCase()}</span>
          <span className="lineage-label" title={view.label}>
            {view.label}
          </span>
          <span className={`lineage-state tone-${state.tone}`}>
            <StatusIcon name={state.icon} />
            {state.label}
          </span>
          {jobState === null ? null : (
            <span className={`lineage-job tone-${jobState.tone}`}>
              Job · {jobState.label}
            </span>
          )}
        </li>
        {view.childIds.map((childId) => (
          <li key={`child-${childId}`} className="lineage-step child">
            <span className="lineage-label">后继产物 {childId.slice(0, 8)}</span>
            {onPreviewNode === undefined ? null : (
              <button
                type="button"
                className="lineage-link"
                onClick={() => onPreviewNode(childId)}
              >
                查看
              </button>
            )}
          </li>
        ))}
      </ol>
    </div>
  );
}
