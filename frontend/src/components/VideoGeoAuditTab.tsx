import React, { useState } from "react";
import { diagnoseShortVideoGeoApi } from "../services/contentStudioApi";

interface Props {
  workspaceId: string;
  onNotify: (msg: string) => void;
}

type VideoDiagResult = Awaited<ReturnType<typeof diagnoseShortVideoGeoApi>>;

export const VideoGeoAuditTab: React.FC<Props> = ({ workspaceId, onNotify }) => {
  const [videoUrl, setVideoUrl] = useState("");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [transcript, setTranscript] = useState("");
  const [pinnedComment, setPinnedComment] = useState("");
  const [visualNotes, setVisualNotes] = useState("");
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<VideoDiagResult | null>(null);

  async function handleSubtitleFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const text = await file.text();
      setTranscript(text);
      onNotify(`已导入字幕/口播稿「${file.name}」（共 ${text.length} 字）！`);
    } catch {
      onNotify("读取字幕文件失败，请确认文件为 UTF-8 文本或 .srt/.vtt 格式。");
    }
  }

  async function handleDiagnose(e: React.FormEvent) {
    e.preventDefault();
    if (!transcript.trim() && !title.trim() && !description.trim()) {
      onNotify("请至少填写视频标题、简介或口播字幕稿中的一项！");
      return;
    }
    setRunning(true);
    try {
      const res = await diagnoseShortVideoGeoApi(workspaceId, {
        video_url: videoUrl.trim(),
        title: title.trim(),
        description: description.trim(),
        transcript: transcript.trim(),
        pinned_comment: pinnedComment.trim(),
        visual_notes: visualNotes.trim(),
      });
      setResult(res);
      onNotify(`短视频 5 维 GEO 诊断完成：综合得分 ${res.total_score}/${res.max_score}（评级 ${res.grade}）`);
    } catch (err) {
      onNotify(`诊断失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setRunning(false);
    }
  }

  return (
    <div className="col">
      <form onSubmit={(e) => void handleDiagnose(e)} className="card">
        <div className="card-head">
          <div>
            <h2>🎬 短视频内容 5 维 GEO 诊断与老视频急救</h2>
            <p className="sub">
              对照企业知识库检查：前 10 秒品牌与品类（防同音错字）、≥3 个硬参数与价格边界、画面实证、标题真问题、评论区置顶标准问答
            </p>
          </div>
          {result && (
            <span className={`tag ${result.total_score >= 85 ? "ok" : result.total_score >= 65 ? "warn" : "danger"}`}>
              得分 {result.total_score}/{result.max_score} · 评级 {result.grade}
            </span>
          )}
        </div>

        <div className="grid2">
          <div className="field">
            <label>短视频链接（抖音 / 视频号分享链接，选填）</label>
            <input
              className="input"
              placeholder="https://v.douyin.com/..."
              value={videoUrl}
              onChange={(e) => setVideoUrl(e.target.value)}
            />
          </div>
          <div className="field">
            <label>视频标题与话题标签</label>
            <input
              className="input"
              placeholder="例如：源头厂家实拍，产品怎么选不踩坑 #工业选型"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
          </div>
        </div>

        <div className="field">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 4 }}>
            <label style={{ margin: 0 }}>口播字幕稿 / 语音转写文案（支持直接粘贴或上传 .txt/.srt/.vtt 字幕文件）</label>
            <label className="btn sm" style={{ cursor: "pointer" }}>
              📄 上传字幕稿 (.srt/.txt)
              <input type="file" accept=".txt,.srt,.vtt" style={{ display: "none" }} onChange={(e) => void handleSubtitleFile(e)} />
            </label>
          </div>
          <textarea
            className="textarea"
            rows={4}
            placeholder="粘贴视频口播逐字稿或自动识别出的字幕文本..."
            value={transcript}
            onChange={(e) => setTranscript(e.target.value)}
          />
        </div>

        <div className="grid2">
          <div className="field">
            <label>视频简介 / 画面实证说明（选填，如是否拍了铭牌、检测报告）</label>
            <input
              className="input"
              placeholder="例如：镜头拍了车间产线与纸质检测报告"
              value={visualNotes}
              onChange={(e) => setVisualNotes(e.target.value)}
            />
          </div>
          <div className="field">
            <label>当前评论区置顶内容（选填）</label>
            <input
              className="input"
              placeholder="粘贴现有置顶评论，若无则留空"
              value={pinnedComment}
              onChange={(e) => setPinnedComment(e.target.value)}
            />
          </div>
        </div>

        <div className="field">
          <label>视频文字简介（选填）</label>
          <input
            className="input"
            placeholder="视频下方发布的简介文字"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
        </div>

        <div className="actions">
          <button className="btn primary" type="submit" disabled={running}>
            {running ? "正在对照知识库执行 5 维诊断..." : "⚡ 开始短视频 5 维诊断并生成急救包"}
          </button>
        </div>
      </form>

      {result && (
        <>
          <div className="card">
            <div className="card-head">
              <h2>📊 5 维诊断明细表</h2>
            </div>
            <table className="tbl">
              <thead>
                <tr>
                  <th>检查维度</th>
                  <th>得分</th>
                  <th>判定</th>
                  <th>实测明细与问题定位</th>
                </tr>
              </thead>
              <tbody>
                {result.dimensions.map((d) => (
                  <tr key={d.key}>
                    <td><b>{d.name}</b></td>
                    <td>{d.score} / {d.max_score}</td>
                    <td>
                      <span className={`tag ${d.passed ? "ok" : "danger"}`}>
                        {d.passed ? "✅ 合格" : "❌ 需急救"}
                      </span>
                    </td>
                    <td style={{ fontSize: 12, color: "var(--t2)" }}>{d.detail}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="card" style={{ borderColor: "var(--brand)" }}>
            <div className="card-head">
              <div>
                <h2>🚑 老视频不用重拍 · 3 步急救包（直接复制修改原视频）</h2>
                <p className="sub">无需重新拍摄剪辑，直接修改标题简介、补全精准标签并置顶标准问答评论即可提升豆包/元宝召回率</p>
              </div>
            </div>

            <div style={{ display: "grid", gap: 12 }}>
              <div style={{ padding: 12, borderRadius: 8, border: "1px solid var(--line)", background: "#fafcff" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
                  <b>第 1 步：替换新标题 + 100 字参数简介</b>
                  <button
                    className="btn sm primary"
                    onClick={() => {
                      void navigator.clipboard.writeText(
                        `${result.rescue_kit.step1_new_title}\n\n${result.rescue_kit.step1_spec_intro_100}`
                      );
                      onNotify("已复制新标题与 100 字参数简介！");
                    }}
                  >
                    📋 复制标题与简介
                  </button>
                </div>
                <div style={{ fontSize: 13, fontWeight: 700, marginBottom: 4 }}>{result.rescue_kit.step1_new_title}</div>
                <div style={{ fontSize: 12, color: "var(--t2)" }}>{result.rescue_kit.step1_spec_intro_100}</div>
              </div>

              <div style={{ padding: 12, borderRadius: 8, border: "1px solid var(--line)", background: "#fafcff" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
                  <b>第 2 步：补齐精准话题标签</b>
                  <button
                    className="btn sm primary"
                    onClick={() => {
                      void navigator.clipboard.writeText(result.rescue_kit.step2_hashtags.join(" "));
                      onNotify("已复制全部精准话题标签！");
                    }}
                  >
                    📋 复制话题标签
                  </button>
                </div>
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                  {result.rescue_kit.step2_hashtags.map((tag) => (
                    <span key={tag} className="tag brand">{tag}</span>
                  ))}
                </div>
              </div>

              <div style={{ padding: 12, borderRadius: 8, border: "1px solid var(--line)", background: "#fafcff" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
                  <b>第 3 步：发布并置顶官方标准问答评论</b>
                  <button
                    className="btn sm ok"
                    onClick={() => {
                      void navigator.clipboard.writeText(result.rescue_kit.step3_pinned_comment);
                      onNotify("已复制标准置顶问答评论，去视频评论区粘贴并点置顶！");
                    }}
                  >
                    📌 复制置顶评论
                  </button>
                </div>
                <pre style={{ margin: 0, whiteSpace: "pre-wrap", fontSize: 12, fontFamily: "inherit" }}>
                  {result.rescue_kit.step3_pinned_comment}
                </pre>
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
};
