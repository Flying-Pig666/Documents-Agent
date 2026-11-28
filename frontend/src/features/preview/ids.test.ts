import { describe, expect, it } from 'vitest';

import { clampPageNumber, isUuid, normalizePageNumber } from './ids';

const UUID = '4f1d9b6e-0f2a-4a3b-9c5d-8e7f6a5b4c3d';

describe('预览/下载只接受 UUID（T24）', () => {
  it('接受标准 UUID（大小写不敏感、允许首尾空白）', () => {
    expect(isUuid(UUID)).toBe(true);
    expect(isUuid(UUID.toUpperCase())).toBe(true);
    expect(isUuid(`  ${UUID}  `)).toBe(true);
  });

  it('拒绝路由片段、文件名、路径和空值', () => {
    expect(isUuid('example-task')).toBe(false);
    expect(isUuid('报告.docx')).toBe(false);
    expect(isUuid('../../etc/passwd')).toBe(false);
    expect(isUuid('4f1d9b6e-0f2a-4a3b-9c5d')).toBe(false);
    expect(isUuid('')).toBe(false);
    expect(isUuid(null)).toBe(false);
    expect(isUuid(undefined)).toBe(false);
    expect(isUuid(42)).toBe(false);
  });
});

describe('页码归一化', () => {
  it('把非法页码归一到第 1 页', () => {
    expect(normalizePageNumber(0)).toBe(1);
    expect(normalizePageNumber(-3)).toBe(1);
    expect(normalizePageNumber(Number.NaN)).toBe(1);
    expect(normalizePageNumber('abc')).toBe(1);
    expect(normalizePageNumber(null)).toBe(1);
  });

  it('保留合法页码并截断小数', () => {
    expect(normalizePageNumber(7)).toBe(7);
    expect(normalizePageNumber('12')).toBe(12);
    expect(normalizePageNumber(3.9)).toBe(3);
  });

  it('按总页数夹取上界，总页数未知时只保证下界', () => {
    expect(clampPageNumber(99, 12)).toBe(12);
    expect(clampPageNumber(5, 12)).toBe(5);
    expect(clampPageNumber(5, null)).toBe(5);
    expect(clampPageNumber(0, 0)).toBe(1);
  });
});
