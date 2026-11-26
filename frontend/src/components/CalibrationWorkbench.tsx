import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  Badge,
  Button,
  Card,
  Col,
  Drawer,
  Empty,
  Image,
  Input,
  InputNumber,
  Modal,
  Progress,
  Row,
  Select,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
  Upload,
  message,
} from "antd";
import type { UploadProps } from "antd";
import {
  CameraOutlined,
  CheckCircleOutlined,
  CopyOutlined,
  EditOutlined,
  InboxOutlined,
  PlusOutlined,
  ReloadOutlined,
} from "@ant-design/icons";
import { API_ENDPOINTS } from "../config/apiConfig";
import type { ThemeTokens } from "../config/themeConfig";
import type { WorkspaceItem } from "../services/workspaceApi";
import { QuestionSetItem, fetchQuestionSets } from "../services/questionApi";
import { ChannelSummaryItem, fetchChannels } from "../services/runApi";
import {
  CalibrationBoardResult,
  CalibrationRunItem,
  CalibrationTaskItem,
  captureCalibrationAnswer,
  createCalibrationRun,
  fetchCalibrationBoard,
  fetchCalibrationRuns,
} from "../services/calibrationApi";

const { Text, Paragraph } = Typography;
const { TextArea } = Input;
const { Dragger } = Upload;

interface CalibrationWorkbenchProps {
  tokens: ThemeTokens;
  activeWorkspace: WorkspaceItem | null;
}

export const CalibrationWorkbench: React.FC<CalibrationWorkbenchProps> = ({
  tokens,
  activeWorkspace,
}) => {
  const [channels, setChannels] = useState<ChannelSummaryItem[]>([]);
  const [questionSets, setQuestionSets] = useState<QuestionSetItem[]>([]);
  const [calibrationRuns, setCalibrationRuns] = useState<CalibrationRunItem[]>([]);
  const [selectedSetId, setSelectedSetId] = useState<string | undefined>(undefined);
  const [selectedPlatform, setSelectedPlatform] = useState<string>("doubao_web");
  const [questionsCount, setQuestionsCount] = useState<number>(10);

  const [activeRunId, setActiveRunId] = useState<string | undefined>(undefined);
  const [board, setBoard] = useState<CalibrationBoardResult | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [submitting, setSubmitting] = useState<boolean>(false);

  // 0 成本手动粘贴 + 截图抽屉状态
  const [drawerOpen, setDrawerOpen] = useState<boolean>(false);
  const [editingTask, setEditingTask] = useState<CalibrationTaskItem | null>(null);
  const [pageUrl, setPageUrl] = useState<string>("");
  const [answerText, setAnswerText] = useState<string>("");
  const [citationsText, setCitationsText] = useState<string>("");
  const [followupsText, setFollowupsText] = useState<string>("");
  const [screenshotBase64, setScreenshotBase64] = useState<string | null>(null);
  const [previewFilename, setPreviewFilename] = useState<string | null>(null);

  const consumerChannels = useMemo(
    () => channels.filter((c) => c.is_active && c.kind === "consumer_manual"),
    [channels]
  );

  const loadBoard = useCallback(
    async (runId: string) => {
      if (!activeWorkspace) return;
      try {
        const res = await fetchCalibrationBoard(activeWorkspace.id, runId);
        setBoard(res);
      } catch {
        setBoard(null);
      }
    },
    [activeWorkspace]
  );

  const loadInitial = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const [chList, setList, runList] = await Promise.all([
        fetchChannels(),
        fetchQuestionSets(activeWorkspace.id),
        fetchCalibrationRuns(activeWorkspace.id),
      ]);
      setChannels(chList);
      setQuestionSets(setList);
      setCalibrationRuns(runList);

      const frozen = setList.filter((s) => s.is_frozen);
      setSelectedSetId((curr) => (curr && frozen.some((s) => s.id === curr) ? curr : frozen[0]?.id));

      const manualChs = chList.filter((c) => c.is_active && c.kind === "consumer_manual");
      if (manualChs.length > 0 && !manualChs.some((c) => c.provider === selectedPlatform)) {
        setSelectedPlatform(manualChs[0].provider);
      }

      const nextRunId =
        activeRunId && runList.some((r) => r.id === activeRunId) ? activeRunId : runList[0]?.id;
      setActiveRunId(nextRunId);
      if (nextRunId) {
        await loadBoard(nextRunId);
      } else {
        setBoard(null);
      }
    } catch (err) {
      message.error(err instanceof Error ? err.message : "加载 C 端校准台失败");
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, activeRunId, loadBoard, selectedPlatform]);

  useEffect(() => {
    setActiveRunId(undefined);
    setBoard(null);
    if (activeWorkspace) {
      void loadInitial();
    }
  }, [activeWorkspace]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!activeWorkspace) {
    return <Empty description="请先选择客户工作区" />;
  }

  const handleCreateCalibrationRun = async () => {
    if (!selectedSetId) {
      message.warning("请先在「问题库」冻结一套考核题库");
      return;
    }
    setSubmitting(true);
    try {
      const created = await createCalibrationRun(activeWorkspace.id, {
        question_set_id: selectedSetId,
        platform: selectedPlatform,
        questions_count: questionsCount,
      });
      message.success(`已生成 ${created.target_count} 题 C 端校准任务表（0 元采集）`);
      setActiveRunId(created.id);
      await loadInitial();
      await loadBoard(created.id);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "生成 C 端校准任务失败");
    } finally {
      setSubmitting(false);
    }
  };

  const handleCopyText = async (text: string, label: string) => {
    try {
      await navigator.clipboard.writeText(text);
      message.success(`已复制${label}`);
    } catch {
      message.info(`请手动复制：${text}`);
    }
  };

  const openManualCaptureDrawer = (task: CalibrationTaskItem) => {
    setEditingTask(task);
    setPageUrl("");
    setAnswerText("");
    setCitationsText("");
    setFollowupsText("");
    setScreenshotBase64(null);
    setDrawerOpen(true);
  };

  const readFileAsBase64 = (file: File) => {
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        setScreenshotBase64(reader.result);
        message.success("截图已读取，提交时将一并安全存证");
      }
    };
    reader.readAsDataURL(file);
  };

  const uploadProps: UploadProps = {
    accept: ".png,.jpg,.jpeg,.webp",
    multiple: false,
    showUploadList: false,
    beforeUpload: (file) => {
      readFileAsBase64(file);
      return false;
    },
  };

  const handlePasteScreenshot = (e: React.ClipboardEvent) => {
    const items = e.clipboardData?.items;
    if (!items) return;
    for (let i = 0; i < items.length; i += 1) {
      if (items[i].type.startsWith("image/")) {
        const blob = items[i].getAsFile();
        if (blob) {
          readFileAsBase64(blob);
          break;
        }
      }
    }
  };

  const handleSubmitCapture = async () => {
    if (!board || !editingTask) return;
    if (!answerText.trim()) {
      message.warning("请先粘贴 AI 网页版给出的回答正文");
      return;
    }
    setSubmitting(true);
    try {
      const citations = citationsText
        .split(/\r?\n/)
        .map((line) => line.trim())
        .filter(Boolean)
        .map((url) => ({ title: "", url }));
      const followups = followupsText
        .split(/\r?\n/)
        .map((line) => line.trim())
        .filter(Boolean);

      const res = await captureCalibrationAnswer({
        workspace_id: activeWorkspace.id,
        run_id: board.run.id,
        question_id: editingTask.question_id,
        platform: board.run.platform,
        captured_at: new Date().toISOString(),
        page_url: pageUrl.trim() || undefined,
        answer_text: answerText.trim(),
        citations,
        followup_questions: followups,
        screenshot_base64: screenshotBase64,
      });
      message.success(
        `录入成功！进度 ${res.captured_count}/${res.target_count}` +
          (res.followup_added_count > 0 ? `，已反哺 ${res.followup_added_count} 条新追问入问题库` : "")
      );
      setDrawerOpen(false);
      await loadInitial();
      await loadBoard(board.run.id);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "提交 C 端校准数据失败");
    } finally {
      setSubmitting(false);
    }
  };

  const progressPct = board?.run.target_count
    ? Math.round((board.run.captured_count / board.run.target_count) * 100)
    : 0;

  return (
    <Space direction="vertical" size={tokens.spacing.md_px} style={{ width: "100%" }}>
      <Alert
        type="info"
        showIcon
        message="白帽合规校准：浏览器插件（extension/）与 0 成本手动粘贴/截图双通道"
        description="您只需自己在豆包/DeepSeek/元宝/千问网页版提问，点击 Chrome/Edge 插件一键抓图回传，或直接在本表点击「手动粘贴/截图录入」。绝不自动登录或爬取网页。"
      />

      <Card
        size="small"
        title="1. 生成 C 端 10 题校准任务表（实验组 5 + 对照组 5 均衡抽取）"
        extra={
          <Button
            type="primary"
            icon={<PlusOutlined />}
            loading={submitting}
            disabled={!selectedSetId}
            onClick={() => void handleCreateCalibrationRun()}
          >
            生成校准任务表
          </Button>
        }
      >
        <Row gutter={[tokens.spacing.md_px, tokens.spacing.sm_px]}>
          <Col xs={24} md={9}>
            <Text strong>选择已冻结考卷</Text>
            <Select
              style={{ width: "100%", marginTop: tokens.spacing.xs_px }}
              placeholder="请先冻结考核题库"
              value={selectedSetId}
              onChange={setSelectedSetId}
              options={questionSets
                .filter((s) => s.is_frozen)
                .map((s) => ({
                  value: s.id,
                  label: `${s.version_tag}（${s.items_snapshot.length} 题）`,
                }))}
            />
          </Col>
          <Col xs={24} md={9}>
            <Text strong>选择 C 端网页版平台</Text>
            <Select
              style={{ width: "100%", marginTop: tokens.spacing.xs_px }}
              value={selectedPlatform}
              onChange={setSelectedPlatform}
              options={consumerChannels.map((c) => ({
                value: c.provider,
                label: c.name,
              }))}
            />
          </Col>
          <Col xs={24} md={6}>
            <Text strong>本轮抽查题数</Text>
            <InputNumber
              min={2}
              max={50}
              style={{ width: "100%", marginTop: tokens.spacing.xs_px }}
              value={questionsCount}
              onChange={(v) => setQuestionsCount(v ?? 10)}
            />
          </Col>
        </Row>
      </Card>

      <Card
        title="2. 逐题打卡与 0 成本手动粘贴/截图校准台"
        extra={
          <Space>
            <Select
              style={{ width: 260 }}
              placeholder="选择校准任务批次"
              value={activeRunId}
              onChange={(val) => {
                setActiveRunId(val);
                void loadBoard(val);
              }}
              options={calibrationRuns.map((r) => ({
                value: r.id,
                label: `${r.channel_name} · ${r.captured_count}/${r.target_count}题 (${r.question_set_version ?? ""})`,
              }))}
            />
            <Button icon={<ReloadOutlined />} onClick={() => void loadInitial()}>
              刷新
            </Button>
          </Space>
        }
      >
        {!board ? (
          <Empty description="暂无 C 端校准任务，请先在上方生成一套 10 题校准任务表" />
        ) : (
          <Space direction="vertical" size={tokens.spacing.md_px} style={{ width: "100%" }}>
            <Row gutter={[tokens.spacing.md_px, tokens.spacing.sm_px]} align="middle">
              <Col xs={24} md={10}>
                <Text strong>
                  本轮采集进度（{board.run.captured_count} / {board.run.target_count} 题）：
                </Text>
                <Progress
                  percent={progressPct}
                  status={board.run.status === "completed" ? "success" : "active"}
                />
              </Col>
              <Col xs={12} md={7}>
                <Statistic
                  title="当前平台"
                  value={board.run.channel_name}
                />
              </Col>
              <Col xs={12} md={7}>
                <Statistic
                  title="已反哺新追问"
                  value={board.run.followup_added_total}
                  suffix="题入问题库"
                  valueStyle={{ color: tokens.colors.primary }}
                />
              </Col>
            </Row>

            <Table<CalibrationTaskItem>
              rowKey="question_id"
              size="small"
              loading={loading}
              dataSource={board.tasks}
              pagination={false}
              columns={[
                {
                  title: "#",
                  dataIndex: "order",
                  width: 48,
                },
                {
                  title: "分组",
                  dataIndex: "group",
                  width: 90,
                  render: (grp: string) => (
                    <Tag color={grp === "treatment" ? "blue" : grp === "control" ? "purple" : "default"}>
                      {grp === "treatment" ? "实验组" : grp === "control" ? "对照组" : "探索组"}
                    </Tag>
                  ),
                },
                {
                  title: "校准问题（点右侧复制去网页提问）",
                  dataIndex: "text",
                  render: (txt: string, rec) => (
                    <Space direction="vertical" size={tokens.spacing.xs_px}>
                      <Space>
                        <Text strong>{txt}</Text>
                        <Button
                          size="small"
                          type="link"
                          icon={<CopyOutlined />}
                          onClick={() => void handleCopyText(txt, "问题文本")}
                        >
                          复制问题
                        </Button>
                      </Space>
                      {rec.latest_answer_preview && (
                        <Text type="secondary">已录回答预览：{rec.latest_answer_preview}...</Text>
                      )}
                    </Space>
                  ),
                },
                {
                  title: "状态",
                  width: 120,
                  render: (_, rec) =>
                    rec.is_captured ? (
                      <Badge
                        status="success"
                        text={
                          <Tag color="green" icon={<CheckCircleOutlined />}>
                            已采集 ({rec.captured_count})
                          </Tag>
                        }
                      />
                    ) : (
                      <Badge status="default" text={<Tag>待采集</Tag>} />
                    ),
                },
                {
                  title: "操作（插件 / 0成本兜底）",
                  width: 280,
                  render: (_, rec) => (
                    <Space wrap>
                      <Button
                        size="small"
                        icon={<CopyOutlined />}
                        onClick={() =>
                          void handleCopyText(
                            `Workspace ID: ${activeWorkspace.id}\nRun ID: ${board.run.id}\nQuestion ID: ${rec.question_id}\nPlatform: ${board.run.platform}`,
                            "插件参数（3个ID）"
                          )
                        }
                      >
                        复制插件ID
                      </Button>
                      <Button
                        size="small"
                        type="primary"
                        icon={<EditOutlined />}
                        onClick={() => openManualCaptureDrawer(rec)}
                      >
                        粘贴/截图录入
                      </Button>
                      {rec.latest_screenshot_filename && (
                        <Button
                          size="small"
                          icon={<CameraOutlined />}
                          onClick={() => setPreviewFilename(rec.latest_screenshot_filename)}
                        >
                          看截图
                        </Button>
                      )}
                    </Space>
                  ),
                },
              ]}
            />
          </Space>
        )}
      </Card>

      {/* 0 成本手动粘贴 + 截图上传抽屉 */}
      <Drawer
        title="0 成本手动粘贴回答与截图存证"
        width={620}
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        extra={
          <Button type="primary" loading={submitting} onClick={() => void handleSubmitCapture()}>
            保存存证并反哺追问
          </Button>
        }
      >
        {editingTask && (
          <Space
            direction="vertical"
            size={tokens.spacing.md_px}
            style={{ width: "100%" }}
            onPaste={handlePasteScreenshot}
          >
            <Alert
              type="info"
              message={`题目 #${editingTask.order}：${editingTask.text}`}
              description="支持直接 Ctrl+V 粘贴剪贴板截图，或下方拖拽上传图片文件。"
            />

            <div>
              <Text strong>网页地址（可选）</Text>
              <Input
                style={{ marginTop: tokens.spacing.xs_px }}
                placeholder="如 https://www.doubao.com/chat/..."
                value={pageUrl}
                onChange={(e) => setPageUrl(e.target.value)}
              />
            </div>

            <div>
              <Text strong>AI 回答原文（必填）</Text>
              <TextArea
                rows={6}
                style={{ marginTop: tokens.spacing.xs_px }}
                placeholder="直接全选复制豆包 / DeepSeek / 元宝 / 千问网页版的回答内容贴到这里..."
                value={answerText}
                onChange={(e) => setAnswerText(e.target.value)}
              />
            </div>

            <div>
              <Text strong>引用网页链接（每行一条 URL，可选）</Text>
              <TextArea
                rows={3}
                style={{ marginTop: tokens.spacing.xs_px }}
                placeholder={"https://www.cnpowder.com.cn/...\nhttps://www.sohu.com/..."}
                value={citationsText}
                onChange={(e) => setCitationsText(e.target.value)}
              />
            </div>

            <div>
              <Text strong>AI 底部推荐追问（每行一题，自动反哺入问题库）</Text>
              <TextArea
                rows={2}
                style={{ marginTop: tokens.spacing.xs_px }}
                placeholder="例如：食品级硅藻土助滤剂酸溶铁国标是多少？"
                value={followupsText}
                onChange={(e) => setFollowupsText(e.target.value)}
              />
            </div>

            <div>
              <Text strong>屏幕截图存证（PNG/JPG/WEBP，可拖拽或 Ctrl+V 粘贴）</Text>
              <Dragger {...uploadProps} style={{ marginTop: tokens.spacing.xs_px }}>
                <p className="ant-upload-drag-icon">
                  <InboxOutlined />
                </p>
                <p className="ant-upload-text">点击上传或直接 Ctrl+V 粘贴截图</p>
              </Dragger>
              {screenshotBase64 && (
                <div style={{ marginTop: tokens.spacing.sm_px }}>
                  <Tag color="green">已附带截图（即将随表单保存）</Tag>
                  <Image src={screenshotBase64} width={220} />
                </div>
              )}
            </div>
          </Space>
        )}
      </Drawer>

      {/* 已落盘截图预览弹窗 */}
      <Modal
        title="C 端校准截图存证预览"
        open={previewFilename !== null}
        footer={null}
        onCancel={() => setPreviewFilename(null)}
        width={720}
      >
        {previewFilename && (
          <Paragraph style={{ textAlign: "center", marginBottom: 0 }}>
            <Image
              src={API_ENDPOINTS.workspaceCalibrationScreenshot(
                activeWorkspace.id,
                previewFilename
              )}
              alt="C 端校准截图"
            />
          </Paragraph>
        )}
      </Modal>
    </Space>
  );
};
