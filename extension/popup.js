const STORAGE_KEYS = [
  "apiBase",
  "workspaceId",
  "runId",
  "questionId",
  "platform",
];

function setStatus(msg, isError = false) {
  const el = document.getElementById("status");
  el.textContent = msg;
  el.style.color = isError ? "#f53f3f" : "#00b42a";
}

function pickAdapterFile(url) {
  const lower = (url || "").toLowerCase();
  if (lower.includes("doubao.com")) return "adapters/doubao.js";
  if (lower.includes("deepseek.com")) return "adapters/deepseek.js";
  if (lower.includes("yuanbao.tencent.com")) return "adapters/yuanbao.js";
  return "adapters/qianwen.js";
}

async function restoreSettings() {
  const stored = await chrome.storage.local.get(STORAGE_KEYS);
  STORAGE_KEYS.forEach((key) => {
    const input = document.getElementById(key);
    if (input && stored[key]) {
      input.value = stored[key];
    }
  });
}

async function saveSettings() {
  const payload = {};
  STORAGE_KEYS.forEach((key) => {
    const input = document.getElementById(key);
    if (input) payload[key] = input.value.trim();
  });
  await chrome.storage.local.set(payload);
  return payload;
}

document.addEventListener("DOMContentLoaded", () => {
  void restoreSettings();

  STORAGE_KEYS.forEach((key) => {
    const el = document.getElementById(key);
    if (el) {
      el.addEventListener("change", () => void saveSettings());
    }
  });

  document.getElementById("btnExtract").addEventListener("click", async () => {
    try {
      const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
      if (!tab?.id) {
        setStatus("未找到当前激活标签页", true);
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

      if (!result) {
        setStatus("未能读取到回答，请在页面划选文本或直接粘贴到下方文本框", true);
        return;
      }

      document.getElementById("platform").value = result.platform || "doubao_web";
      document.getElementById("answerText").value = result.answer_text || "";
      document.getElementById("citationsText").value = (result.citations || [])
        .map((c) => c.url)
        .join("\n");
      document.getElementById("followupsText").value = (result.followup_questions || []).join("\n");
      await saveSettings();
      setStatus(
        `提取成功：正文 ${result.answer_text?.length || 0} 字，引用 ${result.citations?.length || 0} 条`
      );
    } catch (err) {
      setStatus(`提取异常（可手动粘贴兜底）：${err.message || err}`, true);
    }
  });

  document.getElementById("btnSubmit").addEventListener("click", async () => {
    try {
      const cfg = await saveSettings();
      const answerText = document.getElementById("answerText").value.trim();
      if (!cfg.workspaceId || !cfg.runId || !cfg.questionId) {
        setStatus("请先填写 Workspace ID、Run ID 与 Question ID", true);
        return;
      }
      if (!answerText) {
        setStatus("回答正文不能为空，请先提取或粘贴回答文本", true);
        return;
      }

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

      const endpoint = `${cfg.apiBase.replace(/\/+$/, "")}/api/v1/calibration/capture`;
      const resp = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          workspace_id: cfg.workspaceId,
          run_id: cfg.runId,
          question_id: cfg.questionId,
          platform: cfg.platform || "doubao_web",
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
        `上报成功！进度 ${d.captured_count}/${d.target_count}，反哺追问 ${d.followup_added_count} 题`
      );
    } catch (err) {
      setStatus(`上报网络错误：${err.message || err}`, true);
    }
  });
});
