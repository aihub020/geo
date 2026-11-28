/**
 * 前台 6 组 20 入口导航配置（含「关键词库」与「AI 档案子站」，AI 助手与能力门禁标注二期接入）
 * 以及独立「管理员后台」8 大配置模块导航。
 */

export type NavKey =
  | "workspace"
  | "industry"
  | "projects"
  | "opportunity"
  | "keywords"
  | "questions"
  | "monitor"
  | "diagnosis"
  | "competitors"
  | "review"
  | "strategy"
  | "content"
  | "directory"
  | "execute"
  | "performance"
  | "report"
  | "sources"
  | "indicators"
  | "assistant"
  | "agents";

export type DateRangeKey = "7d" | "30d" | "90d" | "all";

export const DATE_RANGE_OPTIONS: readonly { key: DateRangeKey; label: string; days: number | null }[] = [
  { key: "7d", label: "近 7 天", days: 7 },
  { key: "30d", label: "近 30 天", days: 30 },
  { key: "90d", label: "近 90 天", days: 90 },
  { key: "all", label: "全部周期", days: null },
] as const;

export interface NavItemConfig {
  key: NavKey;
  label: string;
  eyebrow: string;
  phase2?: boolean;
}

export interface NavGroupConfig {
  id: string;
  label: string;
  code: string;
  items: NavItemConfig[];
}

export const NAV_GROUPS: readonly NavGroupConfig[] = [
  {
    id: "overview",
    label: "总览",
    code: "00",
    items: [{ key: "workspace", label: "工作台首页", eyebrow: "Workspace · 可见性总览" }],
  },
  {
    id: "discover",
    label: "发现",
    code: "01—02",
    items: [
      { key: "industry", label: "行业研究", eyebrow: "Research · 01 发现" },
      { key: "projects", label: "企业与项目", eyebrow: "Research · 01 发现" },
      { key: "opportunity", label: "商业机会", eyebrow: "Opportunity · 02 发现" },
      { key: "keywords", label: "关键词库", eyebrow: "Keywords · 02 发现" },
      { key: "questions", label: "问题库管理", eyebrow: "Research · 02 发现" },
    ],
  },
  {
    id: "diagnose",
    label: "诊断",
    code: "03—04",
    items: [
      { key: "monitor", label: "GEO 监测", eyebrow: "Monitor · 03 诊断" },
      { key: "diagnosis", label: "GEO 诊断", eyebrow: "Diagnosis · 04 诊断" },
      { key: "competitors", label: "竞品对比", eyebrow: "Monitor · 03 诊断" },
      { key: "review", label: "人工复核", eyebrow: "Diagnosis · 04 诊断" },
    ],
  },
  {
    id: "execute",
    label: "执行",
    code: "05—07",
    items: [
      { key: "strategy", label: "内容策略", eyebrow: "Content · 05 执行" },
      { key: "content", label: "内容生产", eyebrow: "Content · 06 执行" },
      { key: "directory", label: "AI 档案子站", eyebrow: "Directory · 06 执行" },
      { key: "execute", label: "优化执行", eyebrow: "Execute · 07 执行" },
    ],
  },
  {
    id: "verify",
    label: "验证",
    code: "08—09",
    items: [
      { key: "performance", label: "效果分析", eyebrow: "Performance · 08—09 验证" },
      { key: "report", label: "项目报告", eyebrow: "Performance · 08 验证" },
    ],
  },
  {
    id: "system",
    label: "基础与系统",
    code: "SYS",
    items: [
      { key: "sources", label: "数据源登记", eyebrow: "System · 数据源" },
      { key: "indicators", label: "指标注册表", eyebrow: "System · 口径" },
      { key: "assistant", label: "AI 助手", eyebrow: "System · 二期规划", phase2: true },
      { key: "agents", label: "能力门禁", eyebrow: "System · 二期规划", phase2: true },
    ],
  },
] as const;

export type AdminTabKey =
  | "workspaces"
  | "blue_ocean"
  | "questions"
  | "audit_run"
  | "facts_assets"
  | "directory_site"
  | "calibration"
  | "action_ledger";

export interface AdminNavItem {
  key: AdminTabKey;
  label: string;
  desc: string;
}

export const ADMIN_NAV_ITEMS: readonly AdminNavItem[] = [
  { key: "workspaces", label: "1. 工作区与实体管理", desc: "客户工作区、品牌/竞品实体、排他冲突" },
  { key: "blue_ocean", label: "2. 蓝海信号与机会研判", desc: "公开信号拉取、主题聚类、机会卡转问题" },
  { key: "questions", label: "3. 询盘脱敏与题库冻结", desc: "询盘导入脱敏、五维裂变、四象限、题库冻结" },
  { key: "audit_run", label: "4. 体检、采样与幻觉排雷", desc: "6维体检、批量实测、自动判定与幻觉排雷" },
  { key: "facts_assets", label: "5. 画册核验与合规资产", desc: "PDF OCR、事实签收、广告法合规闸门与稿件生成" },
  { key: "directory_site", label: "6. AI 档案子站编译与降级", desc: "L1 自有企业档案子站静态编译、JSON-LD/llms.txt 与停费一键降级" },
  { key: "calibration", label: "7. C 端 10 题校准台", desc: "人工留痕真实 C 端 AI 界面表现，交叉验证 API 一致性" },
  { key: "action_ledger", label: "8. 发布台账与索引提交", desc: "上线 URL 登记、搜索引擎索引提交与 AI 引用命中同步" },
] as const;

export function findNavItem(key: NavKey): NavItemConfig {
  for (const group of NAV_GROUPS) {
    const hit = group.items.find((item) => item.key === key);
    if (hit) return hit;
  }
  return NAV_GROUPS[0].items[0];
}
