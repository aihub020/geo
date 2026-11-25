/**
 * 默认设计令牌兜底配置（启动后自动与后端 config/theme_tokens.yaml 返回值同步，业务组件严禁写死色值或间距）。
 */

export interface ThemeTokens {
  colors: {
    primary: string;
    primary_hover: string;
    success: string;
    warning: string;
    danger: string;
    bg_layout: string;
    bg_surface: string;
    bg_sidebar: string;
    bg_sidebar_active: string;
    text_primary: string;
    text_secondary: string;
    text_muted: string;
    text_on_dark: string;
    border: string;
  };
  spacing: {
    xs_px: number;
    sm_px: number;
    md_px: number;
    lg_px: number;
    xl_px: number;
  };
  radius: {
    sm_px: number;
    md_px: number;
    lg_px: number;
  };
  layout: {
    sidebar_width_px: number;
    header_height_px: number;
  };
}

export const DEFAULT_THEME_TOKENS: ThemeTokens = {
  colors: {
    primary: "#165DFF",
    primary_hover: "#4080FF",
    success: "#00B42A",
    warning: "#FF7D00",
    danger: "#F53F3F",
    bg_layout: "#F4F6F9",
    bg_surface: "#FFFFFF",
    bg_sidebar: "#0F172A",
    bg_sidebar_active: "#1E293B",
    text_primary: "#1D2129",
    text_secondary: "#4E5969",
    text_muted: "#86909C",
    text_on_dark: "#F8FAFC",
    border: "#E5E6EB",
  },
  spacing: {
    xs_px: 4,
    sm_px: 8,
    md_px: 16,
    lg_px: 24,
    xl_px: 32,
  },
  radius: {
    sm_px: 4,
    md_px: 8,
    lg_px: 12,
  },
  layout: {
    sidebar_width_px: 240,
    header_height_px: 64,
  },
};
