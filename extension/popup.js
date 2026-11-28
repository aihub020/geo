const STORAGE_KEYS = ["apiBase", "workspaceId", "platform", "captureMode", "capturePurpose"];

function isSocialOrB2bUrl(url) {
  const lower = (url || "").toLowerCase();
  return (
    lower.includes("xiaohongshu.com") ||
    lower.includes("douyin.com") ||
    lower.includes("mp.weixin.qq.com") ||
    lower.includes("zhihu.com") ||
    lower.includes("1688.com")
  );
}

function syncModeUi() {
  const mode = document.getElementById("captureMode")?.value || "ai_answer";
  const wrap = document.getElementById("socialPurposeWrap");
  if (wrap) wrap.style.display = mode === "social_b2b" ? "block" : "none";
}

function setStatus(msg, isError = false) {
  const el = document.getElementById("status");
  el.textContent = msg;
  el.style.color = isError ? "#f53f3f" : "#00b42a";
}

function updateCounts() {
  const ans = (document.getElementById("answerText").value || "").trim();
  const cites = (document.getElementById("citationsText").value || "")
    .split(/\r?\n/)
    .map((s) => s.trim())
    .filter(Boolean);
  document.getElementById("answerCount").textContent = ans ? `（共 ${ans.length} 字）` : "";
  document.getElementById("citeCount").textContent = cites.length ? `（共 ${cites.length} 条）` : "";
}

function pickAdapterFile(url) {
  const lower = (url || "").toLowerCase();
  if (lower.includes("doubao.com")) return "adapters/doubao.js";
  if (lower.includes("deepseek.com")) return "adapters/deepseek.js";
  if (lower.includes("yuanbao.tencent.com")) return "adapters/yuanbao.js";
  return "adapters/qianwen.js";
}

function guessPlatformFromUrl(url) {
  const lower = (url || "").toLowerCase();
  if (lower.includes("doubao.com")) return "doubao_web";
  if (lower.includes("deepseek.com")) return "deepseek_web";
  if (lower.includes("yuanbao.tencent.com")) return "yuanbao_web";
  if (lower.includes("tongyi") || lower.includes("qianwen")) return "qianwen_web";
  return "";
}

async function getConfig() {
  const stored = await chrome.storage.local.get(STORAGE_KEYS);
  const apiBaseEl = document.getElementById("apiBase");
  const wsSelect = document.getElementById("workspaceSelect");
  const platEl = document.getElementById("platform");
  return {
    apiBase: (apiBaseEl?.value || stored.apiBase || "http://localhost:8000").trim().replace(/\/+$/, ""),
    workspaceId: (wsSelect?.value || stored.workspaceId || "").trim(),
    platform: (platEl?.value || stored.platform || "deepseek_web").trim(),
  };
}

async function saveConfig(partial = {}) {
  const current = await getConfig();
  const merged = { ...current, ...partial };
  await chrome.storage.local.set(merged);
  return merged;
}

async function loadWorkspaces() {
  const cfg = await getConfig();
  const wsSelect = document.getElementById("workspaceSelect");
  try {
    const resp = await fetch(`${cfg.apiBase}/api/v1/workspaces`);
    const json = await resp.json();
    if (!resp.ok || json.code !== 0) {
      throw new Error(json.message || `HTTP ${resp.status}`);
    }
    const list = json.data || [];
    wsSelect.innerHTML = "";
    if (list.length === 0) {
      wsSelect.innerHTML = `<option value="">工作台暂无企业，请先新建企业</option>`;
      setStatus("本地工作台暂无客户企业，请先在网页新建企业", true);
      return;
    }
    list.forEach((ws) => {
      const opt = document.createElement("option");
      opt.value = ws.id;
      opt.textContent = ws.name;
      wsSelect.appendChild(opt);
    });
    const targetId = list.some((w) => w.id === cfg.workspaceId) ? cfg.workspaceId : list[0].id;
    wsSelect.value = targetId;
    await saveConfig({ workspaceId: targetId });
    setStatus(`已连接本地工作台（共 ${list.length} 家企业），点击「1. 提取当前页完整回答」即可开始。`);
  } catch (err) {
    wsSelect.innerHTML = `<option value="">未连接本地后端 (localhost:8000)</option>`;
    setStatus(`无法连接本地工作台：${err.message || err}（请先启动 dev_start.ps1）`, true);
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  const stored = await chrome.storage.local.get(STORAGE_KEYS);
  if (stored.apiBase) document.getElementById("apiBase").value = stored.apiBase;

  // 自动识别当前激活标签页所属平台与采集模式
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    const tabUrl = tab?.url || "";
    if (isSocialOrB2bUrl(tabUrl)) {
      document.getElementById("captureMode").value = "social_b2b";
    } else {
      document.getElementById("captureMode").value = "ai_answer";
      const guessed = guessPlatformFromUrl(tabUrl);
      if (guessed) {
        document.getElementById("platform").value = guessed;
      } else if (stored.platform) {
        document.getElementById("platform").value = stored.platform;
      }
    }
    if (stored.capturePurpose) {
      document.getElementById("capturePurpose").value = stored.capturePurpose;
    }
    syncModeUi();
  } catch {
    // ignore
  }

  await loadWorkspaces();

  document.getElementById("captureMode").addEventListener("change", (e) => {
    syncModeUi();
    void saveConfig({ captureMode: e.target.value });
  });
  document.getElementById("capturePurpose").addEventListener("change", (e) => {
    void saveConfig({ capturePurpose: e.target.value });
  });

  document.getElementById("btnRefreshWs").addEventListener("click", () => void loadWorkspaces());
  document.getElementById("workspaceSelect").addEventListener("change", (e) => {
    void saveConfig({ workspaceId: e.target.value });
  });
  document.getElementById("platform").addEventListener("change", (e) => {
    void saveConfig({ platform: e.target.value });
  });
  document.getElementById("apiBase").addEventListener("change", (e) => {
    void saveConfig({ apiBase: e.target.value.trim() });
  });
  document.getElementById("answerText").addEventListener("input", updateCounts);
  document.getElementById("citationsText").addEventListener("input", updateCounts);

  document.getElementById("btnExtract").addEventListener("click", async () => {
    try {
      const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
      if (!tab?.id) {
        setStatus("未找到当前激活标签页", true);
        return;
      }
      const mode = document.getElementById("captureMode")?.value || "ai_answer";
      if (mode === "social_b2b") {
        await chrome.scripting.executeScript({
          target: { tabId: tab.id },
          files: ["adapters/social_b2b.js"],
        });
        const [{ result }] = await chrome.scripting.executeScript({
          target: { tabId: tab.id },
          func: () => (typeof window.__GEO_SOCIAL_ADAPTER__ === "function" ? window.__GEO_SOCIAL_ADAPTER__() : null),
        });
        if (!result || !result.body_text) {
          setStatus("未提取到页面正文，请先划选正文后再点提取", true);
          return;
        }
        document.getElementById("questionText").value = result.title || "";
        document.getElementById("answerText").value = result.body_text || "";
        document.getElementById("citationsText").value = result.page_url || tab.url || "";
        document.getElementById("followupsText").value = (result.pain_points || []).join("\n");
        window.__LAST_SOCIAL_META__ = { platform: result.platform, author: result.author || "" };
        updateCounts();
        setStatus(
          `✅ 自媒体/B2B 吸取成功（${result.platform}）：正文 ${result.body_text.length} 字，评论痛点 ${(result.pain_points || []).length} 条！`
        );
        return;
      }

      const adapterFile = pickAdapterFile(tab.url || "");
      await chrome.scripting.executeScript({
        target: { tabId: tab.id },
        files: [adapterFile],
      });
      const [{ result }] = await chrome.scripting.executeScript({
        target: { tabId: tab.id },
        func: () => (typeof window.__GEO_ADAPTER__ === "function" ? window.__GEO_ADAPTER__() : null),
      });

      if (!result || !result.answer_text) {
        setStatus("未自动识别到正文，请先用鼠标划选 AI 回答全文后再点「1. 提取」", true);
        return;
      }

      if (result.platform) document.getElementById("platform").value = result.platform;
      if (result.question_text) document.getElementById("questionText").value = result.question_text;
      document.getElementById("answerText").value = result.answer_text || "";
      document.getElementById("citationsText").value = (result.citations || [])
        .map((c) => c.url)
        .join("\n");
      document.getElementById("followupsText").value = (result.followup_questions || []).join("\n");
      updateCounts();
      await saveConfig();
      setStatus(
        `✅ 提取成功：正文 ${result.answer_text.length} 字，引用链接 ${(result.citations || []).length} 条！点「2. 截屏并一键入库」即可保存。`
      );
    } catch (err) {
      setStatus(`提取异常（可手动复制粘贴到下方框中）：${err.message || err}`, true);
    }
  });

  document.getElementById("btnSubmit").addEventListener("click", async () => {
    try {
      const cfg = await saveConfig();
      const answerText = document.getElementById("answerText").value.trim();
      const questionText = document.getElementById("questionText").value.trim();

      if (!cfg.workspaceId) {
        setStatus("请先在上方下拉框选择要入库的客户企业", true);
        return;
      }
      if (!answerText) {
        setStatus("回答正文为空，请先点「1. 提取当前页完整回答」", true);
        return;
      }

      const mode = document.getElementById("captureMode")?.value || "ai_answer";
      if (mode === "social_b2b") {
        setStatus("正在将自媒体/B2B 页面吸取内容同步至工作台...");
        const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
        const purpose = document.getElementById("capturePurpose")?.value || "self_evidence";
        const meta = window.__LAST_SOCIAL_META__ || {};
        const painPoints = document
          .getElementById("followupsText")
          .value.split(/\r?\n/)
          .map((line) => line.trim())
          .filter(Boolean);
        const resp = await fetch(`${cfg.apiBase}/api/v1/calibration/page-capture`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            workspace_id: cfg.workspaceId,
            platform: meta.platform || "web_page",
            purpose,
            page_url: tab?.url || "",
            title: questionText || tab?.title || "",
            author: meta.author || "",
            body_text: answerText,
            pain_points: painPoints,
          }),
        });
        const json = await resp.json();
        if (!resp.ok || json.code !== 0) {
          setStatus(`吸取入库失败：${json.message || resp.status}`, true);
          return;
        }
        setStatus(`🎉 已成功同步到工作台！用途：${purpose}，新增痛点词 ${json.data?.pain_points_created || 0} 条。`);
        return;
      }

      setStatus("正在截屏并一键上报至工作台...");
      const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
      let screenshotB64 = null;
      try {
        screenshotB64 = await chrome.tabs.captureVisibleTab(null, { format: "png" });
      } catch {
        screenshotB64 = null;
      }

      const citations = document
        .getElementById("citationsText")
        .value.split(/\r?\n/)
        .map((line) => line.trim())
        .filter(Boolean)
        .map((url) => ({ title: "", url }));

      const followups = document
        .getElementById("followupsText")
        .value.split(/\r?\n/)
        .map((line) => line.trim())
        .filter(Boolean);

      const resp = await fetch(`${cfg.apiBase}/api/v1/calibration/quick-capture`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          workspace_id: cfg.workspaceId,
          platform: cfg.platform || "deepseek_web",
          question_text: questionText || "网页真机实测提问",
          captured_at: new Date().toISOString(),
          page_url: tab?.url || "",
          answer_text: answerText,
          citations,
          followup_questions: followups,
          screenshot_base64: screenshotB64,
        }),
      });
      const json = await resp.json();
      if (!resp.ok || json.code !== 0) {
        setStatus(`上报失败：${json.message || resp.status}`, true);
        return;
      }
      const d = json.data;
      setStatus(
        `🎉 已一键入库并完成自动判定！共保存 ${d.citation_count || 0} 条引用网址，可在工作台「03 商机词库 & AI 监测排雷」立即查看原文！`
      );
    } catch (err) {
      setStatus(`上报网络错误：${err.message || err}`, true);
    }
  });
});
