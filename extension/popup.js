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

async function fetchJson(url) {
  const resp = await fetch(url);
  const json = await resp.json();
  if (!resp.ok || json.code !== 0) {
    throw new Error(json.message || `HTTP ${resp.status}`);
  }
  return json.data;
}

async function loadWorkspacesAndQueue() {
  const cfg = await saveSettings();
  const base = (cfg.apiBase || "http://localhost:8000").replace(/\/+$/, "");
  const wsSelect = document.getElementById("workspaceSelect");
  const runSelect = document.getElementById("runSelect");
  const qSelect = document.getElementById("questionSelect");
  try {
    setStatus("正在从工作台拉取工作区与校准队列...");
    const workspaces = await fetchJson(`${base}/api/v1/workspaces`);
    wsSelect.innerHTML = `<option value="">-- 请选择工作区 --</option>`;
    (workspaces || []).forEach((ws) => {
      const opt = document.createElement("option");
      opt.value = ws.id;
      opt.textContent = `${ws.name} (${ws.industry_pack})`;
      wsSelect.appendChild(opt);
    });
    const targetWs = cfg.workspaceId || workspaces?.[0]?.id || "";
    if (targetWs) {
      wsSelect.value = targetWs;
      document.getElementById("workspaceId").value = targetWs;
      await loadCalibrationRuns(base, targetWs, cfg.runId, cfg.questionId);
    } else {
      runSelect.innerHTML = `<option value="">暂无工作区</option>`;
      qSelect.innerHTML = `<option value="">暂无题目</option>`;
      setStatus("工作台暂无客户工作区", true);
    }
  } catch (err) {
    setStatus(`拉取队列失败（请确认后端已启动）：${err.message || err}`, true);
  }
}

async function loadCalibrationRuns(base, workspaceId, preferredRunId = "", preferredQid = "") {
  const runSelect = document.getElementById("runSelect");
  const qSelect = document.getElementById("questionSelect");
  if (!workspaceId) return;
  const runs = await fetchJson(`${base}/api/v1/workspaces/${workspaceId}/calibration/runs`);
  runSelect.innerHTML = `<option value="">-- 请选择校准批次 --</option>`;
  (runs || []).forEach((r) => {
    const opt = document.createElement("option");
    opt.value = r.id;
    opt.textContent = `${r.platform || r.channel_name || "校准"} (${r.captured_count}/${r.target_count})`;
    runSelect.appendChild(opt);
  });
  const targetRun =
    preferredRunId && runs.some((r) => r.id === preferredRunId)
      ? preferredRunId
      : runs?.[0]?.id || "";
  if (targetRun) {
    runSelect.value = targetRun;
    document.getElementById("runId").value = targetRun;
    await loadCalibrationBoard(base, workspaceId, targetRun, preferredQid);
  } else {
    qSelect.innerHTML = `<option value="">暂无校准批次，请先在工作台生成 10 题校准表</option>`;
    setStatus("已加载工作区，当前无进行中的 C 端校准批次");
  }
}

async function loadCalibrationBoard(base, workspaceId, runId, preferredQid = "") {
  const qSelect = document.getElementById("questionSelect");
  if (!workspaceId || !runId) return;
  const board = await fetchJson(`${base}/api/v1/workspaces/${workspaceId}/calibration/runs/${runId}/board`);
  const items = board?.items || [];
  qSelect.innerHTML = `<option value="">-- 请选择题目 --</option>`;
  let firstUncaptured = "";
  items.forEach((it, idx) => {
    const opt = document.createElement("option");
    opt.value = it.question_id;
    const mark = it.captured ? "✅" : "⬜";
    opt.textContent = `${mark} [${idx + 1}] ${(it.question_text || "").slice(0, 26)}`;
    qSelect.appendChild(opt);
    if (!it.captured && !firstUncaptured) {
      firstUncaptured = it.question_id;
    }
  });
  if (board?.platform) {
    document.getElementById("platform").value = board.platform;
  }
  const targetQ =
    preferredQid && items.some((it) => it.question_id === preferredQid)
      ? preferredQid
      : firstUncaptured || items?.[0]?.question_id || "";
  if (targetQ) {
    qSelect.value = targetQ;
    document.getElementById("questionId").value = targetQ;
  }
  await saveSettings();
  setStatus(`队列已同步：已完成 ${board.captured_count || 0}/${board.target_count || items.length} 题`);
}

document.addEventListener("DOMContentLoaded", () => {
  void restoreSettings();

  STORAGE_KEYS.forEach((key) => {
    const el = document.getElementById(key);
    if (el) {
      el.addEventListener("change", () => void saveSettings());
    }
  });

  document.getElementById("btnSyncQueue").addEventListener("click", () => {
    void loadWorkspacesAndQueue();
  });

  document.getElementById("workspaceSelect").addEventListener("change", async (e) => {
    const wsId = e.target.value;
    document.getElementById("workspaceId").value = wsId;
    const cfg = await saveSettings();
    const base = (cfg.apiBase || "http://localhost:8000").replace(/\/+$/, "");
    if (wsId) {
      await loadCalibrationRuns(base, wsId);
    }
  });

  document.getElementById("runSelect").addEventListener("change", async (e) => {
    const rId = e.target.value;
    document.getElementById("runId").value = rId;
    const cfg = await saveSettings();
    const base = (cfg.apiBase || "http://localhost:8000").replace(/\/+$/, "");
    if (cfg.workspaceId && rId) {
      await loadCalibrationBoard(base, cfg.workspaceId, rId);
    }
  });

  document.getElementById("questionSelect").addEventListener("change", async (e) => {
    document.getElementById("questionId").value = e.target.value;
    await saveSettings();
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
