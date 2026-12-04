import React from "react";
import { Card, Col, Divider, Empty, Row, Segmented, Space, Table, Tag, Typography } from "antd";
import {
  ArrowDownOutlined,
  ArrowUpOutlined,
  CheckCircleOutlined,
  LinkOutlined,
} from "@ant-design/icons";
import { MENTION_STANCE_LABELS, formatDisplayLabel } from "../config/displayLabels";
import type { ThemeTokens } from "../config/themeConfig";
import type {
  MetricsDiffResult,
  QuestionSideBySideItem,
  RepresentativeAnswerPayload,
} from "../services/reportApi";

const { Text, Paragraph } = Typography;

const pct = (val: number | null | undefined) =>
  val === null || val === undefined ? "-" : `${(val * 100).toFixed(1)}%`;

const signedPct = (val: number | null | undefined) => {
  if (val === null || val === undefined) return "-";
  const num = val * 100;
  return `${num > 0 ? "+" : ""}${num.toFixed(1)}%`;
};

const GROUP_LABELS: Record<string, { label: string; color: string }> = {
  treatment: { label: "重点优化词", color: "blue" },
  control: { label: "参考对照词", color: "purple" },
  explore: { label: "拓展观察词", color: "default" },
};

function escapeRegExp(str: string): string {
  return str.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function renderHighlightedText(
  text: string,
  terms: string[],
  highlightBg: string,
  highlightColor: string
): React.ReactNode {
  if (!text) return <Text type="secondary">（无有效回答正文）</Text>;
  const validTerms = terms.filter((t) => t.trim().length > 0);
  if (validTerms.length === 0) return text;
  const pattern = new RegExp(`(${validTerms.map(escapeRegExp).join("|")})`, "gi");
  const parts = text.split(pattern);
  return parts.map((part, idx) => {
    const matched = validTerms.some((t) => t.toLowerCase() === part.toLowerCase());
    if (matched) {
      return (
        <mark
          key={`${idx}-${part}`}
          style={{
            backgroundColor: highlightBg,
            color: highlightColor,
            padding: "0 3px",
            borderRadius: "3px",
            fontWeight: 600,
          }}
        >
          {part}
        </mark>
      );
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
}

interface RetestQuestionDiffListProps {
  tokens: ThemeTokens;
  diffResult: MetricsDiffResult;
  filteredQuestions: QuestionSideBySideItem[];
  changeFilter: string;
  groupFilter: string;
  onChangeFilter: (val: string) => void;
  onGroupFilter: (val: string) => void;
}

export const RetestQuestionDiffList: React.FC<RetestQuestionDiffListProps> = ({
  tokens,
  diffResult,
  filteredQuestions,
  changeFilter,
  groupFilter,
  onChangeFilter,
  onGroupFilter,
}) => {
  const renderAnswerBox = (
    title: string,
    ans: RepresentativeAnswerPayload | null,
    highlightTerms: string[],
    isRetest: boolean
  ) => (
    <Card
      size="small"
      type="inner"
      title={
        <Space wrap size={tokens.spacing.xs_px}>
          <Text strong>{title}</Text>
          {ans ? (
            <>
              <Tag color={ans.is_mentioned ? "blue" : "default"}>
                {ans.is_mentioned ? "已提及我方" : "未提及"}
              </Tag>
              {ans.is_recommended && <Tag color="green">进入推荐名单</Tag>}
              {ans.rank_position && <Tag color="gold">第 {ans.rank_position} 位</Tag>}
              <Tag color={ans.stance === "positive" ? "success" : ans.stance === "negative" ? "error" : "default"}>
                {formatDisplayLabel(MENTION_STANCE_LABELS, ans.stance)}
              </Tag>
            </>
          ) : (
            <Tag>无有效样本</Tag>
          )}
        </Space>
      }
      style={{
        height: "100%",
        borderColor: isRetest && ans?.is_mentioned ? tokens.colors.success : tokens.colors.border,
      }}
    >
      {ans ? (
        <Space direction="vertical" size={tokens.spacing.sm_px} style={{ width: "100%" }}>
          <Paragraph
            style={{
              marginBottom: 0,
              whiteSpace: "pre-wrap",
              maxHeight: 220,
              overflowY: "auto",
              background: tokens.colors.bg_layout,
              padding: `${tokens.spacing.sm_px}px`,
              borderRadius: `${tokens.radius.sm_px}px`,
            }}
          >
            {renderHighlightedText(
              ans.answer_text,
              highlightTerms,
              tokens.colors.warning,
              tokens.colors.bg_surface
            )}
          </Paragraph>

          <div>
            <Text type="secondary">AI 参考网页来源（{ans.citations.length} 条）：</Text>
            {ans.citations.length === 0 ? (
              <Text type="secondary"> 无参考网页</Text>
            ) : (
              <Space
                direction="vertical"
                size={tokens.spacing.xs_px}
                style={{ width: "100%", marginTop: tokens.spacing.xs_px }}
              >
                {ans.citations.map((c) => (
                  <Space key={c.citation_id} wrap size={tokens.spacing.xs_px}>
                    {c.matched_action_log_id ? (
                      <Tag color="success" icon={<CheckCircleOutlined />}>
                        命中发布记录：{c.matched_action_platform ?? "我方发布"}
                      </Tag>
                    ) : c.is_self_owned ? (
                      <Tag color="blue">我方域名</Tag>
                    ) : (
                      <Tag>{c.domain}</Tag>
                    )}
                    <a
                      href={c.raw_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      style={{ wordBreak: "break-all", fontSize: 12 }}
                    >
                      <LinkOutlined /> {c.normalized_url || c.raw_url}
                    </a>
                  </Space>
                ))}
              </Space>
            )}
          </div>
        </Space>
      ) : (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="该轮无有效回答存证" />
      )}
    </Card>
  );

  return (
    <>
      <Divider orientation="left">
        直接证据：复测命中我方发布网页明细（{diffResult.retest_citation_hits.length} 条）
      </Divider>
      {diffResult.retest_citation_hits.length > 0 ? (
        <Table
          rowKey="citation_id"
          size="small"
          pagination={{ pageSize: 5 }}
          dataSource={diffResult.retest_citation_hits}
          columns={[
            { title: "命中问题", dataIndex: "question_text", key: "question_text" },
            { title: "发布平台", dataIndex: "platform", key: "platform", width: 140 },
            {
              title: "命中发布网址",
              dataIndex: "published_url",
              key: "published_url",
              render: (u: string) => (
                <a href={u} target="_blank" rel="noopener noreferrer">
                  <LinkOutlined /> {u}
                </a>
              ),
            },
          ]}
        />
      ) : (
        <Text type="secondary">本轮复测暂未检测到直接命中已发布链接的引用记录。</Text>
      )}

      <Divider orientation="left">
        逐题优化前后 AI 回答原文对比（共 {diffResult.question_comparisons.length} 题）
      </Divider>
      <Space wrap size={tokens.spacing.sm_px}>
        <Segmented
          value={changeFilter}
          onChange={(v) => onChangeFilter(String(v))}
          options={[
            { label: "全部题目", value: "all" },
            { label: "明显提升", value: "improved" },
            { label: "保持持平", value: "unchanged" },
            { label: "出现回落", value: "regressed" },
          ]}
        />
        <Segmented
          value={groupFilter}
          onChange={(v) => onGroupFilter(String(v))}
          options={[
            { label: "全部分组", value: "all" },
            { label: "重点优化词", value: "treatment" },
            { label: "参考对照词", value: "control" },
            { label: "拓展观察词", value: "explore" },
          ]}
        />
        {diffResult.highlight_terms.length > 0 && (
          <Text type="secondary">
            自动高亮我方品牌词：{diffResult.highlight_terms.slice(0, 4).join(" / ")}
          </Text>
        )}
      </Space>

      {filteredQuestions.length === 0 ? (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="当前筛选条件下无匹配题目" />
      ) : (
        <Space direction="vertical" size={tokens.spacing.md_px} style={{ width: "100%" }}>
          {filteredQuestions.map((item: QuestionSideBySideItem) => {
            const grpMeta = GROUP_LABELS[item.group] ?? { label: item.group, color: "default" };
            return (
              <Card
                key={item.question_id}
                size="small"
                title={
                  <Space wrap size={tokens.spacing.xs_px}>
                    <Tag color={grpMeta.color}>{grpMeta.label}</Tag>
                    <Text strong>{item.question_text}</Text>
                  </Space>
                }
                extra={
                  <Space wrap size={tokens.spacing.xs_px}>
                    <Tag
                      color={
                        item.change_status === "improved"
                          ? "success"
                          : item.change_status === "regressed"
                          ? "error"
                          : "default"
                      }
                      icon={
                        item.change_status === "improved" ? (
                          <ArrowUpOutlined />
                        ) : item.change_status === "regressed" ? (
                          <ArrowDownOutlined />
                        ) : undefined
                      }
                    >
                      提及率：{pct(item.baseline_mention_rate)} →{" "}
                      {pct(item.retest_mention_rate)}（{signedPct(item.mention_delta)}）
                    </Tag>
                    {item.hit_action_urls.length > 0 && (
                      <Tag color="success" icon={<CheckCircleOutlined />}>
                        命中发布记录 ×{item.hit_action_urls.length}
                      </Tag>
                    )}
                  </Space>
                }
              >
                <Row gutter={[tokens.spacing.md_px, tokens.spacing.md_px]}>
                  <Col xs={24} lg={12}>
                    {renderAnswerBox(
                      "优化前 · 基线代表性回答",
                      item.baseline_answer,
                      diffResult.highlight_terms,
                      false
                    )}
                  </Col>
                  <Col xs={24} lg={12}>
                    {renderAnswerBox(
                      "优化后 · 复测代表性回答",
                      item.retest_answer,
                      diffResult.highlight_terms,
                      true
                    )}
                  </Col>
                </Row>
              </Card>
            );
          })}
        </Space>
      )}
    </>
  );
};
