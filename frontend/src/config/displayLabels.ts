/**
 * 全站中文枚举字典映射（严禁界面直接裸露后端英文枚举值）。
 */

export const QUESTION_SOURCE_LABELS: Record<string, string> = {
  inquiry: "真实询盘",
  sales_form: "销售表单",
  suggest: "搜索下拉联想",
  qa: "行业问答",
  ai_followup: "AI 追问拓展",
  tender: "招标需求",
  competitor: "同行对比词",
  llm_expand: "AI 智能拓词",
  manual: "人工录入",
};

export const EVIDENCE_SOURCE_LABELS: Record<string, string> = {
  signal: "行业公开信号",
  answer: "AI 实测回答",
  inquiry: "真实客户询盘",
};

export const RUN_TYPE_LABELS: Record<string, string> = {
  baseline: "基线摸底",
  retest: "优化后复测",
  explore: "探索测试",
  calibration: "手机端核对",
};

export const RUN_STATUS_LABELS: Record<string, string> = {
  created: "已创建",
  budget_rejected: "预算拦截",
  running: "运行中",
  completed: "已完成",
  failed: "执行失败",
  suspected_outage: "通道疑似异常",
  judge_bug_blocked: "判定校验拦截",
  ok: "正常",
  skipped: "已跳过",
  warn: "需注意",
  error: "失败",
  fail: "失败",
};

export const MENTION_STANCE_LABELS: Record<string, string> = {
  positive: "正向推荐",
  neutral: "中性提及",
  negative: "负面提醒",
};

export const PLATFORM_CATEGORY_LABELS: Record<string, string> = {
  website: "企业官网",
  media: "自媒体与社区",
  b2b: "B2B 平台",
  search: "搜索引擎",
  wiki_registry: "百科与工商",
  ai: "主流 AI",
};

export const CHANNEL_KIND_LABELS: Record<string, string> = {
  api_proxy: "在线大模型接口",
  consumer_manual: "手机/网页端人工核对",
  search_probe: "联网搜索探测",
};

export const ACTION_TYPE_LABELS: Record<string, string> = {
  l2_article_publish: "外发文章/视频发布",
  l1_directory_compile: "官网引导文件生成",
  site_fix_pack: "官网代码整改",
  l3_qa_seed: "问答社区发布",
  media_publish: "自媒体平台发布",
};

export const DATA_HEALTH_LABELS: Record<string, string> = {
  workspaces: "建档企业数",
  answer_records: "AI 回答存证数",
  citations: "参考网页链接数",
  monitoring_runs: "实测任务批次数",
  fact_cards: "企业资料条目数",
  entities: "企业及同行主体数",
};

export const PUBLISH_PLATFORM_LABELS: Record<string, string> = {
  wechat_mp: "微信公众号",
  zhihu: "知乎",
  sohu: "搜狐号",
  xiaohongshu: "小红书",
  douyin: "抖音",
  "1688": "阿里巴巴 1688",
  baijiahao: "百家号",
};

export function formatDisplayLabel(
  dict: Record<string, string>,
  key: string | null | undefined,
  fallback = "未分类"
): string {
  if (!key) return fallback;
  return dict[key] || key;
}
