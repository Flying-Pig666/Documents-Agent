/**
 * 令牌 → Ant Design 主题的桥接（T05 协作项，FE4 提供、FE1 采纳）。
 *
 * 为什么不直接改 `src/app/theme.ts`：那是 FE1 的文件，本任务只新增文件。
 * FE1 需要启用时，把 `src/app/theme.ts` 改成：
 *
 * ```ts
 * export { appThemeFromTokens as appTheme } from '../styles/themeBridge';
 * ```
 *
 * 或在 App.tsx 里 `<ConfigProvider theme={appThemeFromTokens}>`。
 * 在此之前，`src/app/theme.ts` 保持原样，视觉令牌仍通过 `styles/tokens.css`
 * 的 CSS 变量作用于 FE4 的预览与结果面板。
 */

import type { ThemeConfig } from 'antd';

import { VISUAL_TOKENS } from './tokens';

export const appThemeFromTokens: ThemeConfig = {
  token: {
    borderRadius: VISUAL_TOKENS.radius.md,
    borderRadiusSM: VISUAL_TOKENS.radius.sm,
    colorBgLayout: VISUAL_TOKENS.color.canvas,
    colorBorder: VISUAL_TOKENS.color.border,
    colorError: VISUAL_TOKENS.color.danger,
    colorInfo: VISUAL_TOKENS.color.primary,
    colorPrimary: VISUAL_TOKENS.color.primary,
    colorSuccess: VISUAL_TOKENS.color.success,
    colorText: VISUAL_TOKENS.color.text,
    colorTextSecondary: VISUAL_TOKENS.color.textMuted,
    colorWarning: VISUAL_TOKENS.color.warning,
    fontFamily: VISUAL_TOKENS.font.family,
    fontSize: VISUAL_TOKENS.font.sizeBase,
    lineHeight: VISUAL_TOKENS.font.lineHeight,
  },
};
