/**
 * 左侧导航与视角配置（全站大白话命名）。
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
        label: "1. 数据总览与待办",
        shortDesc: "全网表现诊断与每日优先处理事项",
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
        label: "2. 企业知识库",
        shortDesc: "公司与产品资料、参数表与缺失信息核对",
        icon: "brain",
        clientVisible: true,
      },
      {
        key: "keywords",
        label: "3. 客户常问词库",
        shortDesc: "客户买前常问词与痛点词分级管理",
        icon: "keywords",
        clientVisible: true,
      },
      {
        key: "radar",
        label: "4. 市场空白机会",
        shortDesc: "高潜力细分场景与同行空白机会",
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
        label: "5. AI 排名与纠错监测",
        shortDesc: "主流 AI 联网实测、参考网页与错漏纠偏",
        icon: "monitor",
        clientVisible: true,
      },
      {
        key: "audit",
        label: "6. 官网与各平台体检",
        shortDesc: "全网 25+ 平台收录核验与官网友好度检查",
        icon: "audit",
        clientVisible: true,
      },
      {
        key: "competitors",
        label: "7. 竞争对手分析",
        shortDesc: "按客户问题对比同行推荐与上榜原因拆解",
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
        label: "8. AI 内容与视频脚本创作",
        shortDesc: "基于已核验企业资料生成各平台专业内容与脚本",
        icon: "content",
        clientVisible: true,
      },
      {
        key: "execution",
        label: "9. 官网引导代码与发布记录",
        shortDesc: "给 AI 看的官网引导文件与外发链接收录追踪",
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
        label: "10. 优化前后效果对比",
        shortDesc: "优化前后逐题对比与多轮真实变化趋势",
        icon: "results",
        clientVisible: true,
      },
      {
        key: "reports",
        label: "11. 一键 AI 诊断与月报",
        shortDesc: "一键 AI 诊断报告、月度战报与可打印网页版",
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

const NAV_STORAGE_KEYS = {
  workspaceId: "geo_selected_ws_id",
  viewMode: "geo_view_mode",
  activePage: "geo_active_page",
} as const;

const VALID_VIEW_MODES: readonly ViewMode[] = ["hall", "workbench", "boss_report", "admin"];
const VALID_PAGE_KEYS: readonly WorkbenchPageKey[] = WORKBENCH_NAV_GROUPS.flatMap((g) =>
  g.items.map((it) => it.key)
);

export function readInitialNavState(clientToken: string): {
  wsId: string;
  mode: ViewMode;
  page: WorkbenchPageKey;
} {
  const params = new URLSearchParams(window.location.search);
  const safeGet = (k: string): string => {
    try {
      return window.localStorage.getItem(k) || "";
    } catch {
      return "";
    }
  };
  const rawWs = clientToken || (params.get("ws") || "").trim() || safeGet(NAV_STORAGE_KEYS.workspaceId).trim();
  const rawMode = (params.get("mode") || "").trim() || safeGet(NAV_STORAGE_KEYS.viewMode).trim();
  const rawPage = (params.get("page") || "").trim() || safeGet(NAV_STORAGE_KEYS.activePage).trim();
  let mode: ViewMode = VALID_VIEW_MODES.includes(rawMode as ViewMode) ? (rawMode as ViewMode) : "workbench";
  if (clientToken && mode === "admin") mode = "workbench";
  const page: WorkbenchPageKey = VALID_PAGE_KEYS.includes(rawPage as WorkbenchPageKey)
    ? (rawPage as WorkbenchPageKey)
    : "home";
  return { wsId: rawWs, mode, page };
}

export function syncNavStateToBrowser(opts: {
  selectedWsId: string;
  viewMode: ViewMode;
  activePage: WorkbenchPageKey;
  isClientPortal: boolean;
  clientToken: string;
}): void {
  const { selectedWsId, viewMode, activePage, isClientPortal, clientToken } = opts;
  try {
    if (!isClientPortal) {
      if (selectedWsId) window.localStorage.setItem(NAV_STORAGE_KEYS.workspaceId, selectedWsId);
      else window.localStorage.removeItem(NAV_STORAGE_KEYS.workspaceId);
    }
    window.localStorage.setItem(NAV_STORAGE_KEYS.viewMode, viewMode);
    window.localStorage.setItem(NAV_STORAGE_KEYS.activePage, activePage);
  } catch {
    // ignore storage errors
  }
  try {
    const params = new URLSearchParams(window.location.search);
    if (isClientPortal) {
      params.set("client_token", clientToken);
      params.delete("ws");
    } else if (selectedWsId) {
      params.set("ws", selectedWsId);
    } else {
      params.delete("ws");
    }
    params.set("mode", viewMode);
    params.set("page", activePage);
    window.history.replaceState(null, "", `${window.location.pathname}?${params.toString()}${window.location.hash}`);
  } catch {
    // ignore history errors
  }
}
