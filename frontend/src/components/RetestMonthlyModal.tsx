import React, { useRef } from "react";
import { Button, Modal, Space, Typography } from "antd";
import { DownloadOutlined, PrinterOutlined } from "@ant-design/icons";
import type { ThemeTokens } from "../config/themeConfig";
import type { MonthlyAssessmentReportResult } from "../services/reportApi";

const { Text } = Typography;

interface RetestMonthlyModalProps {
  tokens: ThemeTokens;
  open: boolean;
  report: MonthlyAssessmentReportResult | null;
  onClose: () => void;
  onDownloadHtml: () => void;
}

export const RetestMonthlyModal: React.FC<RetestMonthlyModalProps> = ({
  tokens,
  open,
  report,
  onClose,
  onDownloadHtml,
}) => {
  const iframeRef = useRef<HTMLIFrameElement | null>(null);

  return (
    <Modal
      title={`《月度考核报告》预览（${report?.period_label ?? ""} · ${report?.filename ?? ""}）`}
      open={open}
      width={980}
      onCancel={onClose}
      footer={[
        <Button key="close" onClick={onClose}>关闭</Button>,
        <Button key="html" icon={<DownloadOutlined />} onClick={onDownloadHtml}>下载 HTML 报告</Button>,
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
      {report && (
        <Space direction="vertical" size={tokens.spacing.sm_px} style={{ width: "100%" }}>
          <Text type="secondary">已归档：{report.output_path}</Text>
          <iframe
            ref={iframeRef}
            title="monthly-assessment-report-preview"
            srcDoc={report.html_content}
            style={{
              width: "100%",
              height: 540,
              border: `1px solid ${tokens.colors.border}`,
              borderRadius: tokens.radius.sm_px,
            }}
          />
        </Space>
      )}
    </Modal>
  );
};
