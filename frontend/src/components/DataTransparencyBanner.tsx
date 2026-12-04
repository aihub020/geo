import React from "react";
import type { WorkbenchPageKey } from "../config/navigationConfig";

export interface HonestWarningItem {
  code: string;
  level: "error" | "warn" | "info" | string;
  title: string;
  detail: string;
  action_hint?: string;
}

export interface TransparencyEntry {
  source_type?: string;
  label?: string;
  captured_at?: string | null;
  target_url?: string;
}

export interface DataTransparencyMap {
  site_crawl?: TransparencyEntry;
  platform_probe?: TransparencyEntry;
  ai_platforms?: TransparencyEntry;
  citation_map?: TransparencyEntry;
}

interface DataTransparencyBannerProps {
  transparency?: DataTransparencyMap | null;
  warnings?: HonestWarningItem[];
  onJump: (page: WorkbenchPageKey) => void;
}

function formatTimeShort(iso?: string | null): string {
  if (!iso) return "暂无记录";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(0, 16).replace("T", " ");
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export const DataTransparencyBanner: React.FC<DataTransparencyBannerProps> = ({
  transparency,
  warnings = [],
  onJump,
}) => {
  const hasTransparency = Boolean(
    transparency?.site_crawl ||
      transparency?.platform_probe ||
      transparency?.ai_platforms ||
      transparency?.citation_map
  );

  if (!hasTransparency && warnings.length === 0) return null;

  const badgeItems: Array<{ title: string; entry?: TransparencyEntry }> = [
    { title: "官网抓取", entry: transparency?.site_crawl },
    { title: "公开平台", entry: transparency?.platform_probe },
    { title: "AI 对话实测", entry: transparency?.ai_platforms },
    { title: "引用域名", entry: transparency?.citation_map },
  ].filter((item) => Boolean(item.entry));

  return (
    <div style={{ marginBottom: 18, display: "flex", flexDirection: "column", gap: 10 }}>
      {/* 全站数据透明标签条：标明每块数据的真实来源与采集时间 */}
      {badgeItems.length > 0 && (
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            gap: 8,
            alignItems: "center",
            padding: "10px 14px",
            borderRadius: 10,
            border: "1px solid var(--line)",
            background: "var(--surface-2, #f8fafc)",
            fontSize: 12,
          }}
        >
          <strong style={{ color: "var(--t1)", marginRight: 4 }}>🔍 数据来源与时效透明标签：</strong>
          {badgeItems.map(({ title, entry }) => {
            const st = entry?.source_type || "not_measured";
            const cls =
              st === "live_crawl" || st === "live_search"
                ? "ok"
                : st === "historical_ai_run"
                  ? "warn"
                  : "neutral";
            return (
              <span
                key={title}
                className={`tag ${cls}`}
                style={{ fontWeight: 500 }}
                title={entry?.target_url || entry?.captured_at || ""}
              >
                {title}：{entry?.label || "未知"}
                {entry?.captured_at ? ` · ${formatTimeShort(entry.captured_at)}` : ""}
              </span>
            );
          })}
        </div>
      )}

      {/* 诚实警示条：如实报告缺口、未实测项或未启动的免费引擎，绝不报喜不报忧 */}
      {warnings.map((w) => {
        const noticeCls = w.level === "error" ? "danger" : w.level === "warn" ? "warn" : "info";
        const jumpTarget: WorkbenchPageKey | null =
          w.code === "AI_PLATFORMS_NOT_MEASURED"
            ? "monitor"
            : w.code === "SITE_NO_PRODUCTS_EXTRACTED" || w.code === "SITE_UNREACHABLE"
              ? "brain"
              : null;
        return (
          <div
            key={w.code}
            className={`notice ${noticeCls}`}
            style={{
              margin: 0,
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              gap: 12,
              flexWrap: "wrap",
            }}
          >
            <div style={{ flex: "1 1 320px" }}>
              <strong>⚠️ {w.title}</strong>
              <div style={{ fontSize: 12, marginTop: 3 }}>
                {w.detail}
                {w.action_hint ? ` 建议：${w.action_hint}` : ""}
              </div>
            </div>
            {jumpTarget && (
              <button className="btn sm" onClick={() => onJump(jumpTarget)}>
                {jumpTarget === "monitor" ? "去实测 AI 平台 →" : "去完善企业资料 →"}
              </button>
            )}
          </div>
        );
      })}
    </div>
  );
};
