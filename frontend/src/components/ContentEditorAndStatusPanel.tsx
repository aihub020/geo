import React from "react";

interface Props {
  assetId: string | null;
  assetStatus: string;
  wordCount: number;
  hitBanned: string[];
  checkingCompliance: boolean;
  updatingStatus: boolean;
  complianceResult: { passed: boolean; blocked_reasons?: string[]; warnings?: string[] } | null;
  contentMd: string;
  contentHtml: string;
  onChangeContentMd: (val: string) => void;
  onComplianceCheck: () => void;
  onTransitionStatus: (st: "ready" | "published" | "draft") => void;
}

export const ContentEditorAndStatusPanel: React.FC<Props> = ({
  assetId,
  assetStatus,
  wordCount,
  hitBanned,
  checkingCompliance,
  updatingStatus,
  complianceResult,
  contentMd,
  contentHtml,
  onChangeContentMd,
  onComplianceCheck,
  onTransitionStatus,
}) => {
  return (
    <>
      {assetId && (
        <div className="card" style={{ marginBottom: 16 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
            <div>
              <b>🛡️ 稿件状态流转（{wordCount} 字）：</b>
              <span
                className={`tag ${
                  assetStatus === "published" || assetStatus === "ready"
                    ? "ok"
                    : assetStatus === "compliance_failed"
                    ? "danger"
                    : "neutral"
                }`}
                style={{ marginLeft: 8 }}
              >
                {assetStatus === "ready"
                  ? "待发布"
                  : assetStatus === "published"
                  ? "已发布"
                  : assetStatus === "compliance_failed"
                  ? "待审核/拦截"
                  : "草稿箱"}
              </span>
              {hitBanned.length > 0 && (
                <span className="tag danger" style={{ marginLeft: 8 }}>
                  含违禁词：{hitBanned.join("、")}
                </span>
              )}
            </div>
            <div className="actions" style={{ gap: 8 }}>
              <button className="btn sm primary" disabled={checkingCompliance} onClick={onComplianceCheck}>
                {checkingCompliance ? "复检中..." : "🛡️ 保存并复检"}
              </button>
              <button className="btn sm" disabled={updatingStatus} onClick={() => onTransitionStatus("ready")}>
                标为待发布
              </button>
              <button className="btn sm ok" disabled={updatingStatus} onClick={() => onTransitionStatus("published")}>
                标为已发布
              </button>
            </div>
          </div>
          {complianceResult && !complianceResult.passed && (
            <div className="notice danger" style={{ marginTop: 8, marginBottom: 0 }}>
              <b>拦截原因：</b>
              {(complianceResult.blocked_reasons || []).join("；")}
            </div>
          )}
        </div>
      )}

      <div className="compare-2">
        <div className="card">
          <div className="card-head">
            <h2>左侧：成品源码编辑区</h2>
          </div>
          <textarea
            className="textarea"
            style={{ minHeight: 400 }}
            placeholder="生成或从草稿箱打开稿件后在此编辑..."
            value={contentMd}
            onChange={(e) => onChangeContentMd(e.target.value)}
          />
        </div>
        <div className="card">
          <div className="card-head">
            <h2>右侧：实时富文本排版效果预览</h2>
          </div>
          {contentHtml ? (
            <div
              style={{
                maxHeight: 420,
                overflowY: "auto",
                padding: 14,
                border: "1px solid var(--line)",
                borderRadius: 8,
                background: "#fff",
              }}
              dangerouslySetInnerHTML={{ __html: contentHtml }}
            />
          ) : (
            <div className="notice info">
              生成稿件或从草稿箱打开历史稿件后，此处实时渲染表格与排版预览。
            </div>
          )}
        </div>
      </div>
    </>
  );
};
