import React, { useCallback, useEffect, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Checkbox,
  Col,
  Empty,
  Input,
  List,
  Row,
  Space,
  Statistic,
  Tabs,
  Tag,
  Typography,
  message,
} from "antd";
import {
  CloudServerOutlined,
  DisconnectOutlined,
  ExclamationCircleOutlined,
  GlobalOutlined,
  LinkOutlined,
  ReloadOutlined,
  StopOutlined,
} from "@ant-design/icons";
import type { ThemeTokens } from "../config/themeConfig";
import type { WorkspaceItem } from "../services/workspaceApi";
import {
  DirectoryPageStatus,
  DirectoryStatusResult,
  compileWorkspaceDirectory,
  fetchWorkspaceDirectory,
  updateDirectoryIndexSubmission,
} from "../services/assetApi";

const { Text } = Typography;

interface DirectoryCompilerPanelProps {
  tokens: ThemeTokens;
  activeWorkspace: WorkspaceItem;
}

const STATUS_TAG_META: Record<
  DirectoryPageStatus,
  { label: string; color: string }
> = {
  draft: { label: "草稿 (draft)", color: "default" },
  online: { label: "在线服务中 (online)", color: "success" },
  degraded: { label: "停费降级 (degraded)", color: "warning" },
  offline: { label: "已下线 410 (offline)", color: "error" },
};

export const DirectoryCompilerPanel: React.FC<DirectoryCompilerPanelProps> = ({
  tokens,
  activeWorkspace,
}) => {
  const [data, setData] = useState<DirectoryStatusResult | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [compiling, setCompiling] = useState<boolean>(false);
  const [slugInput, setSlugInput] = useState<string>("");

  const loadStatus = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetchWorkspaceDirectory(activeWorkspace.id);
      setData(res);
      if (res.slug) {
        setSlugInput(res.slug);
      } else {
        setSlugInput("");
      }
    } catch (err) {
      message.error(err instanceof Error ? err.message : "加载 L1 档案库状态失败");
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace.id]);

  useEffect(() => {
    void loadStatus();
  }, [loadStatus]);

  const handleCompile = async (targetStatus: DirectoryPageStatus) => {
    setCompiling(true);
    try {
      const res = await compileWorkspaceDirectory(activeWorkspace.id, {
        slug: slugInput.trim() || undefined,
        status: targetStatus,
      });
      setData(res);
      if (res.slug) setSlugInput(res.slug);
      message.success(`L1 档案页编译完成（当前状态：${res.status_label ?? targetStatus}）`);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "编译 L1 档案页失败");
    } finally {
      setCompiling(false);
    }
  };

  const handleToggleSubmission = async (platformKey: string, checked: boolean) => {
    try {
      const res = await updateDirectoryIndexSubmission(
        activeWorkspace.id,
        platformKey,
        checked
      );
      setData(res);
      message.success("索引提交状态已更新");
    } catch (err) {
      message.error(err instanceof Error ? err.message : "更新索引提交状态失败");
    }
  };

  const factCount = data?.fact_count ?? data?.current_verified_facts ?? 0;
  const minFacts = data?.min_facts_for_index ?? 10;
  const statusMeta = data?.status ? STATUS_TAG_META[data.status] : null;
  const submissions = Object.values(data?.index_submissions ?? {});

  return (
    <Space direction="vertical" size={tokens.spacing.md_px} style={{ width: "100%" }}>
      <Alert
        type="info"
        showIcon
        message="L1 自有「工业企业 AI 档案库」静态编译与停费降级引擎（T-16）"
        description="核心域名权重沉淀在服务商自有平台：在服（online）时输出完整 JSON-LD、profile.md、Agentic Commerce catalog.json 并注入 contact_hook；停费降级（degraded）自动剥离参数表与联系钩子；停费下线（offline）物理删除页面并生成 410 Gone 规则；已核验事实低于 10 条强制 noindex 防降权。"
      />

      <Row gutter={[tokens.spacing.md_px, tokens.spacing.md_px]}>
        <Col xs={12} sm={6}>
          <Card size="small">
            <Statistic
              title="当前档案状态"
              value={statusMeta ? statusMeta.label : "尚未编译"}
              valueStyle={{ fontSize: 16 }}
            />
          </Card>
        </Col>
        <Col xs={12} sm={6}>
          <Card size="small">
            <Statistic
              title={`已核验事实数（门槛 ≥ ${minFacts}）`}
              value={factCount}
              suffix="条"
              valueStyle={{
                color: factCount >= minFacts ? tokens.colors.success : tokens.colors.warning,
              }}
            />
          </Card>
        </Col>
        <Col xs={12} sm={6}>
          <Card size="small">
            <Statistic
              title="搜索引擎索引许可"
              value={
                data?.initialized
                  ? data.is_indexable
                    ? "允许收录 (index)"
                    : "防降权保护 (noindex)"
                  : "待编译"
              }
              valueStyle={{
                fontSize: 16,
                color: data?.is_indexable ? tokens.colors.success : tokens.colors.warning,
              }}
            />
          </Card>
        </Col>
        <Col xs={12} sm={6}>
          <Card size="small">
            <Statistic
              title="静态文件落盘"
              value={
                data?.status === "offline"
                  ? "已物理删除 (410)"
                  : data?.page_files_exist
                    ? "已就绪"
                    : "未生成"
              }
              valueStyle={{ fontSize: 16 }}
            />
          </Card>
        </Col>
      </Row>

      {data?.initialized && !data.is_indexable && data.status === "online" && (
        <Alert
          type="warning"
          showIcon
          icon={<ExclamationCircleOutlined />}
          message={`防降权保护已触发（noindex）：当前仅 ${factCount} 条已核验事实，低于 ${minFacts} 条门槛`}
          description="系统已自动在 HTML <head> 写入 noindex, nofollow，并暂不将该页写入 sitemap.xml。请至「事实核验」补齐至 ≥ 10 条已核验事实后重新编译。"
        />
      )}

      <Card
        title={
          <Space size={tokens.spacing.sm_px}>
            <CloudServerOutlined />
            <span>编译与服务状态控制</span>
          </Space>
        }
        extra={
          <Button icon={<ReloadOutlined />} onClick={() => void loadStatus()} loading={loading}>
            刷新状态
          </Button>
        }
      >
        <Space wrap size={tokens.spacing.sm_px}>
          <Input
            addonBefore="目录 Slug"
            placeholder="留空自动生成（如 senda）"
            value={slugInput}
            onChange={(e) => setSlugInput(e.target.value)}
            style={{ width: 260 }}
          />
          <Button
            type="primary"
            icon={<GlobalOutlined />}
            loading={compiling}
            onClick={() => void handleCompile("online")}
          >
            编译并上线 (online)
          </Button>
          <Button
            icon={<DisconnectOutlined />}
            loading={compiling}
            onClick={() => void handleCompile("degraded")}
          >
            模拟停费降级 (degraded · 剥离参数与联系钩子)
          </Button>
          <Button
            danger
            icon={<StopOutlined />}
            loading={compiling}
            onClick={() => void handleCompile("offline")}
          >
            停费下线 (offline · 410 Gone)
          </Button>
        </Space>
        {data?.public_url && (
          <div style={{ marginTop: tokens.spacing.sm_px }}>
            <Text type="secondary">档案页标准 URL：{data.public_url} ｜ 输出根目录：{data.dist_root}</Text>
          </div>
        )}
      </Card>

      <Row gutter={[tokens.spacing.md_px, tokens.spacing.md_px]}>
        <Col xs={24} lg={16}>
          <Card title="静态编译产物实时预览">
            {!data?.initialized ? (
              <Empty description="尚未编译 L1 档案页，请点击上方「编译并上线 (online)」按钮" />
            ) : (
              <Tabs
                items={[
                  {
                    key: "html",
                    label: "index.html（实时效果预览）",
                    children: data.previews?.html ? (
                      <iframe
                        title="l1-directory-html-preview"
                        srcDoc={data.previews.html}
                        style={{
                          width: "100%",
                          height: 440,
                          border: `1px solid ${tokens.colors.border}`,
                          borderRadius: tokens.radius.sm_px,
                        }}
                      />
                    ) : (
                      <Empty description="当前页面已下线（offline）并从磁盘物理删除，访客请求将由 Nginx 返回 410 Gone" />
                    ),
                  },
                  {
                    key: "md",
                    label: "profile.md（AI 切片）",
                    children: (
                      <Input.TextArea
                        rows={16}
                        readOnly
                        value={data.previews?.markdown || "（已下线，无页面文件）"}
                      />
                    ),
                  },
                  {
                    key: "catalog",
                    label: "catalog.json（Agent 采购目录）",
                    children: (
                      <Input.TextArea
                        rows={16}
                        readOnly
                        value={data.previews?.catalog_json || ""}
                      />
                    ),
                  },
                  {
                    key: "robots",
                    label: "robots.txt / sitemap.xml / llms.txt / 410",
                    children: (
                      <Space direction="vertical" size={tokens.spacing.sm_px} style={{ width: "100%" }}>
                        <Text strong>robots.txt</Text>
                        <Input.TextArea rows={5} readOnly value={data.previews?.robots_txt || ""} />
                        <Text strong>sitemap.xml</Text>
                        <Input.TextArea rows={5} readOnly value={data.previews?.sitemap_xml || ""} />
                        <Text strong>llms.txt</Text>
                        <Input.TextArea rows={4} readOnly value={data.previews?.llms_txt || ""} />
                        <Text strong>nginx_gone.conf (410 Gone 映射)</Text>
                        <Input.TextArea rows={3} readOnly value={data.previews?.nginx_gone_conf || ""} />
                      </Space>
                    ),
                  },
                ]}
              />
            )}
          </Card>
        </Col>

        <Col xs={24} lg={8}>
          <Card title="搜索引擎站长索引提交清单">
            <List
              dataSource={submissions}
              locale={{ emptyText: "编译后加载站长提交清单" }}
              renderItem={(item) => (
                <List.Item>
                  <Space direction="vertical" size={2} style={{ width: "100%" }}>
                    <Space style={{ justifyContent: "space-between", width: "100%" }}>
                      <Checkbox
                        disabled={!data?.initialized}
                        checked={item.submitted}
                        onChange={(e) => void handleToggleSubmission(item.key, e.target.checked)}
                      >
                        <Text strong>{item.name}</Text>
                      </Checkbox>
                      <Tag color={item.submitted ? "success" : "default"}>
                        {item.submitted ? "已提交" : "待提交"}
                      </Tag>
                    </Space>
                    <Space size={tokens.spacing.sm_px}>
                      <a href={item.url} target="_blank" rel="noreferrer" style={{ fontSize: 12 }}>
                        <LinkOutlined /> 打开站长平台
                      </a>
                      {item.submitted_at && (
                        <Text type="secondary" style={{ fontSize: 11 }}>
                          {item.submitted_at.slice(0, 16).replace("T", " ")}
                        </Text>
                      )}
                    </Space>
                  </Space>
                </List.Item>
              )}
            />
          </Card>
        </Col>
      </Row>
    </Space>
  );
};
