import React, { useState } from "react";
import { rewriteLegacyArticleApi } from "../services/contentStudioApi";

interface Props {
  workspaceId: string;
  targetPlatform: string;
  accountRole: "official" | "observer";
  onCompleted: (res: Awaited<ReturnType<typeof rewriteLegacyArticleApi>>) => void;
  onNotify: (msg: string) => void;
}

export const LegacyArticleRewritePanel: React.FC<Props> = ({
  workspaceId,
  targetPlatform,
  accountRole,
  onCompleted,
  onNotify,
}) => {
  const [sourceUrl, setSourceUrl] = useState("");
  const [rawContent, setRawContent] = useState("");
  const [running, setRunning] = useState(false);
  const [steps, setSteps] = useState<Array<{ step: number; name: string; done: boolean; detail: string }>>([]);

  async function handleRewrite(e: React.FormEvent) {
    e.preventDefault();
    if (!sourceUrl.trim() && !rawContent.trim()) {
      onNotify("请粘贴已发过的官网/知乎旧文网址，或直接粘贴旧文正文！");
      return;
    }
    setRunning(true);
    try {
      const res = await rewriteLegacyArticleApi(workspaceId, {
        source_url: sourceUrl.trim() || undefined,
        raw_content: rawContent.trim() || undefined,
        target_platform: targetPlatform,
        account_role: accountRole,
      });
      setSteps(res.steps_applied || []);
      onCompleted(res);
      onNotify(`✅ 旧文章 4 步升级完成（共 ${res.word_count} 字），已自动保存至草稿箱！`);
    } catch (err) {
      onNotify(`旧文改写失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setRunning(false);
    }
  }

  return (
    <form onSubmit={(e) => void handleRewrite(e)} className="card" style={{ marginBottom: 16 }}>
      <div className="card-head">
        <div>
          <h2>♻️ 旧文章一键 4 步改写升级</h2>
          <p className="sub">
            粘贴已发过的官网或知乎旧文网址，自动抓回原文完成：① 开头补 80 字结论 ② 纯文字改原生表格 ③ 空洞词换真实参数与证书号 ④ 文末补 3~5 条独立问答
          </p>
        </div>
      </div>

      <div className="field">
        <label>旧文章网址（官网 / 知乎 / 公众号链接，选填）</label>
        <input
          className="input"
          placeholder="例如 https://www.example.com/news/123.html 或 https://zhuanlan.zhihu.com/p/..."
          value={sourceUrl}
          onChange={(e) => setSourceUrl(e.target.value)}
        />
      </div>

      <div className="field">
        <label>或直接粘贴旧文原文（如目标网页有登录墙，可直接粘贴原文兜底）</label>
        <textarea
          className="textarea"
          rows={4}
          placeholder="把旧文章正文粘贴到这里..."
          value={rawContent}
          onChange={(e) => setRawContent(e.target.value)}
        />
      </div>

      <div className="actions">
        <button className="btn primary" type="submit" disabled={running}>
          {running ? "正在抓取并执行 4 步升级..." : "⚡ 一键抓取并执行 4 步改写升级"}
        </button>
      </div>

      {steps.length > 0 && (
        <div className="grid2" style={{ marginTop: 12 }}>
          {steps.map((s) => (
            <div
              key={s.step}
              style={{
                padding: "8px 10px",
                borderRadius: 8,
                background: "#f0fdf4",
                border: "1px solid #bbf7d0",
                fontSize: 12,
              }}
            >
              <b>✅ 第 {s.step} 步：{s.name}</b>
              <div style={{ color: "var(--t2)", marginTop: 2 }}>{s.detail}</div>
            </div>
          ))}
        </div>
      )}
    </form>
  );
};
