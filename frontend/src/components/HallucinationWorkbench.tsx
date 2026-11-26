import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Col,
  Empty,
  Row,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
  message,
} from "antd";
import {
  BugOutlined,
  LinkOutlined,
  ReloadOutlined,
  WarningOutlined,
} from "@ant-design/icons";
import type { ThemeTokens } from "../config/themeConfig";
import type { WorkspaceItem } from "../services/workspaceApi";
import { HallucinationRiskItem, fetchHallucinations } from "../services/judgeApi";

const { Text, Paragraph } = Typography;

interface HallucinationWorkbenchProps {
  tokens: ThemeTokens;
  activeWorkspace: WorkspaceItem | null;
}

export const HallucinationWorkbench: React.FC<HallucinationWorkbenchProps> = ({
  tokens,
  activeWorkspace,
}) => {
  const [items, setItems] = useState<HallucinationRiskItem[]>([]);
  const [loading, setLoading] = useState<boolean>(false);

  const loadHallucinations = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const list = await fetchHallucinations(activeWorkspace.id);
      setItems(list);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "加载 AI 幻觉与负面排雷清单失败");
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace]);

  useEffect(() => {
    if (activeWorkspace) {
      void loadHallucinations();
    } else {
      setItems([]);
    }
  }, [activeWorkspace, loadHallucinations]);

  const stats = useMemo(() => {
    const conflictCount = items.reduce((acc, item) => acc + item.conflicts.length, 0);
    const negativeCount = items.filter((item) => item.has_negative_risk).length;
    const uniqueDomains = new Set<string>();
    items.forEach((item) =>
      item.suspected_misleading_sources.forEach((s) => {
        if (s.domain) uniqueDomains.add(s.domain);
      })
    );
    return {
      conflictCount,
      negativeCount,
      domainCount: uniqueDomains.size,
    };
  }, [items]);

  if (!activeWorkspace) {
    return <Empty description="请先选择客户工作区" />;
  }

  return (
    <Space direction="vertical" size={tokens.spacing.md_px} style={{ width: "100%" }}>
      <Alert
        type="info"
        showIcon
        message="AI 幻觉与负面排雷（仅比对已核验/签收的权威事实卡）"
        description="在「AI 批量实测」或「C 端校准台」采集完回答后，点击批次表上的「判定排雷」，系统会自动抓出 AI 把参数说错的地方、负面评价风险，并定位是哪条引用网址误导了 AI。"
      />

      <Row gutter={[tokens.spacing.md_px, tokens.spacing.md_px]}>
        <Col xs={12} md={8}>
          <Card size="small">
            <Statistic
              title="检出参数事实冲突"
              value={stats.conflictCount}
              prefix={<BugOutlined />}
              valueStyle={{
                color: stats.conflictCount > 0 ? tokens.colors.danger : tokens.colors.success,
              }}
              suffix="处"
            />
          </Card>
        </Col>
        <Col xs={12} md={8}>
          <Card size="small">
            <Statistic
              title="负面风险提及"
              value={stats.negativeCount}
              prefix={<WarningOutlined />}
              valueStyle={{
                color: stats.negativeCount > 0 ? tokens.colors.warning : tokens.colors.success,
              }}
              suffix="条"
            />
          </Card>
        </Col>
        <Col xs={24} md={8}>
          <Card size="small">
            <Statistic
              title="疑似误导信源域名"
              value={stats.domainCount}
              prefix={<LinkOutlined />}
              suffix="个"
            />
          </Card>
        </Col>
      </Row>

      <Card
        title="幻觉冲突与负面排雷明细"
        extra={
          <Button icon={<ReloadOutlined />} onClick={() => void loadHallucinations()}>
            刷新清单
          </Button>
        }
      >
        <Table<HallucinationRiskItem>
          rowKey="mention_id"
          size="small"
          loading={loading}
          dataSource={items}
          pagination={{ pageSize: 10 }}
          locale={{
            emptyText: "暂无幻觉冲突或负面风险（请先对实测批次点击「判定排雷」）",
          }}
          columns={[
            {
              title: "涉及实体 / 风险",
              width: 170,
              render: (_, rec) => (
                <Space direction="vertical" size={tokens.spacing.xs_px}>
                  <Text strong>{rec.entity_name}</Text>
                  <Space size={tokens.spacing.xs_px} wrap>
                    {rec.has_hallucination && <Tag color="red">参数幻觉冲突</Tag>}
                    {rec.has_negative_risk && <Tag color="orange">负面立场风险</Tag>}
                    <Tag>{rec.judge_version}</Tag>
                  </Space>
                </Space>
              ),
            },
            {
              title: "提问与 AI 原文摘录",
              render: (_, rec) => (
                <Space direction="vertical" size={tokens.spacing.xs_px}>
                  <Text strong>{rec.question_text}</Text>
                  <Paragraph type="secondary" style={{ marginBottom: 0 }}>
                    {rec.answer_excerpt}...
                  </Paragraph>
                </Space>
              ),
            },
            {
              title: "AI 错说 vs 已核验事实卡",
              width: 300,
              render: (_, rec) =>
                rec.conflicts.length === 0 ? (
                  <Text type="warning">命中负面评价风险词</Text>
                ) : (
                  <Space direction="vertical" size={tokens.spacing.xs_px}>
                    {rec.conflicts.map((ck, idx) => (
                      <div key={idx}>
                        <Tag color="red">{ck.attribute}</Tag>
                        <Text>
                          AI 声称 <Text delete>{ck.actual}</Text> ≠ 事实卡{" "}
                          <Text strong>{ck.expected}</Text>
                        </Text>
                      </div>
                    ))}
                  </Space>
                ),
            },
            {
              title: "疑似误导信源（直达 URL）",
              width: 240,
              render: (_, rec) =>
                rec.suspected_misleading_sources.length === 0 ? (
                  <Text type="secondary">该回答未返回引用 URL</Text>
                ) : (
                  <Space direction="vertical" size={tokens.spacing.xs_px}>
                    {rec.suspected_misleading_sources.map((src, idx) => (
                      <a key={idx} href={src.raw_url} target="_blank" rel="noreferrer">
                        <Tag color="geekblue" icon={<LinkOutlined />}>
                          {src.domain || src.normalized_url} ({src.platform_type})
                        </Tag>
                      </a>
                    ))}
                  </Space>
                ),
            },
          ]}
        />
      </Card>
    </Space>
  );
};
