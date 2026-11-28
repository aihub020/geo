import React from "react";
import { Tag, Tooltip } from "antd";

export type TruthBadgeKind = "real_crawl" | "manual_verified" | "not_detected";

interface SourceBadgeProps {
  kind: TruthBadgeKind;
  url?: string | null;
  capturedAt?: string | null;
  note?: string;
}

/**
 * 全局三色真实性徽章（严格遵循 v4.1 规范）：
 * - 🟢 真实抓取（附 URL 与时间）
 * - 🔵 人工核验
 * - ⚪ 未检出待补采
 */
export const SourceBadge: React.FC<SourceBadgeProps> = ({ kind, url, capturedAt, note }) => {
  const timeText = capturedAt ? capturedAt.slice(0, 16).replace("T", " ") : "";

  if (kind === "real_crawl") {
    const tip = [
      url ? `来源 URL：${url}` : "",
      timeText ? `抓取时间：${timeText}` : "",
      note || "",
    ]
      .filter(Boolean)
      .join(" ｜ ");
    return (
      <Tooltip title={tip || "真实抓取入库"}>
        <Tag color="success" style={{ marginInlineEnd: 0, fontWeight: 600 }}>
          🟢 真实抓取{timeText ? ` · ${timeText.slice(5, 16)}` : ""}
        </Tag>
      </Tooltip>
    );
  }

  if (kind === "manual_verified") {
    return (
      <Tooltip title={note || "由企业或顾问人工核验确认"}>
        <Tag color="processing" style={{ marginInlineEnd: 0, fontWeight: 600 }}>
          🔵 人工核验
        </Tag>
      </Tooltip>
    );
  }

  return (
    <Tooltip title={note || "当前渠道尚未抓到真实数据，严禁脑补，可点击补采或用插件回传"}>
      <Tag color="default" style={{ marginInlineEnd: 0, fontWeight: 600 }}>
        ⚪ 未检出待补采
      </Tag>
    </Tooltip>
  );
};
