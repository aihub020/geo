import React, { useEffect, useState } from "react";
import {
  Alert,
  Badge,
  Card,
  Col,
  ConfigProvider,
  Descriptions,
  Layout,
  List,
  Menu,
  Row,
  Space,
  Tag,
  Typography,
} from "antd";
import {
  AppstoreOutlined,
  AuditOutlined,
  CheckCircleOutlined,
  CompassOutlined,
  DatabaseOutlined,
  FileSearchOutlined,
  LineChartOutlined,
  QuestionCircleOutlined,
  ReloadOutlined,
} from "@ant-design/icons";
import { API_ENDPOINTS, REQUEST_CONFIG } from "./config/apiConfig";
import { NavKey, WORKBENCH_NAV_ITEMS } from "./config/navigationConfig";
import { DEFAULT_THEME_TOKENS, ThemeTokens } from "./config/themeConfig";

const { Header, Sider, Content } = Layout;
const { Title, Text, Paragraph } = Typography;

interface IndustryPackSummary {
  pack_id: string;
  name: string;
  version: string;
  product_keyword_count: number;
  application_count: number;
  parameter_count: number;
}

interface HealthData {
  status: string;
  app_name: string;
  version: string;
  environment: string;
  default_industry_pack: string;
  loaded_industry_packs: IndustryPackSummary[];
  active_channels_count: number;
  active_channels_by_kind: Record<string, number>;
  banned_words_count: number;
  sqlite_separated: boolean;
  theme_tokens: ThemeTokens;
}

const NAV_ICONS: Record<NavKey, React.ReactNode> = {
  overview: <AppstoreOutlined />,
  blue_ocean: <CompassOutlined />,
  question_bank: <QuestionCircleOutlined />,
  audit_and_run: <FileSearchOutlined />,
  facts_and_assets: <DatabaseOutlined />,
  action_ledger: <AuditOutlined />,
  retest_and_report: <LineChartOutlined />,
};

export const App: React.FC = () => {
  const [activeKey, setActiveKey] = useState<NavKey>("overview");
  const [health, setHealth] = useState<HealthData | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(true);

  const tokens = health?.theme_tokens ?? DEFAULT_THEME_TOKENS;
  const activeModule =
    WORKBENCH_NAV_ITEMS.find((item) => item.key === activeKey) ?? WORKBENCH_NAV_ITEMS[0];

  const fetchHealth = async () => {
    setLoading(true);
    setErrorMsg(null);
    const controller = new AbortController();
    const timer = window.setTimeout(
      () => controller.abort(),
      REQUEST_CONFIG.HEALTH_TIMEOUT_MS
    );

    try {
      const response = await fetch(API_ENDPOINTS.HEALTH, {
        signal: controller.signal,
      });
      const payload = await response.json();
      if (!response.ok || payload.code !== 0) {
        throw new Error(payload.message || `HTTP ${response.status}`);
      }
      setHealth(payload.data as HealthData);
    } catch (err) {
      const message = err instanceof Error ? err.message : "未知网络错误";
      setErrorMsg(`后端连接异常：${message}`);
      setHealth(null);
    } finally {
      window.clearTimeout(timer);
      setLoading(false);
    }
  };

  useEffect(() => {
    void fetchHealth();
  }, []);

  const defaultPack = health?.loaded_industry_packs.find(
    (item) => item.pack_id === health.default_industry_pack
  );

  return (
    <ConfigProvider
      theme={{
        token: {
          colorPrimary: tokens.colors.primary,
          colorSuccess: tokens.colors.success,
          colorWarning: tokens.colors.warning,
          colorError: tokens.colors.danger,
          colorBgLayout: tokens.colors.bg_layout,
          colorBgContainer: tokens.colors.bg_surface,
          colorText: tokens.colors.text_primary,
          colorTextSecondary: tokens.colors.text_secondary,
          colorBorder: tokens.colors.border,
          borderRadius: tokens.radius.md_px,
        },
      }}
    >
      <Layout style={{ minHeight: "100vh", background: tokens.colors.bg_layout }}>
        <Sider
          width={tokens.layout.sidebar_width_px}
          style={{
            background: tokens.colors.bg_sidebar,
            borderRight: `1px solid ${tokens.colors.border}`,
          }}
        >
          <div
            style={{
              padding: `${tokens.spacing.md_px}px`,
              borderBottom: `1px solid ${tokens.colors.bg_sidebar_active}`,
            }}
          >
            <Title
              level={5}
              style={{
                color: tokens.colors.text_on_dark,
                margin: 0,
              }}
            >
              GEO 与蓝海工作台
            </Title>
            <Text style={{ color: tokens.colors.text_muted }}>
              工业 B2B 标准化交付引擎
            </Text>
          </div>
          <Menu
            theme="dark"
            mode="inline"
            selectedKeys={[activeKey]}
            onClick={({ key }) => setActiveKey(key as NavKey)}
            style={{ background: tokens.colors.bg_sidebar }}
            items={WORKBENCH_NAV_ITEMS.map((item) => ({
              key: item.key,
              icon: NAV_ICONS[item.key],
              label: item.label,
            }))}
          />
        </Sider>

        <Layout>
          <Header
            style={{
              height: tokens.layout.header_height_px,
              lineHeight: `${tokens.layout.header_height_px}px`,
              background: tokens.colors.bg_surface,
              padding: `0 ${tokens.spacing.lg_px}px`,
              borderBottom: `1px solid ${tokens.colors.border}`,
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
            }}
          >
            <Space size={tokens.spacing.md_px}>
              <Badge
                status={health ? "success" : loading ? "processing" : "error"}
                text={
                  <Text strong>
                    {health
                      ? "后端服务在线"
                      : loading
                        ? "正在检测后端状态..."
                        : "后端未连接"}
                  </Text>
                }
              />
              {defaultPack && (
                <Tag color="blue">
                  当前行业包：{defaultPack.name}（{defaultPack.pack_id} v
                  {defaultPack.version}）
                </Tag>
              )}
              {health && (
                <Tag color="green">
                  已启用通道：{health.active_channels_count} 个
                </Tag>
              )}
            </Space>

            <Space
              size={tokens.spacing.sm_px}
              style={{ cursor: "pointer" }}
              onClick={() => void fetchHealth()}
            >
              <ReloadOutlined spin={loading} />
              <Text type="secondary">刷新状态</Text>
            </Space>
          </Header>

          <Content style={{ padding: `${tokens.spacing.lg_px}px` }}>
            <Space
              direction="vertical"
              size={tokens.spacing.md_px}
              style={{ width: "100%" }}
            >
              {errorMsg && (
                <Alert
                  type="error"
                  showIcon
                  message="尚未连接到本地后端服务"
                  description={`${errorMsg}。请确认已启动后端或执行 docker compose up -d。`}
                />
              )}

              <Card>
                <Space
                  direction="vertical"
                  size={tokens.spacing.xs_px}
                  style={{ width: "100%" }}
                >
                  <Space align="center" size={tokens.spacing.sm_px}>
                    <Title level={4} style={{ margin: 0 }}>
                      {activeModule.label}
                    </Title>
                    <Tag color="processing">
                      对应任务卡：{activeModule.milestoneCards}
                    </Tag>
                    <Tag icon={<CheckCircleOutlined />} color="default">
                      核心交付物：{activeModule.deliverable}
                    </Tag>
                  </Space>
                  <Paragraph
                    type="secondary"
                    style={{ marginBottom: 0, marginTop: tokens.spacing.xs_px }}
                  >
                    {activeModule.summary}
                  </Paragraph>
                </Space>
              </Card>

              <Row gutter={[tokens.spacing.md_px, tokens.spacing.md_px]}>
                <Col xs={24} lg={14}>
                  <Card title="本模块规划功能清单（按任务卡逐步点亮）">
                    <List
                      dataSource={activeModule.plannedFeatures}
                      renderItem={(feature) => (
                        <List.Item>
                          <Space size={tokens.spacing.sm_px}>
                            <Badge color={tokens.colors.primary} />
                            <Text>{feature}</Text>
                          </Space>
                        </List.Item>
                      )}
                    />
                  </Card>
                </Col>

                <Col xs={24} lg={10}>
                  <Card title="系统底座配置自检状态（T-00 实时读取）">
                    {health ? (
                      <Descriptions column={1} size="small" bordered>
                        <Descriptions.Item label="系统版本">
                          {health.app_name} v{health.version}（{health.environment}）
                        </Descriptions.Item>
                        <Descriptions.Item label="硅藻土种子产品词">
                          {defaultPack?.product_keyword_count ?? 0} 个核心产品词 /{" "}
                          {defaultPack?.application_count ?? 0} 个下游应用场景
                        </Descriptions.Item>
                        <Descriptions.Item label="行业核验物理参数">
                          {defaultPack?.parameter_count ?? 0} 项（含目数非线性换算与全铁/酸溶铁独立容差）
                        </Descriptions.Item>
                        <Descriptions.Item label="广告法禁用词库">
                          已加载 {health.banned_words_count} 条强制拦截词
                        </Descriptions.Item>
                        <Descriptions.Item label="数据库防锁隔离">
                          {health.sqlite_separated
                            ? "已启用（geo.db 与 huey.db 物理分离）"
                            : "异常"}
                        </Descriptions.Item>
                      </Descriptions>
                    ) : (
                      <Text type="secondary">等待后端健康检查数据返回...</Text>
                    )}
                  </Card>
                </Col>
              </Row>
            </Space>
          </Content>
        </Layout>
      </Layout>
    </ConfigProvider>
  );
};
