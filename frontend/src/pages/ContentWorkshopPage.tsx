import React, { useEffect, useState } from "react";
import { AccountPerspectiveBar } from "../components/AccountPerspectiveBar";
import { AssetDraftDrawer } from "../components/AssetDraftDrawer";
import { ContentEditorAndStatusPanel } from "../components/ContentEditorAndStatusPanel";
import { ContentStructuredMetaPanel } from "../components/ContentStructuredMetaPanel";
import { LegacyArticleRewritePanel } from "../components/LegacyArticleRewritePanel";
import { API_ENDPOINTS } from "../config/apiConfig";
import { requestApiJson } from "../services/apiClient";
import {
  type AccountMatrixItem,
  type AssetListSummaryItem,
  PLATFORM_TABS,
  type SeoMetaContract,
  type SimilarityReport,
  type VideoScriptSegment,
  type WhiteboxCheckItem,
  compilePlatformAssetV5,
  fetchAccountMatrixApi,
  fetchWorkspaceAssetDetail,
  fetchWorkspaceAssetsList,
  generateVideoThreeColScriptApi,
} from "../services/contentStudioApi";
import { copyRichHtmlToClipboard, fetchAdminOverview } from "../services/workbenchApi";
import type { SharedPageProps } from "./types";

export const ContentWorkshopPage: React.FC<
  SharedPageProps & { initialTopic?: string; initialWeakness?: string; initialMode?: "compose" | "rewrite" | "video3col" }
> = ({ workspace, diagnosis, initialTopic, initialWeakness, initialMode, onNotify }) => {
  const [workshopMode, setWorkshopMode] = useState<"compose" | "rewrite" | "video3col">(initialMode || "compose");
  const [activePlat, setActivePlat] = useState("wechat_mp");
  const [topic, setTopic] = useState(
    initialTopic || `${diagnosis?.core_products?.[0] || workspace.name} 源头厂家选型与核心参数对比`
  );
  const [weakness, setWeakness] = useState(initialWeakness || "");
  const [accountRole, setAccountRole] = useState<"official" | "observer">("official");
  const [observerPersona, setObserverPersona] = useState<"tech_engineer" | "procurement_advisor">("tech_engineer");
  const [accountMatrix, setAccountMatrix] = useState<AccountMatrixItem[]>([]);
  const [selectedAccountId, setSelectedAccountId] = useState<string>("");
  const [warmupPureDry, setWarmupPureDry] = useState(false);

  const [generating, setGenerating] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");
  const [title, setTitle] = useState("");
  const [contentMd, setContentMd] = useState("");
  const [contentHtml, setContentHtml] = useState("");
  const [wordCount, setWordCount] = useState(0);
  const [strategyTip, setStrategyTip] = useState<string>(PLATFORM_TABS[1].tip);
  const [bannedWords, setBannedWords] = useState<string[]>([]);
  const [factsList, setFactsList] = useState<Array<{ id: string; subject: string; attribute: string; raw_value: string }>>([]);
  const [selectedFactIds, setSelectedFactIds] = useState<string[]>([]);
  const [promptsMap, setPromptsMap] = useState<Record<string, { effective_prompt: string; default_prompt: string; is_customized: boolean }>>({});
  const [showPromptDrawer, setShowPromptDrawer] = useState(false);
  const [draftPrompt, setDraftPrompt] = useState("");
  const [savingPrompt, setSavingPrompt] = useState(false);

  const [assetId, setAssetId] = useState<string | null>(null);
  const [assetStatus, setAssetStatus] = useState<string>("draft");
  const [seoMeta, setSeoMeta] = useState<SeoMetaContract | null>(null);
  const [whiteboxChecks, setWhiteboxChecks] = useState<WhiteboxCheckItem[]>([]);
  const [similarityReport, setSimilarityReport] = useState<SimilarityReport | null>(null);
  const [videoSegments, setVideoSegments] = useState<VideoScriptSegment[]>([]);
  const [pinnedComment, setPinnedComment] = useState("");
  const [complianceResult, setComplianceResult] = useState<{ passed: boolean; blocked_reasons?: string[]; warnings?: string[] } | null>(null);
  const [checkingCompliance, setCheckingCompliance] = useState(false);
  const [updatingStatus, setUpdatingStatus] = useState(false);

  const [showDraftBox, setShowDraftBox] = useState(false);
  const [draftAssets, setDraftAssets] = useState<AssetListSummaryItem[]>([]);
  const [loadingDrafts, setLoadingDrafts] = useState(false);

  async function refreshDraftBox() {
    setLoadingDrafts(true);
    try {
      const res = await fetchWorkspaceAssetsList(workspace.id);
      setDraftAssets(res.assets || []);
    } catch {
      // ignore
    } finally {
      setLoadingDrafts(false);
    }
  }

  useEffect(() => {
    if (initialTopic) setTopic(initialTopic);
    if (initialWeakness) { setWeakness(initialWeakness); setActivePlat("competitor_beat"); }
    if (initialMode) setWorkshopMode(initialMode);
  }, [initialTopic, initialWeakness, initialMode]);

  useEffect(() => {
    void refreshDraftBox();
    void fetchAccountMatrixApi(workspace.id).then((list) => {
      setAccountMatrix(list || []);
      if (list?.length) setSelectedAccountId(list[0].id);
    }).catch(() => {});
    void fetchAdminOverview().then((res) => setBannedWords(res.banned_words || [])).catch(() => {});
    void requestApiJson<Array<{ id: string; subject: string; attribute: string; raw_value: string; status: string }>>(API_ENDPOINTS.workspaceFacts(workspace.id)).then((list) => {
      const verified = (list || []).filter((f) => f.status === "verified" || f.status === "client_signed");
      setFactsList(verified);
      setSelectedFactIds(verified.slice(0, 6).map((f) => f.id));
    }).catch(() => {});
    void requestApiJson<Array<{ platform_key: string; effective_prompt: string; default_prompt: string; is_customized: boolean }>>(API_ENDPOINTS.workspacePlatformPrompts(workspace.id)).then((list) => {
      const map: Record<string, { effective_prompt: string; default_prompt: string; is_customized: boolean }> = {};
      for (const item of list || []) map[item.platform_key] = item;
      setPromptsMap(map);
      if (map[activePlat]) setDraftPrompt(map[activePlat].effective_prompt);
    }).catch(() => {});
  }, [workspace.id]);

  useEffect(() => {
    if (promptsMap[activePlat]) setDraftPrompt(promptsMap[activePlat].effective_prompt);
  }, [activePlat, promptsMap]);

  const currentTabMeta = PLATFORM_TABS.find((p) => p.key === activePlat) || PLATFORM_TABS[0];
  const hitBanned = bannedWords.filter((w) => w && contentMd.includes(w));

  async function handleOpenDraft(id: string) {
    try {
      const detail = await fetchWorkspaceAssetDetail(workspace.id, id);
      const rep = (detail.compliance_report || {}) as Record<string, unknown>;
      setAssetId(detail.id);
      setTitle(detail.title);
      setAssetStatus(detail.status);
      const md = String(rep.content_markdown || detail.content || "");
      setContentMd(md);
      setContentHtml(String(rep.content_html || ""));
      setWordCount(md.length);
      setSeoMeta((rep.seo_meta as SeoMetaContract) || null);
      setWhiteboxChecks((rep.whitebox_checks as WhiteboxCheckItem[]) || []);
      setSimilarityReport((rep.similarity_report as SimilarityReport) || null);
      setVideoSegments((rep.video_script_rows as VideoScriptSegment[]) || []);
      setPinnedComment(String(rep.pinned_comment || ""));
      setShowDraftBox(false);
      onNotify(`已从草稿箱打开「${detail.title}」，可继续编辑与复检！`);
    } catch (err) {
      onNotify(`打开历史稿件失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleSavePrompt(reset = false) {
    setSavingPrompt(true);
    try {
      const res = await requestApiJson<{ platform_key: string; effective_prompt: string; default_prompt: string; is_customized: boolean }>(
        API_ENDPOINTS.workspacePlatformPromptItem(workspace.id, activePlat),
        { method: "PUT", body: JSON.stringify({ custom_prompt: draftPrompt, reset }) }
      );
      setPromptsMap((prev) => ({ ...prev, [activePlat]: res }));
      setDraftPrompt(res.effective_prompt);
      onNotify(reset ? "已恢复该平台默认写作 Prompt！" : "已保存本厂自定义 Prompt！");
    } catch (err) {
      onNotify(`保存 Prompt 失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setSavingPrompt(false);
    }
  }

  async function handleGenerate() {
    if (!topic.trim()) return;
    setGenerating(true);
    setErrorMsg("");
    try {
      if (workshopMode === "video3col") {
        const res = await generateVideoThreeColScriptApi(workspace.id, {
          topic_focus: topic.trim(),
          competitor_weakness: weakness.trim() || undefined,
          fact_card_ids: selectedFactIds.length > 0 ? selectedFactIds : undefined,
          account_id: selectedAccountId || undefined,
          account_role: accountRole,
        });
        setTitle(res.title);
        setContentMd(res.content_markdown);
        setContentHtml(res.content_html);
        setWordCount(res.word_count);
        setAssetId(res.asset_id);
        setAssetStatus(res.asset?.status || "ready");
        setVideoSegments(res.segments || []);
        setPinnedComment(res.pinned_comment || "");
        setSeoMeta(null);
        setWhiteboxChecks([]);
        setSimilarityReport(null);
        await refreshDraftBox();
        onNotify("✅ 已生成 30–60 秒短视频三分栏实拍脚本表与置顶标准评论，并存入草稿箱！");
        return;
      }

      const res = await compilePlatformAssetV5(workspace.id, {
        platform_key: activePlat,
        topic: topic.trim(),
        competitor_weakness: weakness.trim() || undefined,
        fact_card_ids: selectedFactIds.length > 0 ? selectedFactIds : undefined,
        custom_notes: draftPrompt.trim() || undefined,
        account_role: accountRole,
        account_id: selectedAccountId || undefined,
        observer_persona: accountRole === "observer" ? observerPersona : "official_brand",
        warmup_pure_dry: warmupPureDry,
      });
      setTitle(res.title || topic);
      setContentMd(res.content_markdown || "");
      setContentHtml(res.content_html || "");
      setWordCount(res.word_count || (res.content_markdown || "").length);
      setAssetId(res.asset_id || res.asset?.id || null);
      setAssetStatus(res.asset?.status || "draft");
      setSeoMeta(res.seo_meta || null);
      setWhiteboxChecks(res.whitebox_checks || []);
      setSimilarityReport(res.similarity_report || null);
      setVideoSegments([]);
      setPinnedComment("");
      setComplianceResult(null);
      await refreshDraftBox();
      onNotify(
        `✅ 已完成「${res.platform_name || currentTabMeta.label}」编译与 4 维质检（${res.word_count || 0} 字），已存入草稿箱！`
      );
    } catch (err) {
      setErrorMsg(`内容生成失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setGenerating(false);
    }
  }

  async function handleComplianceCheck() {
    if (!assetId) return;
    setCheckingCompliance(true);
    try {
      const res = await requestApiJson<{
        status: string;
        compliance_report?: { passed?: boolean; blocked_reasons?: string[]; warnings?: string[] };
      }>(API_ENDPOINTS.assetComplianceCheck(assetId), {
        method: "POST",
        body: JSON.stringify({
          workspace_id: workspace.id,
          updated_content: contentMd,
          fact_card_ids: selectedFactIds.length > 0 ? selectedFactIds : undefined,
        }),
      });
      setAssetStatus(res.status || "draft");
      const rep = res.compliance_report || {};
      setComplianceResult({
        passed: Boolean(rep.passed),
        blocked_reasons: rep.blocked_reasons || [],
        warnings: rep.warnings || [],
      });
      await refreshDraftBox();
      onNotify(rep.passed ? "✅ 后端合规复检通过，已流转为「待发布」！" : "⚠️ 合规闸门拦截，请按提示修改！");
    } catch (err) {
      onNotify(`合规复检失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setCheckingCompliance(false);
    }
  }

  async function handleTransitionStatus(targetStatus: "ready" | "published" | "draft") {
    if (!assetId) return;
    setUpdatingStatus(true);
    try {
      const res = await requestApiJson<{ status: string }>(
        API_ENDPOINTS.workspaceAssetStatus(workspace.id, assetId),
        { method: "PATCH", body: JSON.stringify({ status: targetStatus }) }
      );
      setAssetStatus(res.status || targetStatus);
      await refreshDraftBox();
      onNotify(`稿件状态已流转为：${targetStatus === "ready" ? "待发布" : targetStatus === "published" ? "已发布" : "草稿箱"}`);
    } catch (err) {
      onNotify(`状态流转被拦截：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setUpdatingStatus(false);
    }
  }

  async function handleSendToLedger() {
    if (!title && !topic) return;
    try {
      await requestApiJson(API_ENDPOINTS.workspaceActionLogs(workspace.id), {
        method: "POST",
        body: JSON.stringify({
          action_type: "l2_article_publish",
          published_url: "",
          platform: currentTabMeta.key,
          asset_id: assetId || undefined,
        }),
      });
      onNotify("✅ 已生成待发布工单并送入「9. 官网引导代码与发布记录 → 待发布任务清单」！可官网直发或用浏览器插件一键填表发布。");
    } catch (err) {
      onNotify(`送入待发布清单失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  return (
    <div className="fade-in">
      <div className="eyebrow">AI 内容与视频脚本创作 · 草稿箱持久化 · 双视角隔离 · 4 维质检</div>
      <div className="page-head">
        <div>
          <h1>✍️ 8. AI 内容与视频脚本创作</h1>
          <p className="lede">
            支持官方号 / 行业观察号双视角写稿、旧文章 4 步升级、30–60 秒短视频三分栏实拍脚本，随文输出网页标签与结构化数据块。
          </p>
        </div>
        <div className="actions">
          <button className="btn primary" onClick={() => setShowDraftBox((v) => !v)}>
            📂 {showDraftBox ? "收起草稿箱" : `历史草稿箱 (${draftAssets.length})`}
          </button>
          <button className="btn" onClick={() => setShowPromptDrawer((v) => !v)}>
            {showPromptDrawer ? "收起 Prompt" : "🛠️ 微调 Prompt"}
          </button>
        </div>
      </div>

      <AssetDraftDrawer
        open={showDraftBox}
        assets={draftAssets}
        activeAssetId={assetId}
        loading={loadingDrafts}
        onClose={() => setShowDraftBox(false)}
        onRefresh={() => void refreshDraftBox()}
        onSelectAsset={(id) => void handleOpenDraft(id)}
      />

      <AccountPerspectiveBar
        accountRole={accountRole}
        observerPersona={observerPersona}
        accountMatrix={accountMatrix}
        selectedAccountId={selectedAccountId}
        warmupPureDry={warmupPureDry}
        onChangeRole={setAccountRole}
        onChangePersona={setObserverPersona}
        onSelectAccount={setSelectedAccountId}
        onToggleWarmupPureDry={setWarmupPureDry}
      />

      {/* 3 大创作模式切换 */}
      <div className="tabs" style={{ marginBottom: 14 }}>
        <button className={workshopMode === "compose" ? "active" : ""} onClick={() => setWorkshopMode("compose")}>
          ✍️ 新写多平台结构化稿件
        </button>
        <button className={workshopMode === "rewrite" ? "active" : ""} onClick={() => setWorkshopMode("rewrite")}>
          ♻️ 旧文章一键 4 步改写升级
        </button>
        <button className={workshopMode === "video3col" ? "active" : ""} onClick={() => setWorkshopMode("video3col")}>
          🎬 短视频三分栏实拍脚本（豆包抖音 & 元宝视频号）
        </button>
      </div>

      {showPromptDrawer && (
        <div className="card" style={{ marginBottom: 16 }}>
          <div className="card-head">
            <h2>🛠️ {currentTabMeta.label} · 写作提示词微调</h2>
          </div>
          <textarea className="textarea" rows={3} value={draftPrompt} onChange={(e) => setDraftPrompt(e.target.value)} />
          <div className="actions" style={{ marginTop: 8 }}>
            <button className="btn sm primary" disabled={savingPrompt} onClick={() => void handleSavePrompt(false)}>保存为默认</button>
            <button className="btn sm" disabled={savingPrompt} onClick={() => void handleSavePrompt(true)}>恢复系统默认</button>
          </div>
        </div>
      )}

      {workshopMode === "rewrite" ? (
        <LegacyArticleRewritePanel
          workspaceId={workspace.id}
          targetPlatform={activePlat}
          accountRole={accountRole}
          onNotify={onNotify}
          onCompleted={(res) => {
            setTitle(res.title);
            setContentMd(res.content_markdown);
            setContentHtml(res.content_html);
            setWordCount(res.word_count);
            setAssetId(res.asset_id);
            setAssetStatus(res.asset?.status || "ready");
            setSeoMeta(res.seo_meta);
            setWhiteboxChecks(res.whitebox_checks);
            setSimilarityReport(res.similarity_report);
            setVideoSegments([]);
            setPinnedComment("");
            void refreshDraftBox();
          }}
        />
      ) : (
        <div className="card" style={{ marginBottom: 16 }}>
          <div className="grid2">
            <div className="field">
              <label>{workshopMode === "video3col" ? "短视频实拍主题 / 客户痛点" : "目标采购词 / 文章主攻主题"}</label>
              <input className="input" value={topic} onChange={(e) => setTopic(e.target.value)} />
            </div>
            <div className="field">
              <label>真实同行证据缺口 / 需澄清错参（选填）</label>
              <input className="input" value={weakness} onChange={(e) => setWeakness(e.target.value)} />
            </div>
          </div>

          {factsList.length > 0 && (
            <div style={{ marginBottom: 12 }}>
              <div style={{ fontSize: 12, fontWeight: 700, color: "var(--t2)", marginBottom: 6 }}>
                勾选注入的已核验参数卡（已选 {selectedFactIds.length} / {factsList.length} 条）：
              </div>
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap", maxHeight: 96, overflowY: "auto" }}>
                {factsList.slice(0, 18).map((f) => {
                  const checked = selectedFactIds.includes(f.id);
                  return (
                    <button
                      key={f.id}
                      type="button"
                      className={`tag ${checked ? "brand" : "neutral"}`}
                      style={{ cursor: "pointer" }}
                      onClick={() =>
                        setSelectedFactIds((prev) =>
                          prev.includes(f.id) ? prev.filter((id) => id !== f.id) : [...prev, f.id]
                        )
                      }
                    >
                      {checked ? "☑" : "☐"} {f.subject} · {f.attribute}: {f.raw_value.slice(0, 18)}
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {workshopMode === "compose" && (
            <>
              <div className="tabs" style={{ marginBottom: 10 }}>
                {PLATFORM_TABS.map((p) => (
                  <button
                    key={p.key}
                    className={activePlat === p.key ? "active" : ""}
                    onClick={() => {
                      setActivePlat(p.key);
                      setStrategyTip(p.tip);
                    }}
                  >
                    {p.label}
                  </button>
                ))}
              </div>
              <div className="notice info" style={{ marginBottom: 12 }}>💡 {strategyTip}</div>
            </>
          )}

          {errorMsg && <div className="notice danger">{errorMsg}</div>}

          <div className="actions">
            <button className="btn primary" disabled={generating} onClick={() => void handleGenerate()}>
              {generating
                ? "正在生成与执行 4 维质检..."
                : workshopMode === "video3col"
                ? "🎬 一键生成三分栏实拍脚本表 + 置顶评论"
                : "⚡ 生成结构化成品稿（含网页标签与 4 维质检）"}
            </button>
            {contentHtml && (
              <button
                className="btn ok"
                onClick={async () => {
                  const ok = await copyRichHtmlToClipboard(contentHtml, contentMd);
                  onNotify(ok ? "✅ 已复制带排版样式的富文本！" : "复制失败");
                }}
              >
                📋 一键带样式直贴公众号
              </button>
            )}
            {contentMd && (
              <>
                <button className="btn" onClick={() => { void navigator.clipboard.writeText(contentMd); onNotify("已复制 Markdown 全文！"); }}>
                  复制纯文本
                </button>
                <button className="btn" onClick={() => void handleSendToLedger()}>📤 送入待发布清单</button>
              </>
            )}
          </div>
        </div>
      )}

      <ContentStructuredMetaPanel
        seoMeta={seoMeta}
        whiteboxChecks={whiteboxChecks}
        similarityReport={similarityReport}
        videoSegments={videoSegments}
        pinnedComment={pinnedComment}
        onNotify={onNotify}
      />

      <ContentEditorAndStatusPanel
        assetId={assetId}
        assetStatus={assetStatus}
        wordCount={wordCount}
        hitBanned={hitBanned}
        checkingCompliance={checkingCompliance}
        updatingStatus={updatingStatus}
        complianceResult={complianceResult}
        contentMd={contentMd}
        contentHtml={contentHtml}
        onChangeContentMd={setContentMd}
        onComplianceCheck={() => void handleComplianceCheck()}
        onTransitionStatus={(st) => void handleTransitionStatus(st)}
      />
    </div>
  );
};
