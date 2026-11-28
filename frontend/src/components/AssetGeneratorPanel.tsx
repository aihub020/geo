import React, { useCallback, useEffect, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Checkbox,
  Col,
  Empty,
  Input,
  Row,
  Select,
  Space,
  Tag,
  Typography,
  message,
} from "antd";
import {
  BuildOutlined,
  CopyOutlined,
  DownloadOutlined,
  SafetyCertificateOutlined,
} from "@ant-design/icons";
import type { ThemeTokens } from "../config/themeConfig";
import type { WorkspaceItem } from "../services/workspaceApi";
import {
  AssetGeneratorMeta,
  GeneratedAssetItem,
  fetchAssetGenerators,
  generateWorkspaceAsset,
  runAssetComplianceCheck,
} from "../services/assetApi";

const { Text } = Typography;

interface AssetGeneratorPanelProps {
  tokens: ThemeTokens;
  activeWorkspace: WorkspaceItem;
}

export const AssetGeneratorPanel: React.FC<AssetGeneratorPanelProps> = ({
  tokens,
  activeWorkspace,
}) => {
  const [generators, setGenerators] = useState<AssetGeneratorMeta[]>([]);
  const [selectedType, setSelectedType] =
    useState<AssetGeneratorMeta["asset_type"]>("article");
  const [customTitle, setCustomTitle] = useState<string>("");
  const [topicFocus, setTopicFocus] = useState<string>("");
  const [targetPlatform, setTargetPlatform] = useState<string>("general");
  const [requireInterestDisclosure, setRequireInterestDisclosure] =
    useState<boolean>(false);
  const [includeContactHook, setIncludeContactHook] = useState<boolean>(true);
  const [generating, setGenerating] = useState<boolean>(false);
  const [generatedAsset, setGeneratedAsset] = useState<GeneratedAssetItem | null>(
    null
  );
  const [editableContent, setEditableContent] = useState<string>("");
  const [rechecking, setRechecking] = useState<boolean>(false);

  const loadGenerators = useCallback(async () => {
    try {
      const list = await fetchAssetGenerators();
      setGenerators(list);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "加载资产编译器列表失败");
    }
  }, []);

  useEffect(() => {
    void loadGenerators();
  }, [loadGenerators]);

  useEffect(() => {
    setGeneratedAsset(null);
    setEditableContent("");
  }, [activeWorkspace.id]);

  const activeMeta = generators.find((g) => g.asset_type === selectedType);

  const handleGenerate = async () => {
    setGenerating(true);
    try {
      const res = await generateWorkspaceAsset(activeWorkspace.id, {
        asset_type: selectedType,
        title: customTitle.trim() || undefined,
        topic_focus: topicFocus.trim() || undefined,
        require_interest_disclosure: requireInterestDisclosure,
        include_contact_hook: includeContactHook,
        target_platform: targetPlatform,
      });
      setGeneratedAsset(res);
      setEditableContent(res.content ?? "");
      if (res.compliance_report.passed) {
        message.success("交付物编译完成并已通过合规闸门（status=ready）");
      } else {
        message.warning("交付物已编译，但因缺失核验事实含 [待确认] 被合规闸门拦截");
      }
    } catch (err) {
      message.error(err instanceof Error ? err.message : "编译交付物失败");
    } finally {
      setGenerating(false);
    }
  };

  const handleRecheck = async () => {
    if (!generatedAsset) return;
    setRechecking(true);
    try {
      const res = await runAssetComplianceCheck(generatedAsset.id, {
        workspace_id: activeWorkspace.id,
        updated_content: editableContent,
      });
      setGeneratedAsset(res);
      setEditableContent(res.content ?? "");
      if (res.compliance_report.passed) {
        message.success("复检通过，已自动附加合规标识并流转至 ready");
      } else {
        message.warning("仍存在合规拦截项，请继续完善");
      }
    } catch (err) {
      message.error(err instanceof Error ? err.message : "复检失败");
    } finally {
      setRechecking(false);
    }
  };

  const handleCopy = async () => {
    if (!editableContent) return;
    try {
      await navigator.clipboard.writeText(editableContent);
      message.success("已复制正文到剪贴板");
    } catch {
      message.warning("当前浏览器禁止自动复制，请手动全选文本框复制");
    }
  };

  const handleDownload = () => {
    if (!generatedAsset || !editableContent) return;
    const blob = new Blob([editableContent], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${generatedAsset.asset_type}_${activeWorkspace.name}.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <Space direction="vertical" size={tokens.spacing.md_px} style={{ width: "100%" }}>
      <Alert
        type="info"
        showIcon
        message="AutoGEO 交付物资产编译向导（T-15）"
        description="所有交付物仅读取「已核验 / 客户已签收」的事实卡编译生成；若关键事实缺失，系统绝不杜撰，强制标注 [待确认] 并交由 T-14 合规闸门拦截提醒补齐。"
      />

      <Card title="1. 选择交付物类型（点击切换）">
        <Row gutter={[tokens.spacing.sm_px, tokens.spacing.sm_px]}>
          {generators.map((g) => {
            const isSelected = g.asset_type === selectedType;
            return (
              <Col key={g.asset_type} xs={24} md={12}>
                <Card
                  size="small"
                  hoverable
                  onClick={() => setSelectedType(g.asset_type)}
                  style={{
                    height: "100%",
                    borderColor: isSelected ? tokens.colors.primary : tokens.colors.border,
                    borderWidth: isSelected ? 2 : 1,
                  }}
                >
                  <Space direction="vertical" size={tokens.spacing.xs_px} style={{ width: "100%" }}>
                    <Space wrap>
                      <Text strong>{g.display_name}</Text>
                      <Tag color={isSelected ? "blue" : "default"}>{g.target_layer}</Tag>
                    </Space>
                    <Text type="secondary" style={{ fontSize: 12 }}>
                      {g.description}
                    </Text>
                  </Space>
                </Card>
              </Col>
            );
          })}
        </Row>
      </Card>

      <Card
        title="2. 编译参数设置"
        extra={
          <Button
            type="primary"
            icon={<BuildOutlined />}
            loading={generating}
            onClick={() => void handleGenerate()}
          >
            一键基于已核验事实卡编译资产
          </Button>
        }
      >
        <Row gutter={[tokens.spacing.md_px, tokens.spacing.sm_px]}>
          {selectedType === "article" && (
            <Col xs={24}>
              <div style={{ marginBottom: tokens.spacing.xs_px }}>
                <Text strong>🎯 适配目标 AI 平台（差异化信源优化与格式定制）：</Text>
              </div>
              <Select
                value={targetPlatform}
                onChange={(val) => setTargetPlatform(val)}
                style={{ width: "100%", marginBottom: tokens.spacing.sm_px }}
                options={[
                  {
                    value: "general",
                    label: "🌟 通用 AutoGEO 综合版（全主流 AI 兼顾）",
                  },
                  {
                    value: "deepseek",
                    label: "🔬 针对 DeepSeek · 硬核技术白皮书与工况参数推导矩阵（推荐发知乎专栏/工业官网）",
                  },
                  {
                    value: "doubao",
                    label: "🎯 针对 字节豆包 · 场景痛点型 FAQ 与避坑指南（推荐发今日头条/知乎/百家号）",
                  },
                  {
                    value: "yuanbao",
                    label: "📱 针对 腾讯元宝 · 微信公众号深度实测与标杆案例背书（推荐发企业认证公众号）",
                  },
                  {
                    value: "qianwen",
                    label: "🏭 针对 阿里通义千问 · B2B 源头工厂选型规格与履约保障书（推荐发 1688 / 官网）",
                  },
                  {
                    value: "wenxin",
                    label: "🔍 针对 百度文心一言 · Schema.org 结构化问答与权威科普（推荐发爱采购/百家号）",
                  },
                ]}
              />
            </Col>
          )}
          <Col xs={24} md={12}>
            <Text type="secondary">自定义标题（留空按模板自动命名）</Text>
            <Input
              style={{ marginTop: 4 }}
              placeholder="例如：精酿啤酒过滤硅藻土助滤剂选型指南"
              value={customTitle}
              onChange={(e) => setCustomTitle(e.target.value)}
            />
          </Col>
          <Col xs={24} md={12}>
            <Text type="secondary">聚焦应用工况 / 方向词（可选）</Text>
            <Input
              style={{ marginTop: 4 }}
              placeholder="例如：啤酒过滤 / 锂电池隔膜涂覆"
              value={topicFocus}
              onChange={(e) => setTopicFocus(e.target.value)}
            />
          </Col>
          <Col xs={24}>
            <Space wrap size={tokens.spacing.lg_px}>
              {activeMeta?.supports_interest_disclosure && (
                <Checkbox
                  checked={requireInterestDisclosure}
                  onChange={(e) => setRequireInterestDisclosure(e.target.checked)}
                >
                  作为自有内容号中立科普发布（强制附加利益关系披露标识，不注入直接商业联系钩子）
                </Checkbox>
              )}
              <Checkbox
                checked={includeContactHook}
                onChange={(e) => setIncludeContactHook(e.target.checked)}
              >
                注入工作区全局配置联系钩子（contact_hook）
              </Checkbox>
            </Space>
          </Col>
        </Row>
      </Card>

      <Card
        title="3. 编译输出与合规闸门结果"
        extra={
          generatedAsset && (
            <Space size={tokens.spacing.sm_px}>
              <Button icon={<CopyOutlined />} onClick={() => void handleCopy()}>
                复制正文
              </Button>
              <Button icon={<DownloadOutlined />} onClick={handleDownload}>
                下载 Markdown
              </Button>
              <Button
                type="primary"
                ghost
                icon={<SafetyCertificateOutlined />}
                loading={rechecking}
                onClick={() => void handleRecheck()}
              >
                保存修订并复检合规闸门
              </Button>
            </Space>
          )
        }
      >
        {!generatedAsset ? (
          <Empty description="选择交付物类型后，点击上方「一键基于已核验事实卡编译资产」生成交付内容" />
        ) : (
          <Space direction="vertical" size={tokens.spacing.sm_px} style={{ width: "100%" }}>
            {generatedAsset.compliance_report.passed ? (
              <Alert
                type="success"
                showIcon
                message={`合规闸门通过（状态：${generatedAsset.status}｜引用已核验事实卡 ${generatedAsset.fact_card_ids.length} 条）`}
                description={`已自动附加合规标识：${
                  (generatedAsset.compliance_report.disclosures_applied ?? []).join("；") ||
                  "已包含完整声明"
                }`}
              />
            ) : (
              <Alert
                type="error"
                showIcon
                message={`合规闸门拦截（状态：${generatedAsset.status}）—— 禁止发布`}
                description={(generatedAsset.compliance_report.blocked_reasons ?? []).join("；")}
              />
            )}
            <Input.TextArea
              rows={18}
              value={editableContent}
              onChange={(e) => setEditableContent(e.target.value)}
            />
          </Space>
        )}
      </Card>
    </Space>
  );
};
