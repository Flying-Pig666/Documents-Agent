/**
 * 状态图标：文字 + 图标 + 颜色三重编码（NFR-UX-002 要求状态不能只依赖颜色）。
 *
 * 不引入 `@ant-design/icons` 直接依赖（未在当前 package.json 声明，
 * 新增依赖需要同步 lockfile 与 CI 冻结安装），这里用内联 SVG 保证零依赖。
 */

export type StatusIconName =
  | 'success'
  | 'warning'
  | 'danger'
  | 'waiting'
  | 'running'
  | 'blocked'
  | 'idle';

const PATHS: Record<StatusIconName, string> = {
  success: 'M3 8.5l3.2 3.2L13 5.2',
  warning: 'M8 2.6l5.6 10H2.4zM8 6.2v3.1M8 11h.01',
  danger: 'M4.4 4.4l7.2 7.2M11.6 4.4l-7.2 7.2',
  waiting: 'M8 3.4V8l3.1 1.9M8 1.8a6.2 6.2 0 100 12.4A6.2 6.2 0 008 1.8z',
  running: 'M3.4 8a4.6 4.6 0 014.6-4.6M8 12.6A4.6 4.6 0 013.4 8',
  blocked: 'M5.2 5.2l5.6 5.6M8 1.8a6.2 6.2 0 100 12.4A6.2 6.2 0 008 1.8z',
  idle: 'M8 4.2v.01M8 6.6v5.2',
};

export interface StatusIconProps {
  name: StatusIconName;
  /** 有相邻文字时保持装饰性；单独使用时传入可读名称 */
  label?: string;
  className?: string;
}

export function StatusIcon({ name, label, className }: StatusIconProps) {
  const decorative = label === undefined;
  return (
    <svg
      className={className === undefined ? 'status-icon' : `status-icon ${className}`}
      viewBox="0 0 16 16"
      width="14"
      height="14"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      role={decorative ? 'presentation' : 'img'}
      aria-hidden={decorative ? true : undefined}
      aria-label={decorative ? undefined : label}
      focusable="false"
    >
      {label === undefined ? null : <title>{label}</title>}
      <path d={PATHS[name]} />
    </svg>
  );
}
