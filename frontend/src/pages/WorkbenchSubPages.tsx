import React, { useEffect, useMemo, useState } from "react";
import { message } from "antd";
import type { EChartsCoreOption } from "echarts";
import { EChartBox } from "../components/ui/EChartBox";
import type { DrillMetricCode } from "../components/ui/EvidenceDetailView";
import { KpiCard } from "../components/ui/KpiCard";
import {
  CheckListCard,
  EmptyChartHint,
  HBarCard,
  StatusSpecCard,
} from "../components/ui/PrototypeBlocks";
import type { AdminTabKey, NavKey } from "../config/navigationConfig";
import { ActionLogListResult, fetchActionLogs } from "../services/actionApi";
import { AssetListResult, fetchWorkspaceAssets } from "../services/assetApi";
import type { AuditOverviewResult } from "../services/auditApi";
import { CalibrationRunItem, fetchCalibrationRuns } from "../services/calibrationApi";
import {
  FactCardItem,
  SourceDocumentItem,
  fetchDocuments,
  fetchFactCards,
} from "../services/factApi";
import type { HallucinationRiskItem } from "../services/judgeApi";
import type { QuestionItem, QuestionSetItem } from "../services/questionApi";
import {
  MetricsOverviewResult,
  exportMonthlyAssessmentReport,
  exportVisibilityReport,
} from "../services/reportApi";
import type { ChannelSummaryItem, MonitoringRunItem } from "../services/runApi";
import {
  OpportunityListResult,
  SignalListResult,
  TopicListResult,
  exportIndustryOpportunityReport,
  fetchSignalTopics,
  fetchSignalsList,
  fetchWorkspaceOpportunities,
} from "../services/signalApi";
import type {
  ConflictCheckResult,
  EntityItem,
  IndustryPackDetail,
  WorkspaceItem,
} from "../services/workspaceApi";

interface SubPageProps {
  pageKey: NavKey;
  workspaces: WorkspaceItem[];
  workspace: WorkspaceItem | null;
  industryPacks: IndustryPackDetail[];
  entities: EntityItem[];
  conflictResult: ConflictCheckResult | null;
  overview: MetricsOverviewResult | null;
  channels: ChannelSummaryItem[];
  runs: MonitoringRunItem[];
  questions: QuestionItem[];
  questionSets: QuestionSetItem[];
  audits: AuditOverviewResult | null;
  hallucinations: HallucinationRiskItem[];
  onNavigate: (key: NavKey) => void;
  onDrill: (code: DrillMetricCode) => void;
  onOpenAdmin: (tab: AdminTabKey) => void;
  onOpenCostConfirm: () => void;
}

function pct(v: number | undefined | null): string {
  if (v === undefined || v === null || Number.isNaN(v)) return "N/A";
  return `${(v * 100).toFixed(1)}%`;
}

export const WorkbenchSubPages: React.FC<SubPageProps> = ({
  pageKey,
  workspaces,
  workspace,
  industryPacks,
  entities,
  conflictResult,
  overview,
  channels,
  runs,
  questions,
  questionSets,
  audits,
  hallucinations,
  onNavigate,
  onDrill,
  onOpenAdmin,
  onOpenCostConfirm,
}) => {
  const [signals, setSignals] = useState<SignalListResult | null>(null);
  const [topics, setTopics] = useState<TopicListResult | null>(null);
  const [opps, setOpps] = useState<OpportunityListResult | null>(null);
  const [calRuns, setCalRuns] = useState<CalibrationRunItem[]>([]);
  const [docs, setDocs] = useState<SourceDocumentItem[]>([]);
  const [facts, setFacts] = useState<FactCardItem[]>([]);
  const [assets, setAssets] = useState<AssetListResult | null>(null);
  const [actions, setActions] = useState<ActionLogListResult | null>(null);
  const [exporting, setExporting] = useState<string | null>(null);

  useEffect(() => {
    const wsId = workspace?.id;
    const packId = workspace?.industry_pack;
    if (pageKey === "industry" || pageKey === "keywords") {
      fetchSignalsList({ industry_pack: packId, workspace_id: wsId, limit: 30 })
        .then(setSignals)
        .catch(() => setSignals(null));
      fetchSignalTopics({ industry_pack: packId, workspace_id: wsId })
        .then(setTopics)
        .catch(() => setTopics(null));
    }
    if (pageKey === "opportunity" && wsId) {
      fetchWorkspaceOpportunities(wsId).then(setOpps).catch(() => setOpps(null));
    }
    if (pageKey === "review" && wsId) {
      fetchCalibrationRuns(wsId).then(setCalRuns).catch(() => setCalRuns([]));
    }
    if ((pageKey === "content" || pageKey === "strategy") && wsId) {
      fetchDocuments(wsId).then(setDocs).catch(() => setDocs([]));
      fetchFactCards(wsId).then(setFacts).catch(() => setFacts([]));
      fetchWorkspaceAssets(wsId).then(setAssets).catch(() => setAssets(null));
    }
    if (pageKey === "execute" && wsId) {
      fetchActionLogs(wsId).then(setActions).catch(() => setActions(null));
    }
  }, [pageKey, workspace?.id, workspace?.industry_pack]);

  const currentPack = useMemo(
    () => industryPacks.find((p) => p.pack_id === workspace?.industry_pack) ?? industryPacks[0] ?? null,
    [industryPacks, workspace?.industry_pack]
  );

  // ================= 1. 行业研究 =================
  const topicLineOption = useMemo<EChartsCoreOption>(() => {
    const first = topics?.topics?.[0];
    const pts = first?.weekly_counts ?? [];
    return {
      tooltip: { trigger: "axis" },
      legend: { bottom: 0, textStyle: { color: "#4A5768", fontSize: 12 } },
      grid: { top: 24, left: 42, right: 20, bottom: 40 },
      xAxis: { type: "category", data: pts.map((p) => p.week) },
      yAxis: { type: "value" },
      series: (topics?.topics ?? []).slice(0, 3).map((t, idx) => ({
        name: t.topic_label,
        type: "line",
        smooth: true,
        data: t.weekly_counts.map((w) => w.count),
        itemStyle: { color: idx === 0 ? "#1B4D8F" : idx === 1 ? "#5B8DEF" : "#9FBFEF" },
      })),
    };
  }, [topics]);

  if (pageKey === "industry") {
    const sigCount = signals?.summary.public_count ?? 0;
    const topicCount = topics?.topic_count ?? 0;
    const qualifiedCount = topics?.qualified_topic_count ?? 0;
    const byType = signals?.summary.by_signal_type ?? {};
    const maxType = Math.max(1, ...Object.values(byType), 1);

    return (
      <div>
        <div className="page-head">
          <div>
            <div className="eyebrow">Research · 01 发现</div>
            <h1>行业研究</h1>
            <p className="lede">聚合公开行业政策、论文、扩产公告与动态主题聚类，为商业机会与问题库提供可追溯输入。</p>
          </div>
          <div className="actions">
            <button type="button" className="geo-btn" onClick={() => onNavigate("opportunity")}>
              查看商业机会
            </button>
            <button type="button" className="geo-btn primary" onClick={() => onOpenAdmin("blue_ocean")}>
              前往后台拉取信号
            </button>
          </div>
        </div>

        <div className="sec-title"><span className="n">01</span>核心指标 · 点击可跳转关联板块</div>
        <div className="kpi-row">
          <KpiCard label="公开行业信号" value={String(sigCount)} unit="条" tagText="RSS / OpenAlex" tagTone="brand" deltaText="自动去重入库" metaText="点击查看商业机会研判" onClick={() => onNavigate("opportunity")} />
          <KpiCard label="动态主题簇" value={String(topicCount)} unit="个" tagText="近 8 周" tagTone="ok" deltaText={`加速达标 ${qualifiedCount} 个`} metaText="点击查看关键词库" onClick={() => onNavigate("keywords")} />
          <KpiCard label="覆盖行业问题" value={String(questions.length)} unit="题" tagText="问题库" tagTone="neutral" deltaText={`已冻结 ${questionSets.filter((s) => s.is_frozen).length} 套`} metaText="点击进入问题库管理" onClick={() => onNavigate("questions")} />
          <KpiCard label="行业词典包" value={currentPack ? `v${currentPack.version}` : "未加载"} tagText={currentPack?.name ?? "默认"} tagTone="brand" deltaText={`种子词 ${(currentPack?.seed_keywords.products.length ?? 0) + (currentPack?.seed_keywords.applications.length ?? 0)} 个`} metaText="与通用底层算法解耦" onClick={() => onNavigate("keywords")} />
        </div>

        <div className="sec-title sec-gap"><span className="n">02</span>趋势与信号分布</div>
        <div className="dash">
          <div className="col-stack">
            <section className="geo-card">
              <div className="card-head">
                <div><h2>行业主题热度趋势</h2><p className="sub">近 8 周动态聚类主题的公开信号出现频次</p></div>
              </div>
              {(topics?.topics?.length ?? 0) > 0 ? (
                <EChartBox option={topicLineOption} height={265} />
              ) : (
                <EmptyChartHint
                  title="暂无主题聚类趋势数据"
                  desc="后台尚未拉取公开信号或执行主题聚类，前往管理员后台拉取后自动点亮。"
                  adminTab="blue_ocean"
                  actionLabel="前往后台拉取公开信号"
                  onOpenAdmin={onOpenAdmin}
                />
              )}
            </section>

            <section className="geo-card">
              <div className="card-head">
                <div><h2>最新公开信号档案</h2><p className="sub">每条信号保留来源与发布时间，可追溯原始链接</p></div>
              </div>
              <table className="geo-tbl" style={{ marginTop: 0 }}>
                <thead><tr><th>来源</th><th>信号标题</th><th>类型</th></tr></thead>
                <tbody>
                  {(signals?.items ?? []).slice(0, 6).map((s) => (
                    <tr key={s.id}>
                      <td><span className="geo-tag neutral">{s.source_name || s.provider}</span></td>
                      <td>{s.title}</td>
                      <td>{s.signal_type}</td>
                    </tr>
                  ))}
                  {(signals?.items?.length ?? 0) === 0 && (
                    <tr><td colSpan={3} style={{ color: "var(--t3)" }}>暂无公开信号记录，请在管理员后台执行信号拉取。</td></tr>
                  )}
                </tbody>
              </table>
            </section>
          </div>

          <div className="col-stack">
            <HBarCard
              title="信号来源类型分布"
              sub="按已入库公开信号分类统计"
              rows={
                Object.keys(byType).length > 0
                  ? Object.entries(byType).map(([k, v], i) => ({
                      label: k,
                      pct: (v / maxType) * 100,
                      valueText: `${v} 条`,
                      color: i === 0 ? "#1B4D8F" : i === 1 ? "#5B8DEF" : "#9FBFEF",
                    }))
                  : [{ label: "暂无分类信号", pct: 0, valueText: "0 条", color: "#C9DCF6" }]
              }
              foot="对外《行业机会月报》自动剥离客户私有数据，仅使用公开信号。"
            />
            <StatusSpecCard />
          </div>
        </div>
      </div>
    );
  }

  // ================= 2. 企业与项目 =================
  if (pageKey === "projects") {
    const selfCount = entities.filter((e) => e.role === "self").length;
    const compCount = entities.filter((e) => e.role === "competitor").length;
    const domainCount = entities.reduce((acc, e) => acc + e.domains.length, 0);
    const donutOpt: EChartsCoreOption = {
      tooltip: { trigger: "item" },
      legend: { bottom: 0 },
      series: [
        {
          type: "pie",
          radius: ["50%", "74%"],
          data: [
            { name: "我方主体", value: selfCount, itemStyle: { color: "#1B4D8F" } },
            { name: "对标竞品", value: compCount, itemStyle: { color: "#5B8DEF" } },
            { name: "绑定域名", value: domainCount, itemStyle: { color: "#9FBFEF" } },
          ],
        },
      ],
    };

    return (
      <div>
        <div className="page-head">
          <div>
            <div className="eyebrow">Research · 01 发现</div>
            <h1>企业与项目</h1>
            <p className="lede">企业、品牌、关联主体、竞品与域名分列管理；多租户工作区严格隔离，自动扫描排他冲突。</p>
          </div>
          <div className="actions">
            <button type="button" className="geo-btn primary" onClick={() => onOpenAdmin("workspaces")}>
              前往后台维护实体
            </button>
          </div>
        </div>

        <div className="sec-title"><span className="n">01</span>核心指标</div>
        <div className="kpi-row">
          <KpiCard label="登记实体总数" value={String(entities.length)} unit="个" tagText="分列管理" tagTone="brand" deltaText={`工作区总数 ${workspaces.length} 个`} metaText="当前工作区严格隔离" />
          <KpiCard label="我方主体" value={String(selfCount)} unit="个" tagText="含关联公司" tagTone="ok" deltaText="支持多别名自动归并" metaText="点击查看竞品对比" onClick={() => onNavigate("competitors")} />
          <KpiCard label="对标竞品" value={String(compCount)} unit="个" tagText="竞对组" tagTone="neutral" deltaText="同问题集公平对比" metaText="点击查看竞品对比" onClick={() => onNavigate("competitors")} />
          <KpiCard
            label="排他冲突扫描"
            value={String(conflictResult?.conflicts.length ?? 0)}
            unit="起"
            tagText={conflictResult?.has_conflict ? "存在冲突" : "✓ 正常"}
            tagTone={conflictResult?.has_conflict ? "danger" : "ok"}
            deltaText={workspace?.is_exclusive ? "当前客户已启用排他保护" : "普通服务等级"}
            metaText="自动校验同品类/同地域重叠"
          />
        </div>

        <div className="sec-title sec-gap"><span className="n">02</span>实体登记表与环境检查</div>
        <div className="dash">
          <div className="col-stack">
            <section className="geo-card">
              <div className="card-head">
                <div><h2>实体登记表（{workspace?.name ?? "未选择"}）</h2><p className="sub">实体角色 / 别名映射 / 绑定官网域名</p></div>
              </div>
              <table className="geo-tbl" style={{ marginTop: 0 }}>
                <thead><tr><th>角色</th><th>实体名称</th><th>别名</th><th>域名</th></tr></thead>
                <tbody>
                  {entities.map((e) => (
                    <tr key={e.id}>
                      <td><span className={`geo-tag ${e.role === "self" ? "brand" : "neutral"}`}>{e.role === "self" ? "我方" : "竞品"}</span></td>
                      <td><strong>{e.name}</strong></td>
                      <td>{e.aliases.join(" / ") || "—"}</td>
                      <td>{e.domains.join(" / ") || "—"}</td>
                    </tr>
                  ))}
                  {entities.length === 0 && (
                    <tr><td colSpan={4} style={{ color: "var(--t3)" }}>暂无实体，前往「管理员后台 → 工作区与实体管理」登记。</td></tr>
                  )}
                </tbody>
              </table>
            </section>

            <section className="geo-card">
              <div className="card-head"><div><h2>实体结构分布</h2><p className="sub">我方主体、竞品与域名分列占比</p></div></div>
              {entities.length > 0 ? (
                <EChartBox option={donutOpt} height={240} />
              ) : (
                <EmptyChartHint title="暂无实体结构数据" desc="在管理员后台登记我方与竞品实体后自动呈现。" adminTab="workspaces" onOpenAdmin={onOpenAdmin} />
              )}
            </section>
          </div>

          <div className="col-stack">
            <CheckListCard
              title="项目环境检查"
              sub="正式采样与汇报前自动核验"
              items={[
                { title: "多租户 workspace_id 隔离", note: `当前工作区：${workspace?.name ?? "未选择"}`, status: workspace ? "y" : "n" },
                { title: "冻结考核题库就绪", note: `已冻结 ${questionSets.filter((q) => q.is_frozen).length} 个版本`, status: questionSets.some((q) => q.is_frozen) ? "y" : "w" },
                { title: "竞品对标组已绑定", note: `已登记 ${compCount} 家行业竞品`, status: compCount > 0 ? "y" : "w" },
                { title: "同品类排他冲突扫描", note: conflictResult?.has_conflict ? "检出冲突，请核查" : "无重叠冲突", status: conflictResult?.has_conflict ? "w" : "y" },
              ]}
            />
            <StatusSpecCard />
          </div>
        </div>
      </div>
    );
  }

  // ================= 3. 商业机会（原蓝海机会卡） =================
  if (pageKey === "opportunity") {
    const cards = opps?.cards ?? [];
    const credible = cards.filter((c) => c.confidence === "credible").length;
    const accepted = cards.filter((c) => c.status === "accepted").length;
    const topCard = cards[0];
    const donutOpt: EChartsCoreOption = {
      tooltip: { trigger: "item" },
      legend: { bottom: 0 },
      series: [
        {
          type: "pie",
          radius: ["50%", "74%"],
          data: [
            { name: "高可信双源机会", value: credible, itemStyle: { color: "#1B4D8F" } },
            { name: "已立项转题", value: accepted, itemStyle: { color: "#0B7A57" } },
            { name: "待验证假设", value: Math.max(0, cards.length - credible), itemStyle: { color: "#9FBFEF" } },
          ],
        },
      ],
    };

    return (
      <div>
        <div className="page-head">
          <div>
            <div className="eyebrow">Opportunity · 02 发现</div>
            <h1>商业机会（蓝海机会卡）</h1>
            <p className="lede">对应底座蓝海情报研判引擎：结合双类独立证据与企业能力匹配度排序，高潜机会可一键转入问题库。</p>
          </div>
          <div className="actions">
            <button type="button" className="geo-btn" onClick={() => onNavigate("questions")}>
              查看问题库
            </button>
            <button type="button" className="geo-btn primary" onClick={() => onOpenAdmin("blue_ocean")}>
              前往后台生成机会卡
            </button>
          </div>
        </div>

        <div className="sec-title"><span className="n">01</span>核心指标</div>
        <div className="kpi-row">
          <KpiCard label="蓝海机会卡" value={String(cards.length)} unit="张" tagText="双源研判" tagTone="brand" deltaText="问题 → 意图 → 商业场景" metaText="得分仅用于排序，不代表收益承诺" />
          <KpiCard label="高可信机会" value={String(credible)} unit="张" tagText="Credible" tagTone="ok" deltaText="具备 ≥2 类独立证据佐证" metaText="优先切入出稿" />
          <KpiCard label="已采纳立项" value={String(accepted)} unit="张" tagText="已转问题" tagTone="ok" deltaText="回写至 GEO 问题库" metaText="点击进入问题库查看" onClick={() => onNavigate("questions")} />
          <KpiCard label="已核验事实卡" value={String(opps?.verified_fact_count ?? 0)} unit="张" tagText="能力底座" tagTone="neutral" deltaText="用于计算企业能力匹配度" metaText="点击进入内容生产查看" onClick={() => onNavigate("content")} />
        </div>

        <div className="sec-title sec-gap"><span className="n">02</span>机会分布、清单与 6 维评分</div>
        <div className="dash">
          <div className="col-stack">
            <section className="geo-card">
              <div className="card-head"><div><h2>机会优先级分布</h2><p className="sub">按双源可信度与立项状态分档</p></div></div>
              {cards.length > 0 ? (
                <EChartBox option={donutOpt} height={240} />
              ) : (
                <EmptyChartHint
                  title="暂无蓝海机会卡"
                  desc="在管理员后台拉取信号并执行蓝海机会研判后，此处自动生成机会分布与评分。"
                  adminTab="blue_ocean"
                  actionLabel="前往后台研判机会"
                  onOpenAdmin={onOpenAdmin}
                />
              )}
            </section>

            <section className="geo-card">
              <div className="card-head"><div><h2>蓝海机会清单</h2><p className="sub">点击右侧内链可直接跳转到问题库查看关联考核题</p></div></div>
              <table className="geo-tbl" style={{ marginTop: 0 }}>
                <thead><tr><th>机会标题</th><th>综合分</th><th>可信度</th><th>关联题</th><th>操作</th></tr></thead>
                <tbody>
                  {cards.slice(0, 8).map((c) => (
                    <tr key={c.id}>
                      <td><strong>{c.title}</strong></td>
                      <td>{c.total_score.toFixed(1)}</td>
                      <td><span className={`geo-tag ${c.confidence === "credible" ? "ok" : "warn"}`}>{c.confidence === "credible" ? "高可信" : "待验证"}</span></td>
                      <td>{c.linked_question_count} 题</td>
                      <td><button type="button" className="geo-link" onClick={() => onNavigate("questions")}>看问题</button></td>
                    </tr>
                  ))}
                  {cards.length === 0 && <tr><td colSpan={5} style={{ color: "var(--t3)" }}>暂无机会卡记录。</td></tr>}
                </tbody>
              </table>
            </section>
          </div>

          <div className="col-stack">
            <HBarCard
              title="6 维机会评分剖析"
              sub={topCard ? `代表机会：${topCard.title}` : "生成机会卡后展示最高分机会的 6 维拆解"}
              rows={
                topCard
                  ? [
                      { label: "需求热度", pct: topCard.scores_json.demand, valueText: String(topCard.scores_json.demand), color: "#1B4D8F" },
                      { label: "趋势加速", pct: topCard.scores_json.growth, valueText: String(topCard.scores_json.growth), color: "#1B4D8F" },
                      { label: "低竞争优势", pct: topCard.scores_json.low_comp, valueText: String(topCard.scores_json.low_comp), color: "#5B8DEF" },
                      { label: "可见度缺口", pct: topCard.scores_json.v_gap, valueText: String(topCard.scores_json.v_gap), color: "#5B8DEF" },
                      { label: "企业匹配度", pct: topCard.scores_json.match, valueText: String(topCard.scores_json.match), color: "#0B7A57" },
                    ]
                  : [{ label: "暂无评分", pct: 0, valueText: "—", color: "#C9DCF6" }]
              }
              foot="权重来自系统配置文件，可按行业校准。"
            />
            <StatusSpecCard />
          </div>
        </div>
      </div>
    );
  }

  // ================= 4. 关键词库（新增板块） =================
  if (pageKey === "keywords") {
    const productWords = currentPack?.seed_keywords.products ?? [];
    const processWords = currentPack?.seed_keywords.processes ?? [];
    const appWords = currentPack?.seed_keywords.applications ?? [];
    const paramWords = (currentPack?.units.key_parameters ?? []).map((p) => p.name);
    const topicWords = Array.from(
      new Set((topics?.topics ?? []).flatMap((t) => t.keywords ?? []))
    );

    const allKeywords: Array<{ word: string; category: string; source: string; matchedQuestions: number }> = [
      ...productWords.map((w) => ({
        word: w,
        category: "核心产品词",
        source: `行业词典 (${currentPack?.name ?? "默认"})`,
        matchedQuestions: questions.filter((q) => q.text.includes(w)).length,
      })),
      ...appWords.map((w) => ({
        word: w,
        category: "应用场景词",
        source: `行业词典 (${currentPack?.name ?? "默认"})`,
        matchedQuestions: questions.filter((q) => q.text.includes(w)).length,
      })),
      ...processWords.map((w) => ({
        word: w,
        category: "工艺流程词",
        source: `行业词典 (${currentPack?.name ?? "默认"})`,
        matchedQuestions: questions.filter((q) => q.text.includes(w)).length,
      })),
      ...topicWords.map((w) => ({
        word: w,
        category: "蓝海高频词",
        source: "动态主题聚类",
        matchedQuestions: questions.filter((q) => q.text.includes(w)).length,
      })),
    ];

    const mappedCount = allKeywords.filter((k) => k.matchedQuestions > 0).length;
    const kwBarOpt: EChartsCoreOption = {
      tooltip: { trigger: "axis" },
      grid: { top: 20, left: 42, right: 20, bottom: 32 },
      xAxis: { type: "category", data: ["核心产品词", "应用场景词", "工艺流程词", "物理参数词", "蓝海高频词"] },
      yAxis: { type: "value" },
      series: [
        {
          type: "bar",
          data: [productWords.length, appWords.length, processWords.length, paramWords.length, topicWords.length],
          itemStyle: { color: "#1B4D8F", borderRadius: [6, 6, 0, 0] },
        },
      ],
    };

    return (
      <div>
        <div className="page-head">
          <div>
            <div className="eyebrow">Keywords · 02 发现</div>
            <h1>关键词库</h1>
            <p className="lede">自动汇总行业词典包种子词、蓝海主题高频词与问题库覆盖情况，指导五维问题裂变与内容布局。</p>
          </div>
          <div className="actions">
            <button type="button" className="geo-btn" onClick={() => onNavigate("questions")}>
              前往问题库
            </button>
            <button type="button" className="geo-btn primary" onClick={() => onOpenAdmin("questions")}>
              前往后台裂变新题
            </button>
          </div>
        </div>

        <div className="sec-title"><span className="n">01</span>核心指标</div>
        <div className="kpi-row">
          <KpiCard label="关键词总数" value={String(allKeywords.length)} unit="个" tagText="自动汇总" tagTone="brand" deltaText="行业词典 + 蓝海聚类" metaText="零冗余表，实时同步配置" />
          <KpiCard label="已映射问题词" value={String(mappedCount)} unit="个" tagText="已覆盖" tagTone="ok" deltaText={`覆盖率 ${allKeywords.length ? ((mappedCount / allKeywords.length) * 100).toFixed(0) : 0}%`} metaText="点击进入问题库查看对应题" onClick={() => onNavigate("questions")} />
          <KpiCard label="蓝海高潜词" value={String(topicWords.length)} unit="个" tagText="主题提取" tagTone="warn" deltaText="来自近 8 周加速主题" metaText="点击进入行业研究查看来源" onClick={() => onNavigate("industry")} />
          <KpiCard label="核验物理参数词" value={String(paramWords.length)} unit="项" tagText="精准锚点" tagTone="neutral" deltaText="如目数/微米/酸溶铁等" metaText="用于防 AI 参数幻觉校验" onClick={() => onNavigate("diagnosis")} />
        </div>

        <div className="sec-title sec-gap"><span className="n">02</span>词类分布与关键词明细</div>
        <div className="dash">
          <div className="col-stack">
            <section className="geo-card">
              <div className="card-head"><div><h2>五类关键词数量分布</h2><p className="sub">按行业词典包与蓝海主题实时统计</p></div></div>
              <EChartBox option={kwBarOpt} height={250} />
            </section>

            <section className="geo-card">
              <div className="card-head"><div><h2>关键词明细表</h2><p className="sub">展示前 20 个重点词及其在问题库中的命中题数</p></div></div>
              <table className="geo-tbl" style={{ marginTop: 0 }}>
                <thead><tr><th>关键词</th><th>分类</th><th>来源</th><th>关联问题数</th><th>操作</th></tr></thead>
                <tbody>
                  {allKeywords.slice(0, 20).map((k, idx) => (
                    <tr key={`${k.word}-${idx}`}>
                      <td><strong>{k.word}</strong></td>
                      <td><span className="geo-tag brand">{k.category}</span></td>
                      <td>{k.source}</td>
                      <td>{k.matchedQuestions} 题</td>
                      <td><button type="button" className="geo-link" onClick={() => onNavigate("questions")}>看问题</button></td>
                    </tr>
                  ))}
                  {allKeywords.length === 0 && <tr><td colSpan={5} style={{ color: "var(--t3)" }}>暂无关键词数据。</td></tr>}
                </tbody>
              </table>
            </section>
          </div>

          <div className="col-stack">
            <HBarCard
              title="行业词典包结构"
              sub={currentPack ? `${currentPack.name} v${currentPack.version}` : "默认行业包"}
              rows={[
                { label: "核心产品词", pct: Math.min(100, productWords.length * 8), valueText: `${productWords.length} 个`, color: "#1B4D8F" },
                { label: "应用场景词", pct: Math.min(100, appWords.length * 8), valueText: `${appWords.length} 个`, color: "#5B8DEF" },
                { label: "工艺流程词", pct: Math.min(100, processWords.length * 10), valueText: `${processWords.length} 个`, color: "#9FBFEF" },
                { label: "物理参数词", pct: Math.min(100, paramWords.length * 12), valueText: `${paramWords.length} 项`, color: "#0B7A57" },
              ]}
              foot="核心算法 100% 跨行业通用，词典以可插拔行业包形式加载。"
            />
            <StatusSpecCard />
          </div>
        </div>
      </div>
    );
  }

  // ================= 5. 问题库管理 =================
  if (pageKey === "questions") {
    const frozenSets = questionSets.filter((s) => s.is_frozen);
    const blueCount = questions.filter((q) => q.quadrant === "blue_ocean").length;
    const stealCount = questions.filter((q) => q.quadrant === "competitor_steal").length;
    const intentCounts = ["selection", "comparison", "troubleshooting", "supplier", "pricing", "compliance"].map(
      (k) => questions.filter((q) => q.intent === k).length
    );
    const barOpt: EChartsCoreOption = {
      tooltip: { trigger: "axis" },
      grid: { top: 20, left: 40, right: 20, bottom: 32 },
      xAxis: { type: "category", data: ["品类选购", "品牌比较", "技术排障", "找厂家", "价格咨询", "资质合规"] },
      yAxis: { type: "value" },
      series: [{ name: "当前题库", type: "bar", data: intentCounts, itemStyle: { color: "#1B4D8F", borderRadius: [6, 6, 0, 0] } }],
    };

    return (
      <div>
        <div className="page-head">
          <div>
            <div className="eyebrow">Research · 02 发现</div>
            <h1>问题库管理</h1>
            <p className="lede">六类采购意图分组、商机四象限分流与不可变版本冻结；同口径复测必须引用同一冻结版本。</p>
          </div>
          <div className="actions">
            <button type="button" className="geo-btn" onClick={() => onNavigate("keywords")}>
              查看关键词库
            </button>
            <button type="button" className="geo-btn primary" onClick={() => onOpenAdmin("questions")}>
              前往后台导入与冻结
            </button>
          </div>
        </div>

        <div className="sec-title"><span className="n">01</span>核心指标</div>
        <div className="kpi-row">
          <KpiCard label="已冻结版本" value={frozenSets[0]?.version_tag ?? "未冻结"} tagText={`共 ${frozenSets.length} 套`} tagTone={frozenSets.length > 0 ? "ok" : "warn"} deltaText="冻结后严禁修改或删除" metaText="保证同口径复测基准" />
          <KpiCard label="题库总题数" value={String(questions.length)} unit="题" tagText="脱敏入库" tagTone="brand" deltaText="自动屏蔽手机号/人名/公司" metaText="含询盘抽取与五维裂变" />
          <KpiCard label="蓝海区问题" value={String(blueCount)} unit="题" tagText="优先出稿" tagTone="ok" deltaText="高需求低垄断蓝海词" metaText="点击进入内容策略" onClick={() => onNavigate("strategy")} />
          <KpiCard label="同行偷家区" value={String(stealCount)} unit="题" tagText="立即反攻" tagTone="warn" deltaText="竞品占优但可抢占" metaText="点击查看竞品对比" onClick={() => onNavigate("competitors")} />
        </div>

        <div className="sec-title sec-gap"><span className="n">02</span>意图分布、冻结版本与检查表</div>
        <div className="dash">
          <div className="col-stack">
            <section className="geo-card">
              <div className="card-head"><div><h2>六类采购意图分布</h2><p className="sub">按买家提问意图分组统计</p></div></div>
              {questions.length > 0 ? (
                <EChartBox option={barOpt} height={255} />
              ) : (
                <EmptyChartHint title="题库暂无问题" desc="前往管理员后台导入脱敏询盘或一键裂变问题后自动绘制。" adminTab="questions" onOpenAdmin={onOpenAdmin} />
              )}
            </section>

            <section className="geo-card">
              <div className="card-head"><div><h2>考核题库版本清单</h2><p className="sub">冻结题库用于基线摸底与复测对比</p></div></div>
              <table className="geo-tbl" style={{ marginTop: 0 }}>
                <thead><tr><th>版本标签</th><th>题目数</th><th>冻结状态</th><th>操作</th></tr></thead>
                <tbody>
                  {questionSets.map((qs) => (
                    <tr key={qs.id}>
                      <td><strong>{qs.version_tag}</strong></td>
                      <td>{qs.items_snapshot.length} 题</td>
                      <td><span className={`geo-tag ${qs.is_frozen ? "ok" : "warn"}`}>{qs.is_frozen ? "✓ 已冻结" : "草稿"}</span></td>
                      <td><button type="button" className="geo-link" onClick={onOpenCostConfirm}>发起采样</button></td>
                    </tr>
                  ))}
                  {questionSets.length === 0 && <tr><td colSpan={4} style={{ color: "var(--t3)" }}>暂无考核题库版本。</td></tr>}
                </tbody>
              </table>
            </section>
          </div>

          <div className="col-stack">
            <CheckListCard
              title="冻结前检查表"
              sub="T1.1 问题集科学性规范"
              items={[
                { title: "询盘隐私自动脱敏", note: "入库前已屏蔽手机号、邮箱、人名与公司名", status: "y" },
                { title: "多意图覆盖完整", note: `当前覆盖 ${intentCounts.filter((c) => c > 0).length} / 6 类采购意图`, status: intentCounts.filter((c) => c > 0).length >= 3 ? "y" : "w" },
                { title: "商机四象限分流完成", note: `蓝海 ${blueCount} 题 · 偷家 ${stealCount} 题`, status: blueCount + stealCount > 0 ? "y" : "w" },
                { title: "对照组比例 ≥ 30% 硬校验", note: "满足 DiD 双重差分归因要求", status: frozenSets.length > 0 ? "y" : "n" },
              ]}
            />
            <StatusSpecCard />
          </div>
        </div>
      </div>
    );
  }

  // ================= 6. 竞品对比 =================
  if (pageKey === "competitors") {
    const comps = overview?.entity_comparison ?? [];
    const selfEnt = comps.find((c) => c.role === "self");
    const rivals = comps.filter((c) => c.role === "competitor");
    const avgRivalMention =
      rivals.length > 0 ? rivals.reduce((a, b) => a + b.mention_rate, 0) / rivals.length : null;
    const gapPp =
      selfEnt && avgRivalMention !== null ? ((selfEnt.mention_rate - avgRivalMention) * 100).toFixed(1) : null;

    const compOpt: EChartsCoreOption = {
      tooltip: { trigger: "axis", valueFormatter: (v: unknown) => `${v}%` },
      legend: { bottom: 0 },
      grid: { top: 20, left: 48, right: 20, bottom: 40 },
      xAxis: { type: "category", data: comps.map((c) => c.entity_name) },
      yAxis: { type: "value", min: 0, max: 100, axisLabel: { formatter: "{value}%" } },
      series: [
        { name: "曝光率 E", type: "bar", data: comps.map((c) => Number((c.exposure_rate * 100).toFixed(1))), itemStyle: { color: "#C9DCF6" } },
        { name: "提及率 M", type: "bar", data: comps.map((c) => Number((c.mention_rate * 100).toFixed(1))), itemStyle: { color: "#1B4D8F" } },
        { name: "推荐率 R", type: "bar", data: comps.map((c) => Number((c.recommendation_rate * 100).toFixed(1))), itemStyle: { color: "#5B8DEF" } },
      ],
    };

    return (
      <div>
        <div className="page-head">
          <div>
            <div className="eyebrow">Monitor · 03 诊断</div>
            <h1>竞品对比</h1>
            <p className="lede">同冻结问题、同平台、同周期的多品牌三率与声量份额对比；差距用百分点表述，不写确定性排名。</p>
          </div>
          <div className="actions">
            <button type="button" className="geo-btn" onClick={() => onNavigate("projects")}>
              查看实体登记
            </button>
            <button type="button" className="geo-btn primary" onClick={() => onOpenAdmin("workspaces")}>
              去后台增补竞品
            </button>
          </div>
        </div>

        <div className="sec-title"><span className="n">01</span>核心指标</div>
        <div className="kpi-row">
          <KpiCard label="对比品牌数" value={String(comps.length)} unit="个" tagText={`含 ${rivals.length} 家竞品`} tagTone="brand" deltaText="同批次公平对比" metaText="点击进入企业与项目管理" onClick={() => onNavigate("projects")} />
          <KpiCard label="同问题集" value={String(overview?.self_metrics.question_count ?? 0)} unit="题" tagText={overview?.run?.question_set_version ?? "未测"} tagTone="neutral" deltaText={`有效样本 n=${overview?.self_metrics.sample_count ?? 0}`} metaText="点击下钻原始回答" onClick={() => onDrill("BRAND_MENTION_RATE")} />
          <KpiCard label="我方声量份额 SoV" value={overview?.self_metrics.sample_count ? (overview.self_metrics.share_of_voice * 100).toFixed(1) : "N/A"} unit={overview?.self_metrics.sample_count ? "%" : undefined} tagText="三类份额" tagTone="ok" deltaText={`引用份额 ${pct(overview?.self_metrics.citation_share)}`} metaText="引用 / 推荐 / 首选分列" onClick={() => onDrill("BRAND_RECOMMEND_RATE")} />
          <KpiCard label="较竞品均值差" value={gapPp ? `${Number(gapPp) >= 0 ? "+" : ""}${gapPp}` : "N/A"} unit={gapPp ? "pp" : undefined} tagText="本周期观察" tagTone={gapPp && Number(gapPp) >= 0 ? "ok" : "warn"} deltaText="推荐差距用百分点不用倍数" metaText="不写「行业排名第 X」" />
        </div>

        <div className="sec-title sec-gap"><span className="n">02</span>三率对比图表与 SoV 明细</div>
        <div className="dash">
          <div className="col-stack">
            <section className="geo-card">
              <div className="card-head"><div><h2>多品牌曝光 / 提及 / 推荐率对比</h2><p className="sub">同冻结问题集 · 单位 %</p></div></div>
              {comps.length > 0 ? (
                <EChartBox option={compOpt} height={275} />
              ) : (
                <EmptyChartHint title="暂无竞品对比数据" desc="完成一次包含竞品实体的评估批次后，此处自动绘制多品牌分组柱状图。" adminTab="audit_run" onOpenAdmin={onOpenAdmin} />
              )}
            </section>
          </div>

          <div className="col-stack">
            <section className="geo-card">
              <div className="card-head"><div><h2>SoV 与三率明细表</h2><p className="sub">曝光 / 提及 / 推荐 / 首选分列</p></div></div>
              <table className="geo-tbl" style={{ marginTop: 0 }}>
                <thead><tr><th>品牌</th><th>曝光 E</th><th>提及 M</th><th>推荐 R</th><th>首选</th></tr></thead>
                <tbody>
                  {comps.map((c) => (
                    <tr key={c.entity_id}>
                      <td><strong>{c.entity_name}</strong>{c.role === "self" ? "（我方）" : ""}</td>
                      <td>{pct(c.exposure_rate)}</td>
                      <td>{pct(c.mention_rate)}</td>
                      <td>{pct(c.recommendation_rate)}</td>
                      <td>{pct(c.top1_rate)}</td>
                    </tr>
                  ))}
                  {comps.length === 0 && <tr><td colSpan={5} style={{ color: "var(--t3)" }}>暂无实体对比明细。</td></tr>}
                </tbody>
              </table>
              <div className="card-foot"><span>N/A 不等于 0%，限流平台不计入分母。</span></div>
            </section>
            <StatusSpecCard />
          </div>
        </div>
      </div>
    );
  }

  // ================= 7. 人工复核与 C 端校准 =================
  if (pageKey === "review") {
    const totalCaptured = calRuns.reduce((a, r) => a + r.captured_count, 0);
    const totalTarget = calRuns.reduce((a, r) => a + r.target_count, 0);
    const totalFollowups = calRuns.reduce((a, r) => a + r.followup_added_total, 0);
    const calLineOpt: EChartsCoreOption = {
      tooltip: { trigger: "axis" },
      grid: { top: 20, left: 42, right: 20, bottom: 32 },
      xAxis: { type: "category", data: calRuns.map((r, i) => `${r.platform}#${i + 1}`) },
      yAxis: { type: "value" },
      series: [{ name: "已录入校准题", type: "line", smooth: true, data: calRuns.map((r) => r.captured_count), itemStyle: { color: "#1B4D8F" }, areaStyle: { color: "rgba(27,77,143,0.12)" } }],
    };

    return (
      <div>
        <div className="page-head">
          <div>
            <div className="eyebrow">Diagnosis · 04 诊断</div>
            <h1>人工复核队列</h1>
            <p className="lede">AI 不自行拍板：置信度不足的实体/幻觉判定与 C 端 10 题真实界面校准，必须由人工确认并留痕。</p>
          </div>
          <div className="actions">
            <button type="button" className="geo-btn primary" onClick={() => onOpenAdmin("calibration")}>
              前往后台录入 C 端校准
            </button>
          </div>
        </div>

        <div className="sec-title"><span className="n">01</span>核心指标</div>
        <div className="kpi-row">
          <KpiCard label="待复核风险项" value={String(hallucinations.length)} unit="项" tagText="AI 不拍板" tagTone={hallucinations.length > 0 ? "warn" : "ok"} deltaText="点击查看幻觉冲突明细" metaText="结论可回写新指标快照" onClick={() => onDrill("HALLUCINATION")} />
          <KpiCard label="校准批次" value={String(calRuns.length)} unit="次" tagText="C 端留痕" tagTone="brand" deltaText="核验 API 与真实 App 一致性" metaText="豆包/DeepSeek/元宝/千问" />
          <KpiCard label="已校准题目" value={String(totalCaptured)} unit={`/ ${totalTarget || 10}`} tagText="留痕截图" tagTone="ok" deltaText="原始回答永不覆盖" metaText="每步留操作人与时间" />
          <KpiCard label="追问回流题库" value={String(totalFollowups)} unit="题" tagText="自动反哺" tagTone="neutral" deltaText="C 端真实追问自动入库" metaText="点击查看问题库" onClick={() => onNavigate("questions")} />
        </div>

        <div className="sec-title sec-gap"><span className="n">02</span>复核校准清单与状态分布</div>
        <div className="dash">
          <div className="col-stack">
            <section className="geo-card">
              <div className="card-head"><div><h2>复核与校准清单</h2><p className="sub">结论留操作人与时间，原始回答不可覆盖</p></div></div>
              <table className="geo-tbl" style={{ marginTop: 0 }}>
                <thead><tr><th>类型 / 平台</th><th>题库版本</th><th>进度 / 冲突</th><th>状态</th><th>操作</th></tr></thead>
                <tbody>
                  {hallucinations.slice(0, 4).map((h) => (
                    <tr key={h.mention_id}>
                      <td><strong>AI 幻觉复核</strong> · {h.entity_name}</td>
                      <td>{h.judge_version}</td>
                      <td>{h.conflicts.length} 处冲突</td>
                      <td><span className="geo-tag warn">⚠ 待判定</span></td>
                      <td><button type="button" className="geo-link" onClick={() => onDrill("HALLUCINATION")}>查看证据</button></td>
                    </tr>
                  ))}
                  {calRuns.map((r) => (
                    <tr key={r.id}>
                      <td><strong>C 端校准</strong> · {r.platform}</td>
                      <td>{r.question_set_version ?? "—"}</td>
                      <td>{r.captured_count} / {r.target_count} 题</td>
                      <td><span className={`geo-tag ${r.captured_count >= r.target_count ? "ok" : "brand"}`}>{r.status}</span></td>
                      <td><button type="button" className="geo-link" onClick={() => onOpenAdmin("calibration")}>去录入</button></td>
                    </tr>
                  ))}
                  {hallucinations.length === 0 && calRuns.length === 0 && (
                    <tr><td colSpan={5} style={{ color: "var(--t3)" }}>暂无待复核或校准记录，前往管理员后台可发起 C 端 10 题校准。</td></tr>
                  )}
                </tbody>
              </table>
            </section>

            <section className="geo-card">
              <div className="card-head"><div><h2>校准录入批次趋势</h2><p className="sub">按历次校准批次统计已录入题数</p></div></div>
              {calRuns.length > 0 ? (
                <EChartBox option={calLineOpt} height={230} />
              ) : (
                <EmptyChartHint title="暂无校准趋势数据" desc="前往管理员后台发起 C 端 10 题校准并录入后自动呈现。" adminTab="calibration" onOpenAdmin={onOpenAdmin} />
              )}
            </section>
          </div>

          <div className="col-stack">
            <HBarCard
              title="复核与校准状态分布"
              sub="实时汇总当前工作区进度"
              rows={[
                { label: "已录入校准", pct: totalTarget ? (totalCaptured / totalTarget) * 100 : 0, valueText: `${totalCaptured} 题`, color: "#0B7A57" },
                { label: "待判定幻觉", pct: Math.min(100, hallucinations.length * 15), valueText: `${hallucinations.length} 项`, color: "#9A6316" },
                { label: "追问反哺题", pct: Math.min(100, totalFollowups * 10), valueText: `${totalFollowups} 题`, color: "#1B4D8F" },
              ]}
            />
            <StatusSpecCard />
          </div>
        </div>
      </div>
    );
  }

  // ================= 8. 内容策略 =================
  if (pageKey === "strategy") {
    const auditIssues = (audits?.audits ?? []).flatMap((a) => a.issues_json ?? []);
    const verifiedFacts = facts.filter((f) => f.status === "verified" || f.status === "client_signed").length;
    const t12Opt: EChartsCoreOption = {
      tooltip: { trigger: "axis", valueFormatter: (v: unknown) => `${v}%` },
      grid: { top: 20, left: 44, right: 20, bottom: 32 },
      xAxis: { type: "category", data: ["事实核验", "合规通过", "官网体检", "问答覆盖"] },
      yAxis: { type: "value", min: 0, max: 100, axisLabel: { formatter: "{value}%" } },
      series: [
        {
          type: "bar",
          data: [
            facts.length ? Math.round((verifiedFacts / facts.length) * 100) : 0,
            assets?.total_count ? Math.round(((assets.ready_count + assets.published_count) / assets.total_count) * 100) : 0,
            audits?.overall_score ?? 0,
            questions.length ? Math.min(100, questions.length * 5) : 0,
          ],
          itemStyle: { color: "#1B4D8F", borderRadius: [6, 6, 0, 0] },
        },
      ],
    };

    return (
      <div>
        <div className="page-head">
          <div>
            <div className="eyebrow">Content · 05 执行</div>
            <h1>内容策略</h1>
            <p className="lede">从低效问题与 6 维体检反查内容缺口；80% 行业通用工程干货完全放开，守住 20% 涉法合规硬红线。</p>
          </div>
          <div className="actions">
            <button type="button" className="geo-btn" onClick={() => onNavigate("content")}>前往内容生产</button>
            <button type="button" className="geo-btn primary" onClick={() => onOpenAdmin("facts_assets")}>前往后台生成内容</button>
          </div>
        </div>

        <div className="sec-title"><span className="n">01</span>核心指标</div>
        <div className="kpi-row">
          <KpiCard label="体检内容缺口" value={String(auditIssues.length)} unit="处" tagText="6 维体检" tagTone="brand" deltaText="关联问题 ID 与建议" metaText="点击进入 GEO 诊断" onClick={() => onNavigate("diagnosis")} />
          <KpiCard label="已核验事实卡" value={String(verifiedFacts)} unit="张" tagText={`共 ${facts.length} 张`} tagTone="ok" deltaText="支持无手册 3 分钟建档" metaText="点击进入内容生产" onClick={() => onNavigate("content")} />
          <KpiCard label="合规就绪稿件" value={String(assets?.ready_count ?? 0)} unit="篇" tagText="闸门通过" tagTone="ok" deltaText={`已发布 ${assets?.published_count ?? 0} 篇`} metaText="点击查看执行台账" onClick={() => onNavigate("execute")} />
          <KpiCard label="工程干货占比" value="80" unit="%" tagText="弹性机制" tagTone="neutral" deltaText="工艺/选型/排障放开写" metaText="精准守住 20% 涉法底线" />
        </div>

        <div className="sec-title sec-gap"><span className="n">02</span>缺口分布与 T1.2 格式检查</div>
        <div className="dash">
          <div className="col-stack">
            <HBarCard
              title="待补内容缺口分布"
              sub="按 6 维体检维度与内容类型实时统计"
              rows={
                (audits?.dimension_summary ?? []).length > 0
                  ? (audits?.dimension_summary ?? []).map((d, i) => ({
                      label: d.dimension_label,
                      pct: Math.min(100, d.issue_count * 25),
                      valueText: `${d.issue_count} 处`,
                      color: i < 2 ? "#1B4D8F" : "#5B8DEF",
                    }))
                  : [{ label: "暂无体检缺口", pct: 0, valueText: "0 处", color: "#C9DCF6" }]
              }
              actionLabel="去诊断页"
              onAction={() => onNavigate("diagnosis")}
            />
            <section className="geo-card">
              <div className="card-head"><div><h2>内容准备度与通过率</h2><p className="sub">基于当前工作区真实事实卡、合规稿件与体检得分计算</p></div></div>
              <EChartBox option={t12Opt} height={240} />
            </section>
          </div>

          <div className="col-stack">
            <CheckListCard
              title="T1.2 AI 可读格式检查表"
              sub="工业 B2B 高引用率内容结构规范"
              items={[
                { title: "答案前置 40–60 词核心结论", note: "方便大模型首段直接摘录", status: "y" },
                { title: "自包含工程选型参数表", note: "关键参数（如目数↔微米/耐温）成表呈现", status: verifiedFacts > 0 ? "y" : "w" },
                { title: "高频工况 FAQ 问答对", note: "覆盖问题库蓝海区与偷家区真实问法", status: questions.length > 0 ? "y" : "w" },
                { title: "Schema.org JSON-LD 结构化", note: "随 L1 企业档案库自动静态编译", status: (assets?.total_count ?? 0) > 0 ? "y" : "n" },
                { title: "未测新工况安全兜底话术", note: "统一覆盖「支持按具体工况提供实验室小试与定向寄样验证」", status: "y" },
              ]}
            />
            <StatusSpecCard />
          </div>
        </div>
      </div>
    );
  }

  // ================= 9. 内容生产 =================
  if (pageKey === "content") {
    const verifiedFacts = facts.filter((f) => f.status === "verified" || f.status === "client_signed").length;
    const readyCount = assets?.ready_count ?? 0;
    const failedCount = assets?.failed_count ?? 0;
    const pubCount = assets?.published_count ?? 0;
    const pipeOpt: EChartsCoreOption = {
      tooltip: { trigger: "axis" },
      grid: { top: 20, left: 42, right: 20, bottom: 32 },
      xAxis: { type: "category", data: ["企业文档", "已核验事实卡", "合规就绪稿", "已发布上线"] },
      yAxis: { type: "value" },
      series: [{ name: "当前数量", type: "bar", data: [docs.length, verifiedFacts, readyCount, pubCount], itemStyle: { color: "#1B4D8F", borderRadius: [6, 6, 0, 0] } }],
    };

    return (
      <div>
        <div className="page-head">
          <div>
            <div className="eyebrow">Content · 06 执行</div>
            <h1>内容生产</h1>
            <p className="lede">企业事实核验、广告法/AIGC 强制合规闸门与 L1 企业 AI 档案库静态编译。</p>
          </div>
          <div className="actions">
            <button type="button" className="geo-btn" onClick={() => onNavigate("execute")}>前往执行台账</button>
            <button type="button" className="geo-btn primary" onClick={() => onOpenAdmin("facts_assets")}>前往后台核验与生产</button>
          </div>
        </div>

        <div className="sec-title"><span className="n">01</span>核心指标</div>
        <div className="kpi-row">
          <KpiCard label="企业资料文档" value={String(docs.length)} unit="份" tagText="OCR 解析" tagTone="brand" deltaText="支持精确溯源到页码" metaText="亦支持无手册快速建档" />
          <KpiCard label="已核验事实卡" value={String(verifiedFacts)} unit="张" tagText={`共 ${facts.length} 张`} tagTone="ok" deltaText="支持导出《客户事实确认单》" metaText="过期证书自动预警" />
          <KpiCard label="合规就绪资产" value={String(readyCount)} unit="篇" tagText={failedCount > 0 ? `拦截 ${failedCount}` : "闸门全过"} tagTone={failedCount > 0 ? "warn" : "ok"} deltaText="拦截禁用词与 [待确认]" metaText="通过后方可发布" />
          <KpiCard label="已上线资产" value={String(pubCount)} unit="篇" tagText="可溯源" tagTone="neutral" deltaText="点击查看优化执行台账" metaText="上线日期自动叠加趋势图" onClick={() => onNavigate("execute")} />
        </div>

        <div className="sec-title sec-gap"><span className="n">02</span>生产流程转化与发布前门禁</div>
        <div className="dash">
          <div className="col-stack">
            <section className="geo-card">
              <div className="card-head"><div><h2>生产流程转化</h2><p className="sub">各阶段资产篇数 · 只表示流程进度，完成 ≠ 效果提升</p></div></div>
              <EChartBox option={pipeOpt} height={250} />
            </section>

            <section className="geo-card">
              <div className="card-head"><div><h2>内容资产清单</h2><p className="sub">实时同步合规闸门状态</p></div></div>
              <table className="geo-tbl" style={{ marginTop: 0 }}>
                <thead><tr><th>标题</th><th>类型</th><th>格式</th><th>状态</th></tr></thead>
                <tbody>
                  {(assets?.assets ?? []).slice(0, 8).map((a) => (
                    <tr key={a.id}>
                      <td><strong>{a.title}</strong></td>
                      <td>{a.asset_type}</td>
                      <td>{a.content_format}</td>
                      <td>
                        <span className={`geo-tag ${a.status === "published" || a.status === "ready" ? "ok" : a.status === "compliance_failed" ? "danger" : "neutral"}`}>
                          {a.status}
                        </span>
                      </td>
                    </tr>
                  ))}
                  {(assets?.assets?.length ?? 0) === 0 && (
                    <tr><td colSpan={4} style={{ color: "var(--t3)" }}>暂无内容资产，前往管理员后台生成或导入。</td></tr>
                  )}
                </tbody>
              </table>
            </section>
          </div>

          <div className="col-stack">
            <CheckListCard
              title="发布前合规门禁"
              sub="未通过涉法红线不得放行发布"
              items={[
                { title: "企业核心参数事实核验", note: `已签收/核验 ${verifiedFacts} 张事实卡`, status: verifiedFacts > 0 ? "y" : "w" },
                { title: "广告法绝对化禁用词扫描", note: failedCount > 0 ? `当前有 ${failedCount} 篇被拦截待修改` : "无禁用词拦截", status: failedCount > 0 ? "w" : "y" },
                { title: "[待确认] 占位符清零校验", note: "系统强制阻断含未确认占位符的草稿", status: "y" },
                { title: "L1 自有档案库静态编译", note: "含 JSON-LD / catalog.json / 停费一键降级", status: "y" },
              ]}
            />
            <StatusSpecCard />
          </div>
        </div>
      </div>
    );
  }

  // ================= 10. 优化执行台账 =================
  if (pageKey === "execute") {
    const logs = actions?.action_logs ?? [];
    const totalAct = actions?.all_actions_count ?? 0;
    const idxSub = actions?.index_submitted_count ?? 0;
    const hitAct = actions?.hit_summary.hit_actions ?? 0;
    const hitRate = actions?.hit_summary.action_url_hit_rate ?? 0;

    return (
      <div>
        <div className="page-head">
          <div>
            <div className="eyebrow">Execute · 07 执行</div>
            <h1>优化执行台账</h1>
            <p className="lede">回填真实上线 URL 并绑定考核问题，追踪搜索引擎索引提交与 AI 引用命中铁证；完成不等于效果提升。</p>
          </div>
          <div className="actions">
            <button type="button" className="geo-btn" onClick={onOpenCostConfirm}>发起同口径复测</button>
            <button type="button" className="geo-btn primary" onClick={() => onOpenAdmin("action_ledger")}>前往后台登记 URL</button>
          </div>
        </div>

        <div className="sec-title"><span className="n">01</span>核心指标</div>
        <div className="kpi-row">
          <KpiCard label="累计发布动作" value={String(totalAct)} unit="条" tagText="真实 URL" tagTone="brand" deltaText="每条绑定考核问题" metaText="上线日期自动写入趋势标线" />
          <KpiCard label="已提交索引" value={String(idxSub)} unit="条" tagText="搜索引擎" tagTone="ok" deltaText="百度 / 头条 / 搜狗 / 360 / IndexNow" metaText="加速被抓取收录" />
          <KpiCard label="AI 命中动作" value={String(hitAct)} unit="条" tagText="引用铁证" tagTone="ok" deltaText={`发布后命中 ${actions?.hit_summary.total_post_publish_citation_hits ?? 0} 次`} metaText="点击查看效果归因" onClick={() => onNavigate("performance")} />
          <KpiCard label="URL 命中率" value={totalAct > 0 ? `${(hitRate * 100).toFixed(1)}` : "N/A"} unit={totalAct > 0 ? "%" : undefined} tagText="归因追踪" tagTone="neutral" deltaText="完成发布 ≠ 效果提升" metaText="归因须由复测与对照给出" onClick={() => onNavigate("performance")} />
        </div>

        <div className="sec-title sec-gap"><span className="n">02</span>执行台账看板与状态分布</div>
        <div className="dash">
          <div className="col-stack">
            <section className="geo-card">
              <div className="card-head"><div><h2>发布执行台账看板</h2><p className="sub">每条动作可追溯真实上线链接与 AI 引用命中次数</p></div></div>
              <table className="geo-tbl" style={{ marginTop: 0 }}>
                <thead><tr><th>动作类型</th><th>平台</th><th>上线 URL</th><th>索引状态</th><th>AI 命中</th><th>操作</th></tr></thead>
                <tbody>
                  {logs.slice(0, 10).map((l) => (
                    <tr key={l.id}>
                      <td><strong>{l.action_type_label}</strong></td>
                      <td>{l.platform}</td>
                      <td style={{ maxWidth: 240, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{l.published_url}</td>
                      <td><span className={`geo-tag ${l.index_submitted ? "ok" : "warn"}`}>{l.index_submitted ? "✓ 已提交" : "待提交"}</span></td>
                      <td>{l.citation_hit.post_publish_hit_count} 次</td>
                      <td><button type="button" className="geo-link" onClick={onOpenCostConfirm}>去复测</button></td>
                    </tr>
                  ))}
                  {logs.length === 0 && <tr><td colSpan={6} style={{ color: "var(--t3)" }}>暂无发布记录，前往管理员后台回填真实上线 URL。</td></tr>}
                </tbody>
              </table>
            </section>
          </div>

          <div className="col-stack">
            <HBarCard
              title="执行与索引状态分布"
              sub={`共 ${totalAct} 条上线记录`}
              rows={[
                { label: "已提交索引", pct: totalAct ? (idxSub / totalAct) * 100 : 0, valueText: `${idxSub} 条`, color: "#0B7A57" },
                { label: "AI 引用命中", pct: totalAct ? (hitAct / totalAct) * 100 : 0, valueText: `${hitAct} 条`, color: "#1B4D8F" },
                { label: "待提交索引", pct: totalAct ? ((totalAct - idxSub) / totalAct) * 100 : 0, valueText: `${Math.max(0, totalAct - idxSub)} 条`, color: "#9A6316" },
              ]}
              foot="完成状态不触发任何效果结论，需复测验证。"
            />
            <StatusSpecCard />
          </div>
        </div>
      </div>
    );
  }

  // ================= 11. 项目报告（彻底改为原型风格 + 内链 + 直接导出） =================
  if (pageKey === "report") {
    const handleExport = async (kind: "fast" | "deep" | "monthly" | "industry") => {
      if (!workspace && kind !== "industry") {
        message.warning("请先选择一个客户工作区");
        return;
      }
      setExporting(kind);
      try {
        if (kind === "fast" || kind === "deep") {
          const res = await exportVisibilityReport(workspace!.id, { report_tier: kind, export_pdf: true });
          message.success(`报告已生成：${res.filename}（保存于 ${res.output_path}）`);
        } else if (kind === "monthly") {
          const res = await exportMonthlyAssessmentReport(workspace!.id, { export_pdf: true });
          message.success(`月度考核报告已生成：${res.filename}`);
        } else {
          const res = await exportIndustryOpportunityReport({
            industry_pack: workspace?.industry_pack,
            export_pdf: true,
          });
          message.success(`行业机会月报已生成：${res.filename}`);
        }
      } catch (err) {
        message.error(err instanceof Error ? err.message : "导出失败，请先确保后台已有对应评估批次数据");
      } finally {
        setExporting(null);
      }
    };

    const sm = overview?.self_metrics;
    const hasSamples = Boolean(sm && sm.sample_count > 0);

    return (
      <div>
        <div className="page-head">
          <div>
            <div className="eyebrow">Performance · 08 验证</div>
            <h1>项目报告</h1>
            <p className="lede">多类交付报告一键导出，结论 + 证据 + 口径 + 归因等级四件套；导出时自动锁定数据与口径版本。</p>
          </div>
          <div className="actions">
            <button
              type="button"
              className="geo-btn"
              disabled={exporting !== null}
              onClick={() => void handleExport("fast")}
            >
              {exporting === "fast" ? "导出中..." : "导出快速体检报告"}
            </button>
            <button
              type="button"
              className="geo-btn primary"
              disabled={exporting !== null}
              onClick={() => void handleExport("monthly")}
            >
              {exporting === "monthly" ? "导出中..." : "一键导出月度考核报告"}
            </button>
          </div>
        </div>

        <div className="sec-title"><span className="n">01</span>当前报告核心口径指标 · 点击任一卡片直达口径与证据四视图</div>
        <div className="kpi-row">
          <KpiCard label="曝光率 E（提及或引用）" value={hasSamples ? (sm!.exposure_rate * 100).toFixed(1) : "N/A"} unit={hasSamples ? "%" : undefined} tagText="宽口径" tagTone="brand" deltaText={hasSamples ? `有效样本 n=${sm!.sample_count}` : "暂无样本"} metaText="点击下钻查看口径与原文" onClick={() => onDrill("EXPOSURE_RATE")} />
          <KpiCard label="提及率 M" value={hasSamples ? (sm!.mention_rate * 100).toFixed(1) : "N/A"} unit={hasSamples ? "%" : undefined} tagText="核心" tagTone="ok" deltaText={hasSamples ? `覆盖 ${sm!.question_count} 题` : "等待评估"} metaText="点击下钻查看口径与原文" onClick={() => onDrill("BRAND_MENTION_RATE")} />
          <KpiCard label="推荐率 R" value={hasSamples ? (sm!.recommendation_rate * 100).toFixed(1) : "N/A"} unit={hasSamples ? "%" : undefined} tagText="防倒挂" tagTone="ok" deltaText="强制满足 E ≥ M ≥ R" metaText="点击下钻查看口径与原文" onClick={() => onDrill("BRAND_RECOMMEND_RATE")} />
          <KpiCard label="可导出报告类型" value="4" unit="类" tagText="锁定版本" tagTone="neutral" deltaText={`口径 ${overview?.judge_version ?? "v1"}`} metaText="支持 PDF / HTML 归档" />
        </div>

        <div className="sec-title sec-gap"><span className="n">02</span>报告导出清单与内链预览</div>
        <div className="dash">
          <div className="col-stack">
            <section className="geo-card">
              <div className="card-head"><div><h2>标准交付报告清单</h2><p className="sub">导出时自动锁定批次号与口径版本，支持先内链核对数据再一键导出</p></div></div>
              <table className="geo-tbl" style={{ marginTop: 0 }}>
                <thead><tr><th>报告名称</th><th>受众</th><th>数据核对内链</th><th>操作</th></tr></thead>
                <tbody>
                  <tr>
                    <td><strong>《AI 可见度体检报告》（快速版）</strong></td>
                    <td>业务老板 / 初次摸底</td>
                    <td><button type="button" className="geo-link" onClick={() => onNavigate("workspace")}>核对总览数据</button></td>
                    <td><button type="button" className="geo-btn sm" disabled={exporting !== null} onClick={() => void handleExport("fast")}>导出报告</button></td>
                  </tr>
                  <tr>
                    <td><strong>《AI 可见度深度体检报告》</strong></td>
                    <td>市场负责人 / 方案制定</td>
                    <td><button type="button" className="geo-link" onClick={() => onNavigate("diagnosis")}>核对诊断与排雷</button></td>
                    <td><button type="button" className="geo-btn sm" disabled={exporting !== null} onClick={() => void handleExport("deep")}>导出报告</button></td>
                  </tr>
                  <tr>
                    <td><strong>《月度 GEO 考核报告》（含 DiD 归因）</strong></td>
                    <td>管理层月度复盘</td>
                    <td><button type="button" className="geo-link" onClick={() => onNavigate("performance")}>核对效果与对照</button></td>
                    <td><button type="button" className="geo-btn sm primary" disabled={exporting !== null} onClick={() => void handleExport("monthly")}>导出月报</button></td>
                  </tr>
                  <tr>
                    <td><strong>《行业蓝海机会月报》（无私有数据）</strong></td>
                    <td>行业拓展 / 客户分享</td>
                    <td><button type="button" className="geo-link" onClick={() => onNavigate("industry")}>核对公开信号</button></td>
                    <td><button type="button" className="geo-btn sm" disabled={exporting !== null} onClick={() => void handleExport("industry")}>导出行业月报</button></td>
                  </tr>
                </tbody>
              </table>
              <div className="card-foot"><span>规则：报告严格保留所用数据版本与批次号，绝不写入「提升 X%」等违规承诺。</span></div>
            </section>
          </div>

          <div className="col-stack">
            <CheckListCard
              title="报告导出合规检查"
              sub="生成 PDF / HTML 前自动核对"
              items={[
                { title: "附带 95% 置信区间与样本量 n", note: "拒绝单点无样本数字", status: "y" },
                { title: "三率防倒挂校验通过", note: "E ≥ M ≥ R，异常批次自动阻断出报", status: "y" },
                { title: "对外行业月报自动脱敏", note: "仅含公开行业信号，绝不泄露客户私有询盘", status: "y" },
                { title: "导出文件自动归档", note: "保存在 data/exports/ 供随时复查", status: "y" },
              ]}
            />
            <StatusSpecCard />
          </div>
        </div>
      </div>
    );
  }

  // ================= 12. 数据源登记（保留 6 列 + 原型完整丰富度） =================
  if (pageKey === "sources") {
    const activeCnt = channels.filter((c) => c.is_active).length;
    const keyCnt = channels.filter((c) => c.has_api_key).length;
    const inactiveCnt = channels.length - activeCnt;
    const totalCh = Math.max(1, channels.length);

    return (
      <div>
        <div className="page-head">
          <div>
            <div className="eyebrow">System · 数据源</div>
            <h1>数据源登记</h1>
            <p className="lede">通道类型、模型 ID、密钥状态与单次估算分列透明呈现；官方 API 与 C 端校准绝不混算。</p>
          </div>
          <div className="actions">
            <button type="button" className="geo-btn" onClick={() => onNavigate("monitor")}>查看 GEO 监测</button>
          </div>
        </div>

        <div className="sec-title"><span className="n">01</span>核心指标</div>
        <div className="kpi-row">
          <KpiCard label="登记通道总数" value={String(channels.length)} unit="个" tagText="分列管理" tagTone="brand" deltaText="无公开 API 不假装已有" metaText="严格遵守合规采集红线" />
          <KpiCard label="正常启用" value={String(activeCnt)} unit="个" tagText="可用" tagTone="ok" deltaText="参与日常监测与复测" metaText="点击查看监测趋势" onClick={() => onNavigate("monitor")} />
          <KpiCard label="已配置密钥" value={String(keyCnt)} unit="个" tagText=".env 加载" tagTone="neutral" deltaText="严禁明文写入代码或 YAML" metaText="未配置默认走 Mock 零费" />
          <KpiCard label="停用 / 限流" value={String(inactiveCnt)} unit="个" tagText="自动跳过" tagTone={inactiveCnt > 0 ? "warn" : "ok"} deltaText="失败通道不计入分母" metaText="N/A 不等于 0%" />
        </div>

        <div className="sec-title sec-gap"><span className="n">02</span>采集通道登记表与健康占比</div>
        <div className="dash">
          <div className="col-stack">
            <section className="geo-card">
              <div className="card-head"><div><h2>采集通道登记表</h2><p className="sub">保留完整 6 维运维与成本字段</p></div></div>
              <table className="geo-tbl" style={{ marginTop: 0 }}>
                <thead>
                  <tr>
                    <th>通道名称</th>
                    <th>类型</th>
                    <th>模型 ID</th>
                    <th>密钥状态</th>
                    <th>单次估算</th>
                    <th>状态</th>
                  </tr>
                </thead>
                <tbody>
                  {channels.map((c) => (
                    <tr key={c.id}>
                      <td><strong>{c.name}</strong></td>
                      <td>{c.kind}</td>
                      <td>{c.model_id}</td>
                      <td><span className={`geo-tag ${c.has_api_key ? "ok" : "neutral"}`}>{c.has_api_key ? "已配置 Key" : "未配置 / Mock"}</span></td>
                      <td>¥{c.estimated_unit_cost_cny.toFixed(3)}</td>
                      <td><span className={`geo-tag ${c.is_active ? "ok" : "neutral"}`}>{c.is_active ? "✓ 启用" : "停用"}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <div className="card-foot"><span>规则：严禁编写自动化登录爬取各平台网页代码；搜索结果页不混算为 AI 引用。</span></div>
            </section>
          </div>

          <div className="col-stack">
            <HBarCard
              title="通道状态占比"
              sub={`共 ${channels.length} 个已登记通道`}
              rows={[
                { label: "正常启用", pct: (activeCnt / totalCh) * 100, valueText: `${activeCnt} / ${channels.length}`, color: "#0B7A57" },
                { label: "已配密钥", pct: (keyCnt / totalCh) * 100, valueText: `${keyCnt} / ${channels.length}`, color: "#1B4D8F" },
                { label: "停用 / 未启用", pct: (inactiveCnt / totalCh) * 100, valueText: `${inactiveCnt} / ${channels.length}`, color: "#94A3B8" },
              ]}
            />
            <StatusSpecCard />
          </div>
        </div>
      </div>
    );
  }

  // ================= 13. 指标注册表 =================
  if (pageKey === "indicators") {
    const sm = overview?.self_metrics;
    const hasSamples = Boolean(sm && sm.sample_count > 0);
    const indBarOpt: EChartsCoreOption = {
      tooltip: { trigger: "axis", valueFormatter: (v: unknown) => `${v}%` },
      grid: { top: 20, left: 48, right: 20, bottom: 32 },
      xAxis: { type: "category", data: ["曝光率 E", "提及率 M", "推荐率 R", "首选率 Top1"] },
      yAxis: { type: "value", min: 0, max: 100, axisLabel: { formatter: "{value}%" } },
      series: [
        {
          type: "bar",
          data: hasSamples
            ? [
                Number((sm!.exposure_rate * 100).toFixed(1)),
                Number((sm!.mention_rate * 100).toFixed(1)),
                Number((sm!.recommendation_rate * 100).toFixed(1)),
                Number((sm!.top1_rate * 100).toFixed(1)),
              ]
            : [0, 0, 0, 0],
          itemStyle: { color: "#1B4D8F", borderRadius: [6, 6, 0, 0] },
        },
      ],
    };

    const metricRows: Array<{ code: DrillMetricCode; name: string; formula: string; val: string; status: string }> = [
      { code: "EXPOSURE_RATE", name: "曝光率 E", formula: "宽口径命中 ÷ 有效回答", val: hasSamples ? pct(sm!.exposure_rate) : "暂无有效样本", status: "生效" },
      { code: "BRAND_MENTION_RATE", name: "提及率 M", formula: "提及回答 ÷ 有效回答", val: hasSamples ? pct(sm!.mention_rate) : "暂无有效样本", status: "生效" },
      { code: "BRAND_RECOMMEND_RATE", name: "推荐率 R", formula: "明确推荐 ÷ 有效回答", val: hasSamples ? pct(sm!.recommendation_rate) : "暂无有效样本", status: "生效" },
      { code: "BRAND_FIRST_CHOICE_RATE", name: "首选率 Top1", formula: "顺位第一推荐 ÷ 有效回答", val: hasSamples ? pct(sm!.top1_rate) : "暂无有效样本", status: "生效" },
    ];

    return (
      <div>
        <div className="page-head">
          <div>
            <div className="eyebrow">System · 口径</div>
            <h1>指标注册表</h1>
            <p className="lede">编码、公式、分子分母、排除规则与版本号集中定义；点击任意指标行可直接下钻原始证据四视图。</p>
          </div>
        </div>

        <div className="sec-title"><span className="n">01</span>核心指标</div>
        <div className="kpi-row">
          <KpiCard label="注册核心指标" value="12" unit="个" tagText="集中定义" tagTone="brand" deltaText="涵盖可见度/MDE/DiD/HHI" metaText="backend/app/metrics/ 纯函数" />
          <KpiCard label="三率防倒挂" value="开启" tagText="硬断言" tagTone="ok" deltaText="强制 E ≥ M ≥ R" metaText="违反即阻断批次出报" />
          <KpiCard label="跨行业通用算法" value="5" unit="大类" tagText="100% 通用" tagTone="ok" deltaText="与行业词典插件解耦" metaText="适用任意工业 B2B 行业" />
          <KpiCard label="前后端共用源" value="1" unit="套" tagText="唯一真相" tagTone="neutral" deltaText="前端只消费不重算" metaText={`当前判定 ${overview?.judge_version ?? "v1"}`} />
        </div>

        <div className="sec-title sec-gap"><span className="n">02</span>指标定义、当前值与口径治理</div>
        <div className="dash">
          <div className="col-stack">
            <section className="geo-card">
              <div className="card-head"><div><h2>核心指标定义表</h2><p className="sub">点击右侧「查看口径」直接在主区下钻原始回答</p></div></div>
              <table className="geo-tbl" style={{ marginTop: 0 }}>
                <thead><tr><th>metricCode</th><th>名称</th><th>公式摘要</th><th>当前值</th><th>操作</th></tr></thead>
                <tbody>
                  {metricRows.map((m) => (
                    <tr key={m.code}>
                      <td><code>{m.code}</code></td>
                      <td><strong>{m.name}</strong></td>
                      <td>{m.formula}</td>
                      <td>{m.val}</td>
                      <td><button type="button" className="geo-link" onClick={() => onDrill(m.code)}>查看口径</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>

            <section className="geo-card">
              <div className="card-head"><div><h2>四项核心指标当前值</h2><p className="sub">同一口径函数计算 · 单位 %</p></div></div>
              {hasSamples ? (
                <EChartBox option={indBarOpt} height={240} />
              ) : (
                <EmptyChartHint title="暂无有效指标样本" desc="完成首次采样与判定后，此处自动呈现四项核心指标对比柱状图。" adminTab="audit_run" onOpenAdmin={onOpenAdmin} />
              )}
            </section>
          </div>

          <div className="col-stack">
            <CheckListCard
              title="口径变更与防漂移检查"
              sub="保障跨周期数据可比性"
              items={[
                { title: "原始回答 Append-only 不可变", note: "answer_records 表只增不改", status: "y" },
                { title: "判定升级必须新增版本号", note: "不覆盖历史 answer_mentions 记录", status: "y" },
                { title: "模型版本变化处自动标断点", note: "不同指纹批次不做无条件同比", status: "y" },
                { title: "评估批次累计", note: `当前工作区已累计 ${runs.length} 次批次`, status: runs.length > 0 ? "y" : "n" },
              ]}
            />
            <StatusSpecCard />
          </div>
        </div>
      </div>
    );
  }

  // ================= 14 & 15. 二期接入预留页（AI 助手 / 能力门禁） =================
  const isAssistant = pageKey === "assistant";
  return (
    <div>
      <div className="phase2-banner">
        <div className="phase2-badge">二期</div>
        <div>
          <h3 style={{ margin: "0 0 4px", fontSize: 15, color: "var(--brand-deep)" }}>
            「{isAssistant ? "AI 助手" : "能力门禁"}」已规划为二期接入
          </h3>
          <p style={{ margin: 0, fontSize: 13, color: "var(--t2)" }}>
            一期已全面打通前台 17 个业务板块与独立管理员后台。本页作为二期能力入口预留。
          </p>
        </div>
      </div>
      <div className="page-head">
        <div>
          <div className="eyebrow">System · 二期规划</div>
          <h1>
            {isAssistant ? "AI 助手" : "能力门禁"} <span className="geo-tag neutral">二期接入</span>
          </h1>
          <p className="lede">
            {isAssistant
              ? "二期将接入上下文感知问答，所有回答强制绑定后端 MetricPoint 与 E1 原始证据。"
              : "二期将提供四态能力权限管控与工具注册表可视化管理（一期底层多租户隔离与合规闸门已生效）。"}
          </p>
        </div>
      </div>
    </div>
  );
};
