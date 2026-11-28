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
    primary: "#1B4D8F",
    primary_hover: "#3B72D9",
    success: "#0B7A57",
    warning: "#9A6316",
    danger: "#B43427",
    bg_layout: "#F6F8FB",
    bg_surface: "#FFFFFF",
    bg_sidebar: "#FFFFFF",
    bg_sidebar_active: "#E8F0FD",
    text_primary: "#14202F",
    text_secondary: "#4A5768",
    text_muted: "#5F6B7E",
    text_on_dark: "#FFFFFF",
    border: "#E6EBF2",
  },
  spacing: {
    xs_px: 4,
    sm_px: 8,
    md_px: 16,
    lg_px: 24,
    xl_px: 32,
  },
  radius: {
    sm_px: 8,
    md_px: 12,
    lg_px: 16,
  },
  layout: {
    sidebar_width_px: 256,
    header_height_px: 66,
  },
};

export function applyThemeCssVariables(tokens: ThemeTokens): void {
  const root = document.documentElement;
  root.style.setProperty("--brand", tokens.colors.primary);
  root.style.setProperty("--brand-bright", tokens.colors.primary_hover);
  root.style.setProperty("--ok", tokens.colors.success);
  root.style.setProperty("--warn", tokens.colors.warning);
  root.style.setProperty("--danger", tokens.colors.danger);
  root.style.setProperty("--bg", tokens.colors.bg_layout);
  root.style.setProperty("--card", tokens.colors.bg_surface);
  root.style.setProperty("--line", tokens.colors.border);
  root.style.setProperty("--t1", tokens.colors.text_primary);
  root.style.setProperty("--t2", tokens.colors.text_secondary);
  root.style.setProperty("--t3", tokens.colors.text_muted);
  root.style.setProperty("--r-sm", `${tokens.radius.sm_px}px`);
  root.style.setProperty("--r-md", `${tokens.radius.md_px}px`);
  root.style.setProperty("--r-lg", `${tokens.radius.lg_px}px`);
  root.style.setProperty("--sidebar-w", `${tokens.layout.sidebar_width_px}px`);
  root.style.setProperty("--header-h", `${tokens.layout.header_height_px}px`);
}
