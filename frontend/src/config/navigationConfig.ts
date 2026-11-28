/**
 * 左侧导航与视角配置（严格遵循《EXECUTION_PLAN.md》阶段二 2.2 节：5 组 10 页白底圆角分组卡片导航）。
 */

export type ViewMode = "hall" | "workbench" | "boss_report" | "admin";
export type AdminTabKey = string;

export type WorkbenchPageKey =
  | "home"
  | "brain"
  | "keywords"
  | "radar"
  | "monitor"
  | "audit"
  | "competitors"
  | "content"
  | "execution"
  | "results"
  | "reports";

export interface NavItemConfig {
  key: WorkbenchPageKey;
  label: string;
  shortDesc: string;
  icon: WorkbenchPageKey;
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
    label: "总览",
    items: [
      {
        key: "home",
        label: "工作台首页",
        shortDesc: "全网丢单死穴诊断与每日执行优先级导诊",
        icon: "home",
        clientVisible: true,
      },
    ],
  },
  {
    no: "01–03",
    label: "发现",
    items: [
      {
        key: "brain",
        label: "企业数字家底",
        shortDesc: "官网深爬底牌、产品规格表与缺失信息核对",
        icon: "brain",
        clientVisible: true,
      },
      {
        key: "keywords",
        label: "采购词与痛点库",
        shortDesc: "真实买前寻源词与用中工艺痛点词分级管理",
        icon: "keywords",
        clientVisible: true,
      },
      {
        key: "radar",
        label: "行业行情与蓝海",
        shortDesc: "高毛利细分工况与同行空白机会切入卡",
        icon: "radar",
        clientVisible: true,
      },
    ],
  },
  {
    no: "04–06",
    label: "诊断",
    items: [
      {
        key: "monitor",
        label: "AI 监测与排雷",
        shortDesc: "主流 AI 联网批量实测、引用信源与错漏排雷",
        icon: "monitor",
        clientVisible: true,
      },
      {
        key: "audit",
        label: "全网阵地体检",
        shortDesc: "全网 25+ 平台独立语法核验与官网硬伤抓现行",
        icon: "audit",
        clientVisible: true,
      },
      {
        key: "competitors",
        label: "同行拆解对比",
        shortDesc: "按采购题切换对比同行推荐、原话与网页拆解",
        icon: "competitors",
        clientVisible: false,
      },
    ],
  },
  {
    no: "07–08",
    label: "执行",
    items: [
      {
        key: "content",
        label: "分平台内容车间",
        shortDesc: "基于已核验参数卡与可调 Prompt 生成差异化专业内容",
        icon: "content",
        clientVisible: true,
      },
      {
        key: "execution",
        label: "基建整改与台账",
        shortDesc: "官网傻瓜复制成品工坊与外发链接收录追踪台账",
        icon: "execution",
        clientVisible: true,
      },
    ],
  },
  {
    no: "09–10",
    label: "验证",
    items: [
      {
        key: "results",
        label: "前后效果对比",
        shortDesc: "冻结题库基线 vs 复测逐题对比与真实趋势追踪",
        icon: "results",
        clientVisible: true,
      },
      {
        key: "reports",
        label: "项目交付报告",
        shortDesc: "老板 3 屏诊断书、微信简报与可打印交付报告",
        icon: "reports",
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
