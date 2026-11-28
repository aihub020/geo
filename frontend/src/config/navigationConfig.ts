/**
 * OA 协同前台 5 组 13 页导航定义、9 大弹性渠道目录与 5 大超管模块配置。
 */

export type ViewMode = "oa" | "boss" | "admin";

export type NavKey =
  | "home"
  | "brain"
  | "radar"
  | "keywords"
  | "audit"
  | "monitor"
  | "competitors"
  | "inquiries"
  | "content"
  | "subsite"
  | "sales"
  | "results"
  | "reports";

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
}

export interface NavGroupConfig {
  id: string;
  label: string;
  subLabel?: string;
  code: string;
  items: NavItemConfig[];
}

export const NAV_GROUPS: readonly NavGroupConfig[] = [
  {
    id: "overview",
    label: "战略总览",
    code: "00",
    items: [{ key: "home", label: "工作台首页", eyebrow: "00 战略总览 · 每日 OA 协同作战桌" }],
  },
  {
    id: "discover",
    label: "发现",
    subLabel: "养大脑 · 找增量",
    code: "01",
    items: [
      { key: "brain", label: "企业知识大脑", eyebrow: "01 发现 · 企业动态知识大脑" },
      { key: "radar", label: "行情与增量雷达", eyebrow: "01 发现 · 行业行情与增量机会" },
      { key: "keywords", label: "AI 商机词库", eyebrow: "01 发现 · AI 智能算词与微调" },
    ],
  },
  {
    id: "diagnose",
    label: "诊断",
    subLabel: "查全网 · 扒同行",
    code: "02",
    items: [
      { key: "audit", label: "全渠道体检", eyebrow: "02 诊断 · 弹性全渠道体检" },
      { key: "monitor", label: "AI 监测与错参排雷", eyebrow: "02 诊断 · AI 实测与错参排雷" },
      { key: "competitors", label: "同行底牌对标", eyebrow: "02 诊断 · 同行表现与信源拆解" },
      { key: "inquiries", label: "询盘与销售诊断", eyebrow: "02 诊断 · 询盘脱敏与响应诊断" },
    ],
  },
  {
    id: "execute",
    label: "执行",
    subLabel: "多态智造 · 助销售",
    code: "03",
    items: [
      { key: "content", label: "分平台内容智造", eyebrow: "03 执行 · 分平台同源多态智造" },
      { key: "subsite", label: "企业 AI 专属子站", eyebrow: "03 执行 · 企业 AI 专属子站" },
      { key: "sales", label: "销售赋能与协同工单", eyebrow: "03 执行 · 销售武器与发布追踪" },
    ],
  },
  {
    id: "verify",
    label: "验证",
    subLabel: "看实效 · 促进化",
    code: "04",
    items: [
      { key: "results", label: "效果与转化复盘", eyebrow: "04 验证 · 前后实效与大脑进化" },
      { key: "reports", label: "全景报告中心", eyebrow: "04 验证 · 商业报告交付中心" },
    ],
  },
] as const;

export interface ChannelCatalogItem {
  id: string;
  name: string;
  desc: string;
  auditDimension?: string;
}

export const CHANNEL_CATALOG: readonly ChannelCatalogItem[] = [
  { id: "website", name: "企业官网", desc: "抓取可读性、结构化名片标记与移动端适配", auditDimension: "website" },
  { id: "ai_platforms", name: "国内主流 AI", desc: "DeepSeek、豆包、元宝、通义千问、文心一言推荐表现" },
  { id: "search_engine", name: "百度 / 搜狗搜索", desc: "核心品类词与品牌词首页占位及快照收录检测", auditDimension: "seo" },
  { id: "b2b", name: "1688 / 爱采购", desc: "源头工厂店铺认证、型号参数文字化与报价完整度", auditDimension: "b2b" },
  { id: "wiki_registry", name: "百科 / 工商信息", desc: "企业百科词条与企查查/爱企查历史沿革口径一致性", auditDimension: "wiki" },
  { id: "wechat", name: "公众号 / 视频号", desc: "微信生态深度实证长文更新与元宝引用命中", auditDimension: "social" },
  { id: "zhihu", name: "知乎专栏", desc: "专业选型对比回答与豆包/DeepSeek 高权引用源沉淀", auditDimension: "social" },
  { id: "douyin", name: "抖音短视频", desc: "车间实测与排障口播短视频及字节系生态联动", auditDimension: "social" },
  { id: "subsite", name: "企业 AI 专属子站", desc: "零障碍机器可读企业说明书与分工况领样暗号转化页" },
] as const;

export type AdminTabKey = "tenants" | "packs" | "drift" | "nodes" | "compliance";

export interface AdminNavItem {
  key: AdminTabKey;
  label: string;
  desc: string;
}

export const ADMIN_NAV_ITEMS: readonly AdminNavItem[] = [
  { key: "tenants", label: "1. 企业开户与弹性渠道授权", desc: "管理服务企业、排他检测、按企业开关渠道模块及子站停费降级" },
  { key: "packs", label: "2. 行业知识包中心", desc: "管理跨行业外置种子词库、特殊单位换算与主流平台清单" },
  { key: "drift", label: "3. AI 平台配方与漂移监控", desc: "查看各大 AI 近 30 天引用信源生态偏好及多态编译配方" },
  { key: "nodes", label: "4. 抓取节点与算力预算账本", desc: "监控 SearXNG / Crawl4AI / MinerU 节点、大模型通道及月度预算" },
  { key: "compliance", label: "5. 全局涉法词库与金标进化池", desc: "在线维护广告法绝对化禁用词库，复核边界纠偏样本" },
] as const;

export function findNavItem(key: NavKey): NavItemConfig {
  for (const group of NAV_GROUPS) {
    const hit = group.items.find((item) => item.key === key);
    if (hit) return hit;
  }
  return NAV_GROUPS[0].items[0];
}
