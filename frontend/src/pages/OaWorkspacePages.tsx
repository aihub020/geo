import React, { useCallback, useEffect, useState } from "react";
import { Alert, Button, Card, Empty, Input, Modal, Space, Table, Tabs, Tag, message } from "antd";
import { ActionLedgerWorkbench } from "../components/ActionLedgerWorkbench";
import { AssetGeneratorPanel } from "../components/AssetGeneratorPanel";
import { AuditWorkbench } from "../components/AuditWorkbench";
import { BlueOceanWorkbench } from "../components/BlueOceanWorkbench";
import { CalibrationWorkbench } from "../components/CalibrationWorkbench";
import { ComplianceGatePanel } from "../components/ComplianceGatePanel";
import { DirectoryCompilerPanel } from "../components/DirectoryCompilerPanel";
import { FactsWorkbench, type FactConfigMeta } from "../components/FactsWorkbench";
import { HallucinationWorkbench } from "../components/HallucinationWorkbench";
import { QuestionBankWorkbench } from "../components/QuestionBankWorkbench";
import { ReportWorkbench } from "../components/ReportWorkbench";
import { RetestComparisonPanel } from "../components/RetestComparisonPanel";
import { RunWorkbench } from "../components/RunWorkbench";
import { CHANNEL_CATALOG, type NavKey, type ViewMode } from "../config/navigationConfig";
import type { ThemeTokens } from "../config/themeConfig";
import { generateWorkspaceAsset } from "../services/assetApi";
import {
  fetchInquiries,
  fetchProcessDiagnosis,
  importInquiriesBatch,
  runAllAudits,
  type AuditOverviewResult,
  type InquiryItem,
  type ProcessDiagnosisResult,
} from "../services/auditApi";
import type { HallucinationRiskItem } from "../services/judgeApi";
import type { QuestionConfigMeta } from "../services/questionApi";
import type {
  MetricsOverviewResult,
  MetricsTimelineResult,
  OaHomeData,
} from "../services/reportApi";
import type { MonitoringRunItem } from "../services/runApi";
import type {
  IndustryPackDetail,
  WorkspaceItem,
} from "../services/workspaceApi";

interface OaWorkspacePagesProps {
  pageKey: Exclude<NavKey, "home">;
  tokens: ThemeTokens;
  workspace: WorkspaceItem | null;
  industryPacks: IndustryPackDetail[];
  oaHome: OaHomeData | null;
  overview: MetricsOverviewResult | null;
  timeline: MetricsTimelineResult | null;
  runs: MonitoringRunItem[];
  audits: AuditOverviewResult | null;
  hallucinations: HallucinationRiskItem[];
  factConfig?: FactConfigMeta;
  questionConfig?: QuestionConfigMeta;
  onNavigate: (key: NavKey) => void;
  onSwitchMode: (mode: ViewMode) => void;
  onReloadWorkspace: () => void;
}

export const OaWorkspacePages: React.FC<OaWorkspacePagesProps> = ({
  pageKey,
  tokens,
  workspace,
  industryPacks,
  oaHome,
  overview,
  runs,
  audits,
  hallucinations,
  factConfig,
  questionConfig,
  onNavigate,
  onSwitchMode,
  onReloadWorkspace,
}) => {
  const [scanningAll, setScanningAll] = useState(false);
  const [monitorTab, setMonitorTab] = useState<"runs" | "hallucinations" | "plugin">("runs");
  const [salesTab, setSalesTab] = useState<"weapons" | "orders">("weapons");
  const [generatingSop, setGeneratingSop] = useState(false);
  const [sopPreview, setSopPreview] = useState<{ title: string; content: string } | null>(null);

  // 询盘与销售诊断状态
  const [inquiries, setInquiries] = useState<InquiryItem[]>([]);
  const [processDiag, setProcessDiag] = useState<ProcessDiagnosisResult | null>(null);
  const [rawInquiryText, setRawInquiryText] = useState("");
  const [rawInquiryChannel, setRawInquiryChannel] = useState("1688店铺");
  const [rawRespMins, setRawRespMins] = useState("35");
  const [importingInq, setImportingInq] = useState(false);

  const loadInquiryState = useCallback(async () => {
    if (!workspace) return;
    try {
      const [inqList, diag] = await Promise.all([
        fetchInquiries(workspace.id),
        fetchProcessDiagnosis(workspace.id),
      ]);
      setInquiries(inqList);
      setProcessDiag(diag);
    } catch {
      // ignore initial empty error
    }
  }, [workspace]);

  useEffect(() => {
    if (pageKey === "inquiries") {
      void loadInquiryState();
    }
  }, [pageKey, loadInquiryState]);

  if (!workspace) {
    return (
      <section className="geo-card">
        <Empty description="请先在左上角选择或创建一个企业工作区" />
      </section>
    );
  }

  const enabledChannelIds = oaHome?.enabled_channels ?? CHANNEL_CATALOG.map((c) => c.id);

  // =========================================================
  // (2) 企业知识大脑
  // =========================================================
  if (pageKey === "brain") {
    return (
      <div>
        <div className="page-head">
          <div>
            <div className="eyebrow">01 发现 · 企业动态知识大脑</div>
            <h1>{workspace.name} · 企业知识大脑与技术底牌</h1>
            <p className="lede">
              维护产品参数、工艺工况、资质有效期与《客户事实确认单》；所有内容产出受本大脑真实约束，绝不索要成本与利润机密。
            </p>
          </div>
          <div className="actions">
            <button type="button" className="geo-btn" onClick={() => onNavigate("keywords")}>
              下一步：确认 AI 商机词库 →
            </button>
          </div>
        </div>
        <FactsWorkbench tokens={tokens} activeWorkspace={workspace} factConfig={factConfig} />
      </div>
    );
  }

  // =========================================================
  // (3) 行情与增量雷达
  // =========================================================
  if (pageKey === "radar") {
    return (
      <div>
        <div className="page-head">
          <div>
            <div className="eyebrow">01 发现 · 行业行情与增量机会雷达</div>
            <h1>{workspace.name} · 行业政策、专利与高匹配蓝海雷达</h1>
            <p className="lede">
              全网抓取行业政策、论文专利与同行异动，算出 16 周趋势加速度与本厂技术匹配度，支持一键采纳生成高潜商机词。
            </p>
          </div>
          <div className="actions">
            <button type="button" className="geo-btn" onClick={() => onNavigate("keywords")}>
              查看已转化商机词 →
            </button>
          </div>
        </div>
        <BlueOceanWorkbench
          tokens={tokens}
          activeWorkspace={workspace}
          industryPacks={industryPacks}
        />
      </div>
    );
  }

  // =========================================================
  // (4) AI 商机词库
  // =========================================================
  if (pageKey === "keywords") {
    return (
      <div>
        <div className="page-head">
          <div>
            <div className="eyebrow">01 发现 · AI 智能算卷 + 人工补充</div>
            <h1>{workspace.name} · AI 高转化商机词库</h1>
            <p className="lede">
              系统基于全网真实提问自动聚类筛选高价值采购词（空白易抢 / 同行霸榜），人工勾选或补充特色词后锁定本期测试基线。
            </p>
          </div>
          <div className="actions">
            <button type="button" className="geo-btn" onClick={() => onNavigate("monitor")}>
              下一步：发起 AI 摸底实测 →
            </button>
          </div>
        </div>
        <QuestionBankWorkbench
          tokens={tokens}
          activeWorkspace={workspace}
          industryPacks={industryPacks}
          questionConfig={questionConfig}
        />
      </div>
    );
  }

  // =========================================================
  // (5) 全渠道体检
  // =========================================================
  if (pageKey === "audit") {
    const enabledChannels = CHANNEL_CATALOG.filter((ch) => enabledChannelIds.includes(ch.id));
    const summaryMap = new Map((audits?.dimension_summary ?? []).map((d) => [d.dimension, d]));
    const allIssues = (audits?.audits ?? []).flatMap((a) => a.issues_json ?? []);

    const handleRunAll = async () => {
      setScanningAll(true);
      try {
        await runAllAudits(workspace.id, workspace.contact_hook?.website);
        message.success("全渠道深度扫描已完成！评分与硬伤清单已更新。");
        onReloadWorkspace();
      } catch (err) {
        message.error(err instanceof Error ? err.message : "全渠道扫描失败");
      } finally {
        setScanningAll(false);
      }
    };

    return (
      <div>
        <div className="page-head">
          <div>
            <div className="eyebrow">02 诊断 · 弹性全渠道体检</div>
            <h1>{workspace.name} · 全渠道实时体检与整改闭环</h1>
            <p className="lede">
              动态读取本企业开启的 {enabledChannels.length} 个渠道模块，一键抓取真实硬伤并直达修复入口。
            </p>
          </div>
          <div className="actions">
            <Button type="primary" loading={scanningAll} onClick={() => void handleRunAll()}>
              ⚡ 一键全渠道深度扫描
            </Button>
          </div>
        </div>

        <section className="geo-card" style={{ marginBottom: 20 }}>
          <div className="card-head">
            <div>
              <h2>🌐 本企业已启用渠道健康评分（未启用渠道已在超管配置中隐藏）</h2>
              <p className="sub">综合体检分：{audits?.overall_score != null ? `${Math.round(audits.overall_score)} 分` : "请先点击右上角一键扫描"}</p>
            </div>
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))", gap: 12 }}>
            {enabledChannels.map((ch) => {
              const dimSummary = ch.auditDimension ? summaryMap.get(ch.auditDimension as never) : undefined;
              const score = dimSummary?.latest_score != null ? Math.round(dimSummary.latest_score) : null;
              return (
                <div key={ch.id} className="step-box">
                  <div style={{ display: "flex", justifyContent: "space-between", fontWeight: 700, marginBottom: 6 }}>
                    <span>{ch.name}</span>
                    <Tag color={score === null ? "default" : score >= 75 ? "green" : score >= 55 ? "orange" : "red"}>
                      {score !== null ? `${score}分` : "待扫描"}
                    </Tag>
                  </div>
                  <div style={{ fontSize: 12, color: "var(--t3)" }}>{ch.desc}</div>
                </div>
              );
            })}
          </div>
        </section>

        {allIssues.length > 0 && (
          <section className="geo-card" style={{ marginBottom: 20 }}>
            <div className="card-head">
              <div>
                <h2>🛠️ 抓到的真实硬伤清单（四步闭环处理）</h2>
                <p className="sub">每条均附带实际抓到的网页证据与一键整改入口</p>
              </div>
            </div>
            {allIssues.slice(0, 6).map((iss, idx) => (
              <div key={`${iss.code}-${idx}`} style={{ border: "1px solid var(--line)", borderRadius: 10, padding: 14, marginBottom: 12 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                  <b>{iss.title}</b>
                  <button
                    type="button"
                    className="geo-btn sm primary"
                    onClick={() => onNavigate(iss.dimension === "website" || iss.dimension === "seo" ? "subsite" : "content")}
                  >
                    一键去修复 →
                  </button>
                </div>
                <div className="diag-4step">
                  <div className="step-box">
                    <div style={{ fontSize: 12, fontWeight: 700, color: "var(--brand)", marginBottom: 4 }}>① 真实事实</div>
                    <div style={{ fontSize: 13 }}>{iss.evidence || "已捕获异常网页快照"}</div>
                  </div>
                  <div className="step-box">
                    <div style={{ fontSize: 12, fontWeight: 700, color: "var(--brand)", marginBottom: 4 }}>② 生意影响</div>
                    <div style={{ fontSize: 13 }}>{iss.business_impact || `扣除渠道健康分 ${iss.deduction} 分，导致精准采购流量流失`}</div>
                  </div>
                  <div className="step-box">
                    <div style={{ fontSize: 12, fontWeight: 700, color: "var(--brand)", marginBottom: 4 }}>③ AI 整改建议</div>
                    <div style={{ fontSize: 13 }}>{iss.recommendation}</div>
                  </div>
                  <div className="step-box">
                    <div style={{ fontSize: 12, fontWeight: 700, color: "var(--brand)", marginBottom: 4 }}>④ 证据链接</div>
                    <div style={{ fontSize: 12, wordBreak: "break-all" }}>{iss.affected_urls?.[0] || "工作区渠道实测"}</div>
                  </div>
                </div>
              </div>
            ))}
          </section>
        )}

        <section className="geo-card">
          <div className="card-head">
            <div>
              <h2>🔎 高级单项复检与诊断控制台</h2>
              <p className="sub">可针对官网、搜索、B2B、百科、自媒体逐项触发细粒度重测</p>
            </div>
          </div>
          <AuditWorkbench tokens={tokens} activeWorkspace={workspace} industryPacks={industryPacks} />
        </section>
      </div>
    );
  }

  // =========================================================
  // (6) AI 监测与错参排雷（含浏览器真机采集助手归位）
  // =========================================================
  if (pageKey === "monitor") {
    return (
      <div>
        <div className="page-head">
          <div>
            <div className="eyebrow">02 诊断 · AI 监测与错参排雷</div>
            <h1>{workspace.name} · 大模型实测、错参排雷与真机采集</h1>
            <p className="lede">
              发起批量基线摸底（先确认预算），揪出 AI 把我方参数或资质说错的祸首旧网页，并用浏览器插件核对真机回答与底部追问。
            </p>
          </div>
          <div className="actions">
            <button type="button" className="geo-btn primary" onClick={() => setMonitorTab("plugin")}>
              🧩 浏览器真机采集助手（{hallucinations.length} 条待排雷）
            </button>
          </div>
        </div>

        <section className="geo-card">
          <Tabs
            activeKey={monitorTab}
            onChange={(k) => setMonitorTab(k as typeof monitorTab)}
            items={[
              {
                key: "runs",
                label: "⚡ 批量 AI 实测与采样记录",
                children: <RunWorkbench tokens={tokens} activeWorkspace={workspace} />,
              },
              {
                key: "hallucinations",
                label: `🚨 AI 错参误导与负面排雷（${hallucinations.length}）`,
                children: <HallucinationWorkbench tokens={tokens} activeWorkspace={workspace} />,
              },
              {
                key: "plugin",
                label: "🧩 浏览器真机采集助手（插件同步 & 手动核对）",
                children: <CalibrationWorkbench tokens={tokens} activeWorkspace={workspace} />,
              },
            ]}
          />
        </section>
      </div>
    );
  }

  // =========================================================
  // (7) 同行底牌对标
  // =========================================================
  if (pageKey === "competitors") {
    const entityRows = overview?.entity_comparison ?? [];
    const topDomains = overview?.source_battlemap?.top_domains ?? [];

    return (
      <div>
        <div className="page-head">
          <div>
            <div className="eyebrow">02 诊断 · 同行底牌对标与引用信源拆解</div>
            <h1>{workspace.name} · 我方 vs 同行抢单表现与引用网页拆解</h1>
            <p className="lede">
              直接查看同一套采购问题下各同行在 AI 回答中的露脸、提及与优先推荐比例，并锁定高频被引用的同行网页做内容反超。
            </p>
          </div>
          <div className="actions">
            <button type="button" className="geo-btn primary" onClick={() => onNavigate("content")}>
              🚀 去撰写超纲反超稿 →
            </button>
          </div>
        </div>

        <section className="geo-card" style={{ marginBottom: 20 }}>
          <div className="card-head">
            <div>
              <h2>⚔️ 我方与核心同行 AI 抢单对比榜</h2>
              <p className="sub">基于当前最新已完成实测批次，严禁单维主观臆测</p>
            </div>
          </div>
          <Table
            rowKey="entity_id"
            pagination={false}
            dataSource={entityRows}
            locale={{ emptyText: "暂无实测对比数据，请先前往「AI 监测与错参排雷」执行一轮实测" }}
            columns={[
              {
                title: "企业名称",
                dataIndex: "entity_name",
                render: (name: string, rec) => (
                  <Space>
                    <b>{name}</b>
                    <Tag color={rec.role === "self" ? "blue" : "default"}>
                      {rec.role === "self" ? "我方企业" : "追踪同行"}
                    </Tag>
                  </Space>
                ),
              },
              {
                title: "AI 露脸占比",
                dataIndex: "exposure_rate",
                render: (v: number) => `${(v * 100).toFixed(1)}%`,
              },
              {
                title: "点名提及占比",
                dataIndex: "mention_rate",
                render: (v: number) => `${(v * 100).toFixed(1)}%`,
              },
              {
                title: "优先推荐占比",
                dataIndex: "recommendation_rate",
                render: (v: number) => <b>{(v * 100).toFixed(1)}%</b>,
              },
              {
                title: "第1顺位占比",
                dataIndex: "top1_rate",
                render: (v: number) => `${(v * 100).toFixed(1)}%`,
              },
            ]}
          />
        </section>

        <section className="geo-card">
          <div className="card-head">
            <div>
              <h2>🔗 AI 回答高频引用的信源域名榜（看清同行霸榜阵地）</h2>
              <p className="sub">优先抢占同行高频被引用的同类型高权重平台阵地</p>
            </div>
          </div>
          <Table
            rowKey="domain"
            pagination={false}
            dataSource={topDomains}
            locale={{ emptyText: "暂无引用域名记录" }}
            columns={[
              { title: "引用域名", dataIndex: "domain", render: (d: string) => <b>{d}</b> },
              { title: "平台类型", dataIndex: "platform_type" },
              { title: "被引用次数", dataIndex: "count" },
              {
                title: "归属",
                dataIndex: "is_self_owned",
                render: (own: boolean) => (
                  <Tag color={own ? "green" : "orange"}>{own ? "我方自有阵地" : "外部/同行信源"}</Tag>
                ),
              },
            ]}
          />
        </section>
      </div>
    );
  }

  // =========================================================
  // (8) 询盘与销售诊断
  // =========================================================
  if (pageKey === "inquiries") {
    const handleImportSingleInquiry = async () => {
      if (!rawInquiryText.trim()) {
        message.warning("请先粘贴一条真实微信或 1688 客户询盘聊天内容");
        return;
      }
      setImportingInq(true);
      try {
        const res = await importInquiriesBatch(workspace.id, [
          {
            channel: rawInquiryChannel,
            text: rawInquiryText.trim(),
            first_response_mins: Number(rawRespMins) || 30,
            followup_count: 1,
            is_converted: false,
          },
        ]);
        message.success(
          `已自动脱敏入库 ${res.imported_count} 条询盘！屏蔽敏感信息：手机 ${res.masking_stats.phones_masked ?? 0} 个`
        );
        setRawInquiryText("");
        await loadInquiryState();
      } catch (err) {
        message.error(err instanceof Error ? err.message : "导入脱敏失败");
      } finally {
        setImportingInq(false);
      }
    };

    return (
      <div>
        <div className="page-head">
          <div>
            <div className="eyebrow">02 诊断 · 询盘脱敏分析与销售承接诊断</div>
            <h1>{workspace.name} · 内部获客响应与客户卡壳问题诊断</h1>
            <p className="lede">
              客户聊天记录入库前自动抹除手机号、人名与公司名；精准识别响应超时漏单环节与销售高频答不上来的问题。
            </p>
          </div>
        </div>

        <div className="dash">
          <div className="col-stack">
            <section className="geo-card">
              <div className="card-head">
                <div>
                  <h2>📥 导入微信 / 1688 历史询盘（强制自动脱敏）</h2>
                  <p className="sub">支持直接粘贴原始聊天文本测试脱敏入库与问题提取</p>
                </div>
              </div>
              <Space direction="vertical" style={{ width: "100%" }} size={12}>
                <Space wrap>
                  <Input
                    addonBefore="线索渠道"
                    value={rawInquiryChannel}
                    onChange={(e) => setRawInquiryChannel(e.target.value)}
                    style={{ width: 220 }}
                  />
                  <Input
                    addonBefore="首次响应(分钟)"
                    value={rawRespMins}
                    onChange={(e) => setRawRespMins(e.target.value)}
                    style={{ width: 190 }}
                  />
                </Space>
                <Input.TextArea
                  rows={3}
                  placeholder="粘贴真实询盘（如：微信张先生 13800138000 问你们SD-545能不能平替进口Celite 545...）"
                  value={rawInquiryText}
                  onChange={(e) => setRawInquiryText(e.target.value)}
                />
                <Button type="primary" loading={importingInq} onClick={() => void handleImportSingleInquiry()}>
                  🛡️ 自动脱敏并入库分析
                </Button>
              </Space>
            </section>

            <section className="geo-card">
              <div className="card-head">
                <div>
                  <h2>📜 已脱敏询盘明细与提取采购问题（共 {inquiries.length} 条）</h2>
                  <p className="sub">数据库绝不存储明文手机号或联系人姓名</p>
                </div>
              </div>
              <Table
                rowKey="id"
                size="small"
                dataSource={inquiries}
                pagination={{ pageSize: 6 }}
                locale={{ emptyText: "暂无已导入询盘，请在上方导入或使用全渠道体检页导入 CSV" }}
                columns={[
                  { title: "来源渠道", dataIndex: "channel", width: 120 },
                  { title: "脱敏后对话记录", dataIndex: "masked_text" },
                  {
                    title: "首次响应",
                    dataIndex: "first_response_mins",
                    width: 110,
                    render: (v: number | null) =>
                      v != null ? (
                        <Tag color={v > (processDiag?.sla_target_mins ?? 60) ? "red" : "green"}>{v} 分钟</Tag>
                      ) : (
                        "—"
                      ),
                  },
                ]}
              />
            </section>
          </div>

          <div className="col-stack">
            <section className="geo-card">
              <div className="card-head">
                <div>
                  <h2>⏱️ 内部销售承接诊断指标</h2>
                  <p className="sub">超时响应率过高说明流量正在白白流失</p>
                </div>
              </div>
              <div style={{ display: "grid", gap: 10 }}>
                <div className="step-box">
                  <b>平均首次响应耗时：</b>
                  {processDiag?.avg_first_response_mins != null ? `${processDiag.avg_first_response_mins.toFixed(1)} 分钟` : "暂无数据"}
                </div>
                <div className="step-box">
                  <b>超时响应次数 / 占比：</b>
                  {processDiag ? `${processDiag.sla_breach_count} 次（${(processDiag.sla_breach_rate * 100).toFixed(1)}%）` : "暂无数据"}
                </div>
                <div className="step-box">
                  <b>AI 渠道来源占比：</b>
                  {processDiag ? `${(processDiag.ai_source_rate * 100).toFixed(1)}%` : "暂无数据"}
                </div>
                {(processDiag?.recommendations ?? []).map((rec, i) => (
                  <Alert key={i} type="info" showIcon message={rec} />
                ))}
              </div>
            </section>
          </div>
        </div>
      </div>
    );
  }

  // =========================================================
  // (9) 分平台内容智造
  // =========================================================
  if (pageKey === "content") {
    return (
      <div>
        <div className="page-head">
          <div>
            <div className="eyebrow">03 执行 · 同源多态内容智造（告别传统 SEO 水文）</div>
            <h1>{workspace.name} · 分平台自适应内容智造与合规闸门</h1>
            <p className="lede">
              同一套企业真实技术底牌，按 DeepSeek / 豆包 / 元宝 / 千问 / 抖音各自抓取偏好编译出差异化专业内容，并强制通过三层弹性合规检查。
            </p>
          </div>
          <div className="actions">
            <button type="button" className="geo-btn" onClick={() => onNavigate("sales")}>
              去协同工单发布追踪 →
            </button>
          </div>
        </div>
        <div className="col-stack">
          <AssetGeneratorPanel tokens={tokens} activeWorkspace={workspace} />
          <ComplianceGatePanel tokens={tokens} activeWorkspace={workspace} />
        </div>
      </div>
    );
  }

  // =========================================================
  // (10) 企业 AI 专属子站
  // =========================================================
  if (pageKey === "subsite") {
    return (
      <div>
        <div className="page-head">
          <div>
            <div className="eyebrow">03 执行 · 企业 AI 专属说明书子站</div>
            <h1>{workspace.name} · AI 专属子站编译、秒推收录与蜘蛛雷达</h1>
            <p className="lede">
              自动生成无渲染障碍的企业结构化说明书网页与领样暗号转化钩子，支持一键推送搜索引擎收录并统计真实 AI 爬虫来访。
            </p>
          </div>
        </div>
        <DirectoryCompilerPanel tokens={tokens} activeWorkspace={workspace} />
      </div>
    );
  }

  // =========================================================
  // (11) 销售赋能与协同工单
  // =========================================================
  if (pageKey === "sales") {
    const handleGenerateWeapon = async (assetType: "process_sop" | "marketing_plan") => {
      setGeneratingSop(true);
      try {
        const res = await generateWorkspaceAsset(workspace.id, {
          asset_type: assetType,
          include_contact_hook: true,
        });
        const asset = (res as { asset?: { title?: string; content?: string } }).asset;
        setSopPreview({
          title: asset?.title ?? (assetType === "process_sop" ? "销售接单流程 SOP" : "全网营销规划书"),
          content: asset?.content ?? "已生成，请前往分平台内容智造草稿箱查看完整内容。",
        });
        message.success("已基于当前企业大脑与诊断实况生成最新武器文档！");
      } catch (err) {
        message.error(err instanceof Error ? err.message : "生成失败，请先核验至少 1 条企业事实卡");
      } finally {
        setGeneratingSop(false);
      }
    };

    return (
      <div>
        <div className="page-head">
          <div>
            <div className="eyebrow">03 执行 · 对内武装销售 · 对外追踪发布</div>
            <h1>{workspace.name} · 销售赋能武器包与协同工单台账</h1>
            <p className="lede">
              一键生成《销售接单流程优化 SOP》与《全网营销规划书》武装一线销售；登记外网发布链接并自动追踪是否被 AI 引用命中。
            </p>
          </div>
        </div>

        <section className="geo-card">
          <Tabs
            activeKey={salesTab}
            onChange={(k) => setSalesTab(k as typeof salesTab)}
            items={[
              {
                key: "weapons",
                label: "⚔️ 对内销售赋能武器包",
                children: (
                  <Space direction="vertical" style={{ width: "100%" }} size={16}>
                    <Space wrap>
                      <Button type="primary" loading={generatingSop} onClick={() => void handleGenerateWeapon("process_sop")}>
                        ⚡ 一键生成《销售接单流程优化 SOP》
                      </Button>
                      <Button loading={generatingSop} onClick={() => void handleGenerateWeapon("marketing_plan")}>
                        📑 一键生成《全网营销整体规划书》
                      </Button>
                    </Space>
                    {sopPreview && (
                      <Card size="small" title={sopPreview.title}>
                        <pre style={{ whiteSpace: "pre-wrap", fontFamily: "inherit", margin: 0, maxHeight: 420, overflowY: "auto" }}>
                          {sopPreview.content}
                        </pre>
                      </Card>
                    )}
                  </Space>
                ),
              },
              {
                key: "orders",
                label: "📤 对外发布工单与 AI 引用命中追踪",
                children: <ActionLedgerWorkbench tokens={tokens} activeWorkspace={workspace} />,
              },
            ]}
          />
        </section>
      </div>
    );
  }

  // =========================================================
  // (12) 效果与转化复盘
  // =========================================================
  if (pageKey === "results") {
    const weights = oaHome?.bayesian_weights ?? [];
    return (
      <div>
        <div className="page-head">
          <div>
            <div className="eyebrow">04 验证 · 前后实效归因与大脑自动进化</div>
            <h1>{workspace.name} · 效果验证与转化反哺复盘</h1>
            <p className="lede">
              展示整改前后同一采购问题 AI 回答原文对比、动作落地时间轴、发布链接被 AI 引用铁证以及渠道转化权重自动进化日志。
            </p>
          </div>
          <div className="actions">
            <button type="button" className="geo-btn primary" onClick={() => onNavigate("reports")}>
              去报告中心导出 →
            </button>
          </div>
        </div>

        <RetestComparisonPanel tokens={tokens} activeWorkspace={workspace} runs={runs} />

        <section className="geo-card" style={{ marginTop: 20 }}>
          <div className="card-head">
            <div>
              <h2>🧠 企业大脑贝叶斯转化权重自动进化日志</h2>
              <p className="sub">系统根据各渠道真实询盘与成单率自动重算下月推荐火力分配，越用越懂贵司生意</p>
            </div>
          </div>
          {weights.length === 0 ? (
            <div className="notice-box">导入并标记成交询盘后，系统将自动在此生成各渠道权重进化建议。</div>
          ) : (
            <Table
              rowKey="channel"
              pagination={false}
              dataSource={weights}
              columns={[
                { title: "获客渠道", dataIndex: "channel" },
                { title: "累计询盘", dataIndex: "inquiries" },
                { title: "已成单", dataIndex: "converted" },
                { title: "AI来源线索", dataIndex: "ai_inquiries" },
                {
                  title: "系统进化权重倍数",
                  dataIndex: "weight_multiplier",
                  render: (w: number) => <Tag color={w >= 1.15 ? "green" : "blue"}>{w}x</Tag>,
                },
                { title: "下月火力分配建议", dataIndex: "suggestion" },
              ]}
            />
          )}
        </section>

        <details className="fold-drawer">
          <summary>📊 展开严谨统计验证明细（含参照词自然波动对比与置信区间，供技术核验）</summary>
          <div style={{ marginTop: 12, fontSize: 13, color: "var(--t2)", lineHeight: 1.8 }}>
            本期系统已在后台静默按比例配比未优化参照问题组，用于排除大模型自身升级带来的自然波动。上方对比面板中的净提升结果已自动扣除同期参照组自然变化。
          </div>
        </details>
      </div>
    );
  }

  // =========================================================
  // (13) 全景报告中心
  // =========================================================
  return (
    <div>
      <div className="page-head">
        <div>
          <div className="eyebrow">04 验证 · 全景商业报告交付中心</div>
          <h1>{workspace.name} · 商业报告预览与导出中心</h1>
          <p className="lede">
            支持一键进入给老板看的「3 屏深度体检沙盘」与「微信 1 页竖屏破冰简报」，或导出完整版诊断与月度复盘报告。
          </p>
        </div>
        <div className="actions">
          <button type="button" className="geo-btn primary" onClick={() => onSwitchMode("boss")}>
            📊 进入老板体检报告沙盘 →
          </button>
        </div>
      </div>

      <ReportWorkbench tokens={tokens} activeWorkspace={workspace} />

      <Modal open={false} footer={null} />
    </div>
  );
};
