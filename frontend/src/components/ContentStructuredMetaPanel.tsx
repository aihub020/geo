import React, { useState } from "react";
import type {
  SeoMetaContract,
  SimilarityReport,
  VideoScriptSegment,
  WhiteboxCheckItem,
} from "../services/contentStudioApi";

interface Props {
  seoMeta: SeoMetaContract | null;
  whiteboxChecks: WhiteboxCheckItem[];
  similarityReport: SimilarityReport | null;
  videoSegments: VideoScriptSegment[];
  pinnedComment: string;
  onNotify: (msg: string) => void;
}

export const ContentStructuredMetaPanel: React.FC<Props> = ({
  seoMeta,
  whiteboxChecks,
  similarityReport,
  videoSegments,
  pinnedComment,
  onNotify,
}) => {
  const [showCode, setShowCode] = useState(false);

  if (!seoMeta && whiteboxChecks.length === 0 && videoSegments.length === 0) {
    return null;
  }

  function handlePrintScript() {
    const win = window.open("", "_blank", "width=960,height=720");
    if (!win) return;
    const rows = videoSegments
      .map(
        (s) =>
          `<tr><td style="padding:8px;border:1px solid #ccc;font-weight:700">${s.time_range}<br/><small>${s.stage}</small></td>` +
          `<td style="padding:8px;border:1px solid #ccc">${s.visual_cue}</td>` +
          `<td style="padding:8px;border:1px solid #ccc">${s.spoken_script}</td>` +
          `<td style="padding:8px;border:1px solid #ccc;color:#1d4ed8;font-weight:600">${s.screen_subtitle}</td></tr>`
      )
      .join("");
    win.document.write(
      `<html><head><title>短视频三分栏实拍脚本</title></head><body style="font-family:Microsoft YaHei,sans-serif;padding:20px">` +
        `<h2>短视频三分栏实拍脚本表（手机照拍版）</h2>` +
        `<table style="width:100%;border-collapse:collapse;font-size:13px"><thead><tr style="background:#eef3fc">` +
        `<th style="padding:8px;border:1px solid #ccc">时间段</th><th style="padding:8px;border:1px solid #ccc">镜头实拍画面指示</th>` +
        `<th style="padding:8px;border:1px solid #ccc">逐字口播稿</th><th style="padding:8px;border:1px solid #ccc">屏幕大字字幕</th></tr></thead>` +
        `<tbody>${rows}</tbody></table>` +
        `<div style="margin-top:16px;padding:12px;border:1px solid #ccc"><b>置顶标准问答评论：</b><pre style="white-space:pre-wrap">${pinnedComment}</pre></div>` +
        `</body></html>`
    );
    win.document.close();
    win.print();
  }

  return (
    <div style={{ display: "grid", gap: 14, marginBottom: 16 }}>
      {videoSegments.length > 0 && (
        <div className="card" style={{ borderColor: "var(--brand-soft)" }}>
          <div className="card-head">
            <div>
              <h2>🎬 30–60 秒短视频三分栏实拍脚本表（豆包抖音 & 元宝视频号）</h2>
              <p className="sub">可直接打印拿手机照拍，100% 对齐企业知识库参数与不适用边界</p>
            </div>
            <div className="actions" style={{ gap: 8 }}>
              <button className="btn sm primary" onClick={handlePrintScript}>
                🖨️ 打印实拍脚本表
              </button>
              {pinnedComment && (
                <button
                  className="btn sm ok"
                  onClick={() => {
                    void navigator.clipboard.writeText(pinnedComment);
                    onNotify("已复制官方标准置顶问答评论，发布视频后直接置顶！");
                  }}
                >
                  📌 复制置顶标准评论
                </button>
              )}
            </div>
          </div>

          <table className="tbl">
            <thead>
              <tr>
                <th style={{ width: 120 }}>时间段</th>
                <th>镜头实拍画面指示</th>
                <th>100% 对齐知识库的逐字口播稿</th>
                <th>供平台识别的屏幕大字字幕</th>
              </tr>
            </thead>
            <tbody>
              {videoSegments.map((seg, idx) => (
                <tr key={idx}>
                  <td>
                    <b>{seg.time_range}</b>
                    <div style={{ fontSize: 11, color: "var(--t3)" }}>{seg.stage}</div>
                  </td>
                  <td style={{ fontSize: 12 }}>{seg.visual_cue}</td>
                  <td style={{ fontSize: 12 }}>{seg.spoken_script}</td>
                  <td style={{ fontSize: 12, fontWeight: 600, color: "var(--brand)" }}>
                    {seg.screen_subtitle}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>

          {pinnedComment && (
            <div style={{ marginTop: 12, padding: 10, borderRadius: 8, background: "#f8fafc", border: "1px solid var(--line)" }}>
              <div style={{ fontSize: 12, fontWeight: 700, marginBottom: 4 }}>📌 附赠：可直接复制置顶的官方标准问答评论</div>
              <pre style={{ margin: 0, whiteSpace: "pre-wrap", fontSize: 12, fontFamily: "inherit" }}>{pinnedComment}</pre>
            </div>
          )}
        </div>
      )}

      {whiteboxChecks.length > 0 && (
        <div className="card">
          <div className="card-head">
            <div>
              <h2>🔍 4 维真实质检门禁（防瞎编 · 拦截红线 · 结构校验 · 跨平台查重）</h2>
              {similarityReport && (
                <p className="sub">
                  本稿与历史稿件最高重复率：<b>{similarityReport.max_similarity_pct}%</b>（红线 &lt; {similarityReport.threshold_pct}%）
                </p>
              )}
            </div>
            <span className={`tag ${whiteboxChecks.every((c) => c.passed) ? "ok" : "warn"}`}>
              {whiteboxChecks.filter((c) => c.passed).length} / {whiteboxChecks.length} 项通过
            </span>
          </div>
          <div className="grid2">
            {whiteboxChecks.map((c, idx) => (
              <div
                key={idx}
                style={{
                  padding: "8px 10px",
                  borderRadius: 8,
                  border: `1px solid ${c.passed ? "#bbf7d0" : "#fecaca"}`,
                  background: c.passed ? "#f0fdf4" : "#fef2f2",
                  fontSize: 12,
                }}
              >
                <div style={{ fontWeight: 700, marginBottom: 2 }}>
                  {c.passed ? "✅" : "⚠️"} {c.item}
                </div>
                <div style={{ color: "var(--t2)" }}>{c.detail}</div>
              </div>
            ))}
          </div>
        </div>
      )}

      {seoMeta && (
        <div className="card">
          <div className="card-head">
            <div>
              <h2>🧩 随文结构化网页标签与 Schema.org 数据卡片（自动绑定 @type: {seoMeta.schema_type}）</h2>
              <p className="sub">网页标题：{seoMeta.title}</p>
            </div>
            <div className="actions" style={{ gap: 8 }}>
              <button
                className="btn sm"
                onClick={() => {
                  void navigator.clipboard.writeText(`${seoMeta.meta_tags_html}\n\n${seoMeta.json_ld_script}`);
                  onNotify("已复制全套网页标签（Title/Meta/OG + Schema.org 数据块）！");
                }}
              >
                📋 一键复制全套代码
              </button>
              <button className="btn sm" onClick={() => setShowCode((v) => !v)}>
                {showCode ? "收起代码" : "展开查看代码"}
              </button>
            </div>
          </div>
          {showCode && (
            <pre className="pre-box" style={{ maxHeight: 220, overflowY: "auto", margin: 0 }}>
              {`${seoMeta.meta_tags_html}\n\n${seoMeta.json_ld_script}`}
            </pre>
          )}
        </div>
      )}
    </div>
  );
};
