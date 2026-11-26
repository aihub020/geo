import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Col,
  Empty,
  List,
  Modal,
  Progress,
  Row,
  Select,
  Space,
  Statistic,
  Tag,
  Typography,
  message,
} from "antd";
import {
  CheckOutlined,
  CloseOutlined,
  DownloadOutlined,
  FileTextOutlined,
  LinkOutlined,
  PrinterOutlined,
  ReloadOutlined,
  RocketOutlined,
  SendOutlined,
} from "@ant-design/icons";
import type { ThemeTokens } from "../config/themeConfig";
import type { WorkspaceItem } from "../services/workspaceApi";
import {
  IndustryReportResult,
  OpportunityCardItem,
  OpportunityListResult,
  analyzeWorkspaceOpportunities,
  exportIndustryOpportunityReport,
  fetchWorkspaceOpportunities,
  promoteOpportunityQuestions,
  updateOpportunityStatus,
} from "../services/signalApi";

const { Text, Paragraph } = Typography;

interface OpportunityCardsPanelProps {
  tokens: ThemeTokens;
  activeWorkspace: WorkspaceItem | null;
  industryPackId: string;
}

const STATUS_TAG_META: Record<
  OpportunityCardItem["status"],
  { label: string; color: string }
> = {
  new: { label: "待评估", color: "blue" },
  accepted: { label: "已采纳", color: "green" },
  dismissed: { label: "已暂缓", color: "default" },
};

const pct = (val: number | undefined) =>
  val === undefined ? "-" : `${Math.round(val * 100)}%`;

export const OpportunityCardsPanel: React.FC<OpportunityCardsPanelProps> = ({
  tokens,
  activeWorkspace,
  industryPackId,
}) => {
  const [data, setData] = useState<OpportunityListResult | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [analyzing, setAnalyzing] = useState<boolean>(false);
  const [confidenceFilter, setConfidenceFilter] = useState<
    "credible" | "hypothesis" | undefined
  >(undefined);
  const [statusFilter, setStatusFilter] = useState<
    "new" | "accepted" | "dismissed" | undefined
  >(undefined);
  const [promotingCardId, setPromotingCardId] = useState<string | null>(null);

  // 行业机会月报弹窗
  const [exportingReport, setExportingReport] = useState<boolean>(false);
  const [reportResult, setReportResult] = useState<IndustryReportResult | null>(null);
  const [reportModalOpen, setReportModalOpen] = useState<boolean>(false);
  const iframeRef = useRef<HTMLIFrameElement | null>(null);

  const loadOpportunities = useCallback(async () => {
    if (!activeWorkspace) {
      setData(null);
      return;
    }
    setLoading(true);
    try {
      const res = await fetchWorkspaceOpportunities(activeWorkspace.id, {
        confidence: confidenceFilter,
        status: statusFilter,
      });
      setData(res);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "加载蓝海机会卡失败");
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, confidenceFilter, statusFilter]);

  useEffect(() => {
    void loadOpportunities();
  }, [loadOpportunities]);

  const handleAnalyze = async () => {
    if (!activeWorkspace) {
      message.warning("请先选择顶部客户工作区后再生成专属《蓝海机会卡》");
      return;
    }
    setAnalyzing(true);
    try {
      const res = await analyzeWorkspaceOpportunities(activeWorkspace.id);
      setData(res);
      if (res.card_count > 0) {
        message.success(
          `已生成 ${res.card_count} 张《蓝海机会卡》（其中 ${res.credible_count} 张具备 ≥2 类独立证据）`
        );
      } else {
        message.warning(res.message || "暂无可生成机会卡的动态主题，请先采集公开商情信号");
      }
    } catch (err) {
      message.error(err instanceof Error ? err.message : "生成蓝海机会卡失败");
    } finally {
      setAnalyzing(false);
    }
  };

  const handleUpdateStatus = async (
    cardId: string,
    status: "accepted" | "dismissed"
  ) => {
    if (!activeWorkspace) return;
    try {
      await updateOpportunityStatus(activeWorkspace.id, cardId, status);
      message.success(status === "accepted" ? "已采纳该蓝海机会" : "已暂缓该蓝海机会");
      await loadOpportunities();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "更新机会卡状态失败");
    }
  };

  const handlePromote = async (cardId: string) => {
    if (!activeWorkspace) return;
    setPromotingCardId(cardId);
    try {
      const res = await promoteOpportunityQuestions(activeWorkspace.id, cardId);
      message.success(
        `已成功转入 GEO 问题库：新增 ${res.created_count} 道非品牌商机题（跳过重复 ${res.skipped_duplicate_count} 道）`
      );
      await loadOpportunities();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "转入问题库失败");
    } finally {
      setPromotingCardId(null);
    }
  };

  const handleExportIndustryReport = async () => {
    setExportingReport(true);
    try {
      const res = await exportIndustryOpportunityReport({
        industry_pack: industryPackId,
        export_pdf: true,
      });
      setReportResult(res);
      setReportModalOpen(true);
      message.success(`《${res.industry_name} · 行业机会月报》生成成功（不含任何客户私数据）`);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "生成行业机会月报失败");
    } finally {
      setExportingReport(false);
    }
  };

  const handleDownloadHtml = () => {
    if (!reportResult) return;
    const blob = new Blob([reportResult.html_content], {
      type: "text/html;charset=utf-8",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = reportResult.filename.replace(/\.pdf$/i, ".html");
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <Space direction="vertical" size={tokens.spacing.md_px} style={{ width: "100%" }}>
      <Alert
        type="info"
        showIcon
        message="双产物交付说明：《蓝海机会卡》（单客户专属）与《行业机会月报》（独立跨客户收费产品线）"
        description="机会卡综合「需求强度 × 趋势加速度 × 低竞争度 × AI 可见度空白 × 已核验事实卡能力匹配度」计算评分，且至少具备 2 类独立证据方可标为「可信」；《行业机会月报》严格隔离所有客户私有数据，可按行业批量交付给多家非竞争企业。"
      />

      {/* 顶部控制台 */}
      <Card
        title="蓝海机会卡与行业月报控制台"
        extra={
          <Space wrap size={tokens.spacing.sm_px}>
            <Button
              icon={<FileTextOutlined />}
              loading={exportingReport}
              onClick={() => void handleExportIndustryReport()}
            >
              导出无私数据《行业机会月报》
            </Button>
            {activeWorkspace && (
              <>
                <Button
                  icon={<ReloadOutlined />}
                  loading={loading}
                  onClick={() => void loadOpportunities()}
                >
                  刷新
                </Button>
                <Button
                  type="primary"
                  icon={<RocketOutlined />}
                  loading={analyzing}
                  onClick={() => void handleAnalyze()}
                >
                  一键生成 / 刷新《蓝海机会卡》
                </Button>
              </>
            )}
          </Space>
        }
      >
        {!activeWorkspace ? (
          <Empty description="当前未选择客户工作区；您仍可点击右上角导出公开版《行业机会月报》，或先在顶部选择客户工作区生成专属《蓝海机会卡》。" />
        ) : (
          <Space direction="vertical" size={tokens.spacing.md_px} style={{ width: "100%" }}>
            <Row gutter={[tokens.spacing.md_px, tokens.spacing.md_px]}>
              <Col xs={12} sm={6}>
                <Statistic
                  title="当前已核验事实卡"
                  value={data?.verified_fact_count ?? 0}
                  suffix="条"
                />
              </Col>
              <Col xs={12} sm={6}>
                <Statistic
                  title="工作区机会卡总数"
                  value={data?.total_cards ?? data?.card_count ?? 0}
                  suffix="张"
                />
              </Col>
              <Col xs={12} sm={6}>
                <Statistic
                  title="「可信」级机会卡（≥2类证据）"
                  value={data?.credible_count ?? 0}
                  suffix="张"
                  valueStyle={{ color: tokens.colors.success }}
                />
              </Col>
              <Col xs={12} sm={6}>
                <Statistic
                  title="已采纳 / 转入问题库"
                  value={data?.accepted_count ?? 0}
                  suffix="张"
                  valueStyle={{ color: tokens.colors.primary }}
                />
              </Col>
            </Row>

            <Space wrap size={tokens.spacing.sm_px}>
              <Select
                allowClear
                placeholder="筛选置信度"
                style={{ width: 170 }}
                value={confidenceFilter}
                onChange={(v) => setConfidenceFilter(v)}
                options={[
                  { label: "可信（≥2类独立证据）", value: "credible" },
                  { label: "假设（待补交叉证据）", value: "hypothesis" },
                ]}
              />
              <Select
                allowClear
                placeholder="筛选处置状态"
                style={{ width: 150 }}
                value={statusFilter}
                onChange={(v) => setStatusFilter(v)}
                options={[
                  { label: "待评估", value: "new" },
                  { label: "已采纳", value: "accepted" },
                  { label: "已暂缓", value: "dismissed" },
                ]}
              />
            </Space>
          </Space>
        )}
      </Card>

      {/* 机会卡明细列表 */}
      {activeWorkspace && (
        <Space direction="vertical" size={tokens.spacing.md_px} style={{ width: "100%" }}>
          {(data?.cards ?? []).length === 0 ? (
            <Card>
              <Empty description="当前筛选条件下暂无机会卡，请先采集商情信号并点击「一键生成 / 刷新《蓝海机会卡》」" />
            </Card>
          ) : (
            (data?.cards ?? []).map((card) => {
              const statusMeta = STATUS_TAG_META[card.status];
              const scores = card.scores_json;
              const scorePct = Math.round(card.total_score * 100);

              return (
                <Card
                  key={card.id}
                  title={
                    <Space wrap size={tokens.spacing.sm_px}>
                      <Text strong style={{ fontSize: 16 }}>
                        {card.title}
                      </Text>
                      <Tag color={card.confidence === "credible" ? "success" : "warning"}>
                        {card.confidence === "credible"
                          ? "可信（≥2类独立证据）"
                          : "假设（单类证据，建议验证）"}
                      </Tag>
                      <Tag color={statusMeta.color}>{statusMeta.label}</Tag>
                      {card.time_window && <Tag color="purple">{card.time_window}</Tag>}
                    </Space>
                  }
                  extra={
                    <Space size={tokens.spacing.sm_px}>
                      <Text type="secondary">综合评分</Text>
                      <Progress
                        type="circle"
                        size={48}
                        percent={scorePct}
                        strokeColor={
                          scorePct >= 65
                            ? tokens.colors.success
                            : scorePct >= 45
                              ? tokens.colors.primary
                              : tokens.colors.warning
                        }
                      />
                    </Space>
                  }
                  actions={[
                    <Button
                      key="promote"
                      type="link"
                      icon={<SendOutlined />}
                      loading={promotingCardId === card.id}
                      onClick={() => void handlePromote(card.id)}
                    >
                      一键转入问题库（已关联 {card.linked_question_count} 题）
                    </Button>,
                    <Button
                      key="accept"
                      type="link"
                      icon={<CheckOutlined />}
                      disabled={card.status === "accepted"}
                      onClick={() => void handleUpdateStatus(card.id, "accepted")}
                    >
                      采纳机会
                    </Button>,
                    <Button
                      key="dismiss"
                      type="link"
                      icon={<CloseOutlined />}
                      disabled={card.status === "dismissed"}
                      onClick={() => void handleUpdateStatus(card.id, "dismissed")}
                    >
                      暂缓投入
                    </Button>,
                  ]}
                >
                  <Space direction="vertical" size={tokens.spacing.sm_px} style={{ width: "100%" }}>
                    <Paragraph style={{ marginBottom: 0 }}>{card.summary}</Paragraph>

                    {/* 5 维得分拆解 */}
                    <Row gutter={[tokens.spacing.sm_px, tokens.spacing.xs_px]}>
                      <Col xs={12} md={4}>
                        <Text type="secondary">需求强度：</Text>
                        <Text strong>{pct(scores.demand)}</Text>
                      </Col>
                      <Col xs={12} md={5}>
                        <Text type="secondary">趋势加速度分：</Text>
                        <Text strong>{pct(scores.growth)}</Text>
                      </Col>
                      <Col xs={12} md={5}>
                        <Text type="secondary">低竞争空间：</Text>
                        <Text strong>{pct(scores.low_comp)}</Text>
                      </Col>
                      <Col xs={12} md={5}>
                        <Text type="secondary">AI 可见度空白：</Text>
                        <Text strong>{pct(scores.v_gap)}</Text>
                      </Col>
                      <Col xs={12} md={5}>
                        <Text type="secondary">已核验能力匹配：</Text>
                        <Text strong>{pct(scores.match)}</Text>
                      </Col>
                    </Row>

                    {scores.gap_summary && (
                      <Alert
                        type={scores.match > 0 ? "success" : "warning"}
                        showIcon
                        message={`企业事实卡能力匹配（命中 ${scores.matched_fact_count ?? 0} 条已核验事实）`}
                        description={scores.gap_summary}
                      />
                    )}

                    <Row gutter={[tokens.spacing.md_px, tokens.spacing.sm_px]}>
                      <Col xs={24} lg={12}>
                        <Card size="small" title={`支撑证据链（${card.evidence_items.length} 条）`}>
                          <List
                            size="small"
                            dataSource={card.evidence_items}
                            locale={{ emptyText: "暂无关联证据" }}
                            renderItem={(ev) => (
                              <List.Item>
                                <Space
                                  direction="vertical"
                                  size={2}
                                  style={{ width: "100%" }}
                                >
                                  <Text style={{ fontSize: 12 }}>{ev.excerpt}</Text>
                                  {ev.url && (
                                    <a
                                      href={ev.url}
                                      target="_blank"
                                      rel="noreferrer"
                                      style={{ fontSize: 12 }}
                                    >
                                      <Space size={4}>
                                        <LinkOutlined />
                                        <span>查看原始出处</span>
                                      </Space>
                                    </a>
                                  )}
                                </Space>
                              </List.Item>
                            )}
                          />
                        </Card>
                      </Col>
                      <Col xs={24} lg={12}>
                        <Card size="small" title="建议落地动作清单">
                          <List
                            size="small"
                            dataSource={card.recommended_actions}
                            renderItem={(act) => (
                              <List.Item>
                                <Text style={{ fontSize: 12 }}>• {act}</Text>
                              </List.Item>
                            )}
                          />
                        </Card>
                      </Col>
                    </Row>
                  </Space>
                </Card>
              );
            })
          )}
        </Space>
      )}

      {/* 行业机会月报预览弹窗 */}
      <Modal
        open={reportModalOpen}
        onCancel={() => setReportModalOpen(false)}
        width={980}
        title={
          reportResult
            ? `${reportResult.industry_name} · 蓝海行业机会月报（${reportResult.report_month}）`
            : "行业机会月报预览"
        }
        footer={[
          <Button key="close" onClick={() => setReportModalOpen(false)}>
            关闭
          </Button>,
          <Button key="download" icon={<DownloadOutlined />} onClick={handleDownloadHtml}>
            下载 HTML 研报
          </Button>,
          <Button
            key="print"
            type="primary"
            icon={<PrinterOutlined />}
            onClick={() => iframeRef.current?.contentWindow?.print()}
          >
            打印 / 另存为 PDF
          </Button>,
        ]}
      >
        {reportResult && (
          <Space direction="vertical" size={tokens.spacing.sm_px} style={{ width: "100%" }}>
            <Alert
              type="success"
              showIcon
              message={`已导出无私数据行业月报：汇总 ${reportResult.public_signal_count} 条公开信号与 ${reportResult.topic_count} 个行业动态主题`}
              description={`服务器归档路径：${reportResult.html_path}${
                reportResult.pdf_generated && reportResult.pdf_path
                  ? ` ｜ PDF：${reportResult.pdf_path}`
                  : "（本地可点击右下角「打印 / 另存为 PDF」）"
              }`}
            />
            <iframe
              ref={iframeRef}
              title="行业机会月报预览"
              srcDoc={reportResult.html_content}
              style={{
                width: "100%",
                height: 540,
                border: `1px solid ${tokens.colors.border}`,
                borderRadius: tokens.radius.md_px,
              }}
            />
          </Space>
        )}
      </Modal>
    </Space>
  );
};
