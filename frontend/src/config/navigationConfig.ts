/**
 * 7 栏标准导航配置中心（严格对应 docs/SPEC.md 6.1 节）。
 */

export type NavKey =
  | "overview"
  | "blue_ocean"
  | "question_bank"
  | "audit_and_run"
  | "facts_and_assets"
  | "action_ledger"
  | "retest_and_report";

export interface NavModuleItem {
  key: NavKey;
  label: string;
  deliverable: string;
  summary: string;
  plannedFeatures: string[];
  milestoneCards: string;
}

export const WORKBENCH_NAV_ITEMS: readonly NavModuleItem[] = [
  {
    key: "overview",
    label: "1. 总览",
    deliverable: "经营与风险驾驶舱",
    summary: "客户工作区切换、月度 API 成本与预算进度、同品类排他冲突红色告警、证书到期预警与通道健康灯。",
    plannedFeatures: [
      "客户工作区快速切换与月度预算使用率监控",
      "同行业核心品类/地域排他冲突自动扫描横幅",
      "资质证书（ISO / 涉水批件等）30 天到期预警",
      "各采集通道成功率与联网触发率健康状态灯",
    ],
    milestoneCards: "T-03 / T-07",
  },
  {
    key: "blue_ocean",
    label: "2. 蓝海情报",
    deliverable: "《蓝海机会卡》与《行业机会月报》",
    summary: "聚合政策、OpenAlex 论文、扩产公告与竞品 AI 声量异动，计算趋势加速度与企业能力匹配度。",
    plannedFeatures: [
      "RSSHub / changedetection.io / OpenAlex 公开信号拉取",
      "动态主题聚类与近 8 周趋势加速度曲线（ECharts）",
      "双类独立证据研判与《蓝海机会卡》筛选",
      "一键将高潜机会转入 GEO 问题库 & 导出无私数据行业月报",
    ],
    milestoneCards: "T-11 ~ T-13",
  },
  {
    key: "question_bank",
    label: "3. 问题库",
    deliverable: "商机四象限矩阵与冻结考核题库",
    summary: "脱敏询盘抽取真实提问，按工况裂变去重，自动划分商机四象限并冻结实验组与对照组。",
    plannedFeatures: [
      "客户询盘导入自动脱敏预览（屏蔽手机号/邮箱/人名/公司名）",
      "按「品类 × 意图 × 角色 × 地域 × 工况」智能裂变与同义聚类",
      "商机四象限视图（蓝海区 / 同行偷家区 / 红海区 / 放弃区）",
      "实验组与对照组比例实时校验（强制 >= 30%）及题库不可变冻结",
    ],
    milestoneCards: "T-06",
  },
  {
    key: "audit_and_run",
    label: "4. 摸底与体检",
    deliverable: "《网络营销体检与流程诊断清单》",
    summary: "全网 6 维体检、内部获客流程诊断、带预算与 MDE 闸门的批量实测及 AI 幻觉负面排雷。",
    plannedFeatures: [
      "官网（TDK / JSON-LD / AI 爬虫 robots）及 B2B/百科/自媒体 6 维体检",
      "历史询盘响应时效与 AI 渠道占比诊断",
      "批量实测发起弹窗（强制展示预估费用与最小可检测变化 MDE）",
      "AI 幻觉参数冲突排雷（直达误导信源 URL）与 C 端 10 题校准台",
    ],
    milestoneCards: "T-05 / T-07 ~ T-09",
  },
  {
    key: "facts_and_assets",
    label: "5. 事实与资产",
    deliverable: "《客户事实确认单》、L1 档案页与合规稿件",
    summary: "企业画册与检测报告结构化解析、左右对照核验签收、广告法/AIGC 合规闸门及自有档案库静态编译。",
    plannedFeatures: [
      "PDF 画册与扫描证书异步解析（Docling + RapidOCR 精确到页码）",
      "事实卡左右对照核验台与《客户事实确认单》导出",
      "强制合规闸门（拦截广告法禁用词与 [待确认] 未核验占位符）",
      "L1 工业企业 AI 档案库编译（含 JSON-LD / catalog.json / 停费一键降级）",
    ],
    milestoneCards: "T-04 / T-14 ~ T-16",
  },
  {
    key: "action_ledger",
    label: "6. 执行台账",
    deliverable: "可溯源发布执行台账",
    summary: "管理人工发布队列，登记真实上线 URL、平台与关联问题，跟踪主流搜索引擎索引提交状态。",
    plannedFeatures: [
      "待发布合规资产队列（一键复制正文与跳转目标平台）",
      "回填真实发布 URL、发布日期并绑定考核问题簇",
      "百度 / 头条 / 搜狗 / 360 / IndexNow 索引提交状态清单",
    ],
    milestoneCards: "T-17",
  },
  {
    key: "retest_and_report",
    label: "7. 复测与报告",
    deliverable: "《AI 可见度体检报告》与《月度考核报告》",
    summary: "冻结题库同通道复测，叠加执行动作时间轴标线、引用命中铁证、对照组双重差分（DiD）与原文并排对比。",
    plannedFeatures: [
      "通道指纹漂移检测（模型升级自动标红置灰告警）",
      "曝光率 E / 提及率 M / 推荐率 R 与问题级 Bootstrap 95% 置信区间",
      "趋势图叠加执行动作时间轴标线 + 我方发布 URL 引用命中明细",
      "同一问题优化前后回答并排高亮对比与高颜值 PDF 报告一键导出",
    ],
    milestoneCards: "T-10 / T-18 / T-19",
  },
] as const;
