/**
 * 左侧导航与视角配置（严格遵循《重构定型总方案》第二章 2.3 节：5 大分组 · 10 个纯干活实操子页，零技术黑话）。
 */

export type ViewMode = "hall" | "workbench" | "boss_report" | "admin";
export type AdminTabKey = string;

export type WorkbenchPageKey =
  | "home"
  | "brain"
  | "keywords"
  | "radar"
  | "audit"
  | "monitor"
  | "competitors"
  | "content"
  | "subsite"
  | "results";

export interface NavItemConfig {
  key: WorkbenchPageKey;
  label: string;
  shortDesc: string;
  icon: string;
  clientVisible: boolean;
}

export interface NavGroupConfig {
  no: string;
  label: string;
  items: NavItemConfig[];
}

export const WORKBENCH_NAV_GROUPS: NavGroupConfig[] = [
  {
    no: "00",
    label: "总览导诊",
    items: [
      {
        key: "home",
        label: "问题总单与全景导诊",
        shortDesc: "按丢单严重度排好优先级，点哪条直接去解决哪条",
        icon: "🎯",
        clientVisible: true,
      },
    ],
  },
  {
    no: "01",
    label: "企业与词",
    items: [
      {
        key: "brain",
        label: "企业基本资料库",
        shortDesc: "官网自动抓回的公司底牌、产品规格表与画册核对",
        icon: "🏭",
        clientVisible: true,
      },
      {
        key: "keywords",
        label: "采购词库与痛点挖掘",
        shortDesc: "真实搜索下拉联想词与买家高频追问分级管理",
        icon: "🔍",
        clientVisible: true,
      },
      {
        key: "radar",
        label: "行业行情与蓝海挖掘",
        shortDesc: "发现高毛利细分工况与同行尚未覆盖的增量机会",
        icon: "🧭",
        clientVisible: true,
      },
    ],
  },
  {
    no: "02",
    label: "诊断扒皮",
    items: [
      {
        key: "audit",
        label: "全网阵地体检",
        shortDesc: "全网 25+ 平台公开覆盖四步闭环体检与官网修改清单",
        icon: "🩺",
        clientVisible: true,
      },
      {
        key: "monitor",
        label: "AI 监测与错漏排雷",
        shortDesc: "主流 AI 推荐对比与错误信息/旧电话左右对照排雷",
        icon: "🛡️",
        clientVisible: true,
      },
      {
        key: "competitors",
        label: "同行拆解与动态监控",
        shortDesc: "可自定义表头的同行对比表、网页盲区扒皮与改版监控",
        icon: "⚔️",
        clientVisible: false,
      },
    ],
  },
  {
    no: "03",
    label: "落地解决",
    items: [
      {
        key: "content",
        label: "分平台内容生产车间",
        shortDesc: "9 类平台专属成品排版、公众号富文本直贴与违禁词把关",
        icon: "✍️",
        clientVisible: true,
      },
      {
        key: "subsite",
        label: "AI 说明书子站与台账",
        shortDesc: "发布链接收录追踪、销售应答话术与企业专属说明书页",
        icon: "🚀",
        clientVisible: true,
      },
    ],
  },
  {
    no: "04",
    label: "效果验证",
    items: [
      {
        key: "results",
        label: "前后效果对比与报告",
        shortDesc: "改前改后原话高亮对照、增长曲线与 3 大老板交付报告",
        icon: "📈",
        clientVisible: true,
      },
    ],
  },
];

export function findNavItem(key: WorkbenchPageKey): NavItemConfig {
  for (const g of WORKBENCH_NAV_GROUPS) {
    const found = g.items.find((it) => it.key === key);
    if (found) return found;
  }
  return WORKBENCH_NAV_GROUPS[0].items[0];
}
