import { useEffect } from 'react';
import { Alert, Checkbox, Empty, Tag } from 'antd';

import type { BaseRef } from '../../lib/api/types';
import {
  checkBaselineForSubmit,
  describeSize,
  findCandidate,
  type BaselineCandidate,
  validSelectedRefs,
} from './baselines';
import './baselines.css';

function refKey(ref: BaseRef): string {
  return `${ref.kind}:${ref.id}`;
}

function sameRef(a: BaseRef, b: BaseRef): boolean {
  return a.kind === b.kind && a.id === b.id;
}

export interface BaselineSelectorProps {
  /** 由 listBaselineCandidates(任务详情) 解析出的有效候选。 */
  candidates: BaselineCandidate[];
  /** 当前选中的基准引用（受控）。 */
  value: BaseRef[];
  onChange: (refs: BaseRef[]) => void;
  /** 是否为修改类请求：为 true 时未选有效基准不可提交。 */
  requiresBaseline?: boolean;
  disabled?: boolean;
}

export function BaselineSelector({
  candidates,
  value,
  onChange,
  requiresBaseline = false,
  disabled = false,
}: BaselineSelectorProps) {
  const originals = candidates.filter((c) => c.origin === 'uploaded_file');
  const results = candidates.filter((c) => c.origin === 'artifact');

  const normalizedValue = validSelectedRefs(value, candidates);
  const normalizedKey = refsKey(normalizedValue);
  const valueKey = refsKey(value);

  useEffect(() => {
    if (valueKey !== normalizedKey) onChange(normalizedValue);
  }, [normalizedKey, normalizedValue, onChange, valueKey]);

  const toggle = (ref: BaseRef, checked: boolean) => {
    const next = checked
      ? [...value, ref]
      : value.filter((selected) => !sameRef(selected, ref));
    onChange(validSelectedRefs(next, candidates));
  };

  const check = checkBaselineForSubmit({
    requiresBaseline,
    selected: value,
    candidates,
  });

  const renderItem = (candidate: BaselineCandidate) => {
    const checked = value.some((selected) => sameRef(selected, candidate.ref));
    return (
      <li className="baseline-item" key={refKey(candidate.ref)}>
        <Checkbox
          checked={checked}
          disabled={disabled}
          onChange={(event) => toggle(candidate.ref, event.target.checked)}
        >
          <span className="baseline-item__label" title={candidate.label}>
            {candidate.label}
          </span>
          <span className="baseline-item__meta">
            <Tag>{candidate.format.toUpperCase()}</Tag>
            <span>{describeSize(candidate.sizeBytes)}</span>
            {candidate.publishedAt ? (
              <span className="baseline-item__time">
                发布于 {candidate.publishedAt}
              </span>
            ) : null}
          </span>
        </Checkbox>
      </li>
    );
  };

  return (
    <section className="baseline-selector" aria-label="基准选择">
      {candidates.length === 0 ? (
        <Empty description="暂无可选基准：请先上传原件或等待结果发布" />
      ) : (
        <>
          {originals.length > 0 ? (
            <div className="baseline-group">
              <h3 className="baseline-group__title">原件</h3>
              <ul className="baseline-group__list">
                {originals.map(renderItem)}
              </ul>
            </div>
          ) : null}
          {results.length > 0 ? (
            <div className="baseline-group">
              <h3 className="baseline-group__title">最新已发布结果</h3>
              <ul className="baseline-group__list">
                {results.map(renderItem)}
              </ul>
            </div>
          ) : null}
        </>
      )}
      {requiresBaseline && !check.ready && check.reason ? (
        <Alert className="baseline-selector__warning" type="warning" showIcon message={check.reason} />
      ) : null}
    </section>
  );
}

function refsKey(refs: BaseRef[]): string {
  return refs.map(refKey).join('|');
}

/** 供上层判断某引用是否仍有效（防跨任务/过期引用）。 */
export function baselineIsValid(
  ref: BaseRef,
  candidates: BaselineCandidate[],
): boolean {
  return findCandidate(ref, candidates) !== undefined;
}
