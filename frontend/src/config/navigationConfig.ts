/**
 * v4.1 前台 6 页闭环真作业台导航定义 + 后台 4 大控制塔配置。
 * 严格遵循《GEO工作台_v4.1掌舵定调与瘦身规范》：
 * - 隐藏冻结询盘脱敏、销售 SOP、重型 OA 每周打卡、微信 1 页长图与前台统计学黑话；
 * - 保留 6 个高密度实战页面，全局采用「列表 + 右侧滑出详情/编辑抽屉」。
 */

export type ViewMode = "client" | "admin";

export type NavKey =
  | "overview"
  | "brain"
  | "keywords_monitor"
  | "competitors_radar"
  | "geo_assets"
  | "tracking";

export type DateRangeKey = "7d" | "30d" | "90d" | "all";

export const DATE_RANGE_OPTIONS: readonly { key: DateRangeKey; label: string; days: number | null }[] = [
  { key: "7d", label: "近 7 天", days: 7 },
  { key: "30d", label: "近 30 天", days: 30 },
  { key: "90d", label: "近 90 天", days: 90 },
  { key: "all", label: "全部周期", days: null },
] as const;

export interface NavItemConfig {
  key: NavKey;
  code: string;
  label: string;
  eyebrow: string;
  desc: string;
}

export const NAV_ITEMS: readonly NavItemConfig[] = [
  {
    key: "overview",
    code: "01",
    label: "总览 & 企业诊断书",
    eyebrow: "01 总览 · 审核发布后的真实数据与企业诊断书",
    desc: "查看审核发布的 6 模块诊断书、红黄绿问题清单与 AI 可见度总盘",
  },
  {
    key: "brain",
    code: "02",
    label: "企业知识大脑",
    eyebrow: "02 知识大脑 · 通用可编辑参数表与人工纠偏记忆",
    desc: "自由增删改企业档案、产品参数/工况/认证及人工纠偏业务边界",
  },
  {
    key: "keywords_monitor",
    code: "03",
    label: "商机词库 & AI 监测排雷",
    eyebrow: "03 词库与监测 · 高意向词库、Query Fan-Out 与错参排雷",
    desc: "管理高意向采购词库，查看 AI 实测原文、祸首 URL 与真机插件回传",
  },
  {
    key: "competitors_radar",
    code: "04",
    label: "同行监控与蓝海雷达",
    eyebrow: "04 竞品与蓝海 · 同行每周变动 Diff 与双证据链蓝海机会",
    desc: "对比同行 AI 声量、跟踪页面每周 Diff 异动，采纳或驳回蓝海机会卡",
  },
  {
    key: "geo_assets",
    code: "05",
    label: "AI 机器规范与资产中心",
    eyebrow: "05 机器规范与资产 · GEO 白盒体检、协议包与分平台真格式",
    desc: "10 秒白盒体检打分、一键重编译协议包、生成各 AI 平台可用格式",
  },
  {
    key: "tracking",
    code: "06",
    label: "优化效果对比与追踪",
    eyebrow: "06 效果追踪 · 改前改后高亮 Diff、爬虫日志与衰减预警",
    desc: "并排对比优化前后 AI 原文、追踪 URL 引用命中、AI 爬虫与衰减预警",
  },
] as const;

export interface ChannelCatalogItem {
  id: string;
  name: string;
  desc: string;
  auditDimension?: string;
}

export const CHANNEL_CATALOG: readonly ChannelCatalogItem[] = [
  { id: "website", name: "企业官网", desc: "GEO 白盒可读性、Schema.org JSON-LD 与移动端适配", auditDimension: "website" },
  { id: "ai_platforms", name: "国内主流 AI", desc: "DeepSeek、豆包、元宝、通义千问、文心一言推荐表现" },
  { id: "search_engine", name: "百度 / 搜狗搜索", desc: "核心品类词与品牌词首页占位及快照收录检测", auditDimension: "seo" },
  { id: "b2b", name: "1688 / 爱采购", desc: "源头工厂店铺认证、型号参数纯文本化与履约说明", auditDimension: "b2b" },
  { id: "wiki_registry", name: "百科 / 工商信息", desc: "企业百科词条与工商沿革口径一致性", auditDimension: "wiki" },
  { id: "wechat", name: "公众号 / 视频号", desc: "微信生态深度原创富文本与腾讯元宝引用命中", auditDimension: "social" },
  { id: "zhihu", name: "知乎 / 头条问答", desc: "专业选型对比回答与豆包/DeepSeek 高权引用源", auditDimension: "social" },
  { id: "subsite", name: "L1 AI 机器档案包", desc: "schema.jsonld / llms.txt / catalog.json / profile.md" },
] as const;

export type AdminTabKey = "gate" | "tenants" | "nodes" | "recipes";

export interface AdminNavItem {
  key: AdminTabKey;
  label: string;
  desc: string;
}

export const ADMIN_NAV_ITEMS: readonly AdminNavItem[] = [
  {
    key: "gate",
    label: "1. 数据审核与发布闸门",
    desc: "草稿态核验确认无误后一键发布至客户前台，确保客户只看到 100% 真实数据",
  },
  {
    key: "tenants",
    label: "2. 工作区、售前诊断与渠道",
    desc: "发起售前一键诊断书与签约转正、管理多租户企业与按客户勾选启用渠道",
  },
  {
    key: "nodes",
    label: "3. 抓取节点、插件与算力预算",
    desc: "查看 Crawl4AI / SearXNG / MinerU / changedetection.io、浏览器插件配对与预算上限",
  },
  {
    key: "recipes",
    label: "4. AI 平台配方、说明书与红线",
    desc: "查看分平台三段式实战使用说明书（仅后台可见）、白盒自检清单与广告法禁用词库",
  },
] as const;

export function findNavItem(key: NavKey): NavItemConfig {
  return NAV_ITEMS.find((item) => item.key === key) ?? NAV_ITEMS[0];
}
