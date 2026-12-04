/**
 * 轨道 B：Chrome 插件「待发布任务」页签逻辑。
 */
(function () {
  let cachedTasks = [];

  async function copyRichFallback(html, text) {
    try {
      if (navigator.clipboard && window.ClipboardItem) {
        const item = new ClipboardItem({
          "text/html": new Blob([html || text || ""], { type: "text/html" }),
          "text/plain": new Blob([text || html || ""], { type: "text/plain" }),
        });
        await navigator.clipboard.write([item]);
        return true;
      }
    } catch {
      // fallback below
    }
    try {
      await navigator.clipboard.writeText(text || html || "");
      return true;
    } catch {
      return false;
    }
  }

  function renderTasks(tasks) {
    const listEl = document.getElementById("pendingTaskList");
    if (!listEl) return;
    if (!tasks.length) {
      listEl.innerHTML = `<div class="hint" style="padding:10px;background:#fff;border-radius:6px;border:1px solid #e5e7eb">当前企业暂无待发布工单。请在工作台「8. 内容创作」点「📤 送入待发布清单」。</div>`;
      return;
    }
    listEl.innerHTML = tasks
      .map(
        (t, idx) => `
      <div style="background:#fff;border:1px solid #d9d9d9;border-radius:8px;padding:10px;margin-bottom:8px" data-task-idx="${idx}">
        <div style="font-weight:700;font-size:12px;margin-bottom:4px">${escapeHtml(t.title)}</div>
        <div style="font-size:11px;color:#4e5969;margin-bottom:6px">
          平台：<b>${escapeHtml(t.platform)}</b> · 建议账号：<b>${escapeHtml(t.recommended_account_role)}</b>
        </div>
        <div style="font-size:11px;color:#b45309;background:#fffbeb;padding:4px 6px;border-radius:4px;margin-bottom:8px">
          ⏰ ${escapeHtml(t.stagger_tip)}
        </div>
        <div class="btn-row" style="margin-top:4px">
          <button type="button" class="btn-fill-task" data-idx="${idx}" style="background:#e8f3ff;color:#165dff">⚡ 一键填入标题与排版正文</button>
          <button type="button" class="btn-callback-task" data-idx="${idx}" style="background:#00b42a;color:#fff">✅ 一键回传当前发布网址</button>
        </div>
      </div>`
      )
      .join("");

    listEl.querySelectorAll(".btn-fill-task").forEach((btn) => {
      btn.addEventListener("click", () => handleFillTask(Number(btn.getAttribute("data-idx"))));
    });
    listEl.querySelectorAll(".btn-callback-task").forEach((btn) => {
      btn.addEventListener("click", () => handleCallbackUrl(Number(btn.getAttribute("data-idx"))));
    });
  }

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  async function loadPendingTasks() {
    const apiBase = (document.getElementById("apiBase")?.value || "http://localhost:8000").trim().replace(/\/+$/, "");
    const wsId = (document.getElementById("workspaceSelect")?.value || "").trim();
    const listEl = document.getElementById("pendingTaskList");
    if (!wsId) {
      if (listEl) listEl.innerHTML = `<div class="hint">请先选择客户企业</div>`;
      return;
    }
    try {
      const resp = await fetch(`${apiBase}/api/v1/workspaces/${encodeURIComponent(wsId)}/extension/pending-tasks`);
      const json = await resp.json();
      if (!resp.ok || json.code !== 0) throw new Error(json.message || `HTTP ${resp.status}`);
      cachedTasks = (json.data && json.data.tasks) || [];
      renderTasks(cachedTasks);
    } catch (err) {
      if (listEl) listEl.innerHTML = `<div class="hint" style="color:#f53f3f">加载待发布任务失败：${escapeHtml(err.message || err)}</div>`;
    }
  }

  async function handleFillTask(idx) {
    const task = cachedTasks[idx];
    if (!task) return;
    const statusEl = document.getElementById("status");
    const copied = await copyRichFallback(task.content_html, task.content_markdown);
    try {
      const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
      if (!tab?.id) throw new Error("未找到当前激活标签页");
      await chrome.scripting.executeScript({
        target: { tabId: tab.id },
        files: ["adapters/publish_filler.js"],
      });
      const [{ result }] = await chrome.scripting.executeScript({
        target: { tabId: tab.id },
        func: (payload) => window.__GEO_PUBLISH_FILL__(payload),
        args: [{ title: task.title, content_html: task.content_html, content_markdown: task.content_markdown }],
      });
      if (statusEl) {
        statusEl.style.color = "#00b42a";
        statusEl.textContent = result?.ok
          ? `✅ 已自动填入编辑器（标题:${result.filled_title ? "✓" : "请手动"} / 正文:${result.filled_body ? "✓" : "已复制富文本请Ctrl+V"}）${copied ? "，且已写入剪贴板富文本兜底！" : ""}`
          : `📋 未检测到标准编辑器，已将带排版富文本写入剪贴板，请直接在页面按 Ctrl+V 粘贴！`;
      }
    } catch (err) {
      if (statusEl) {
        statusEl.style.color = copied ? "#00b42a" : "#f53f3f";
        statusEl.textContent = copied
          ? `📋 富文本已写入剪贴板兜底（请直接 Ctrl+V 粘贴）：${err.message || err}`
          : `填表失败：${err.message || err}`;
      }
    }
  }

  async function handleCallbackUrl(idx) {
    const task = cachedTasks[idx];
    if (!task) return;
    const apiBase = (document.getElementById("apiBase")?.value || "http://localhost:8000").trim().replace(/\/+$/, "");
    const wsId = (document.getElementById("workspaceSelect")?.value || "").trim();
    const statusEl = document.getElementById("status");
    try {
      const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
      const currentUrl = (tab?.url || "").trim();
      const inputEl = document.getElementById("callbackUrlOverride");
      const finalUrl = ((inputEl && inputEl.value.trim()) || currentUrl).trim();
      if (!/^https?:\/\//i.test(finalUrl)) {
        throw new Error("当前页面不是有效的 http/https 发布网址，请打开已发布文章页或在下方输入网址");
      }
      const resp = await fetch(
        `${apiBase}/api/v1/workspaces/${encodeURIComponent(wsId)}/action-logs/${encodeURIComponent(task.action_log_id)}`,
        {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ published_url: finalUrl }),
        }
      );
      const json = await resp.json();
      if (!resp.ok || json.code !== 0) throw new Error(json.message || `HTTP ${resp.status}`);
      if (inputEl) inputEl.value = "";
      if (statusEl) {
        statusEl.style.color = "#00b42a";
        statusEl.textContent = `✅ 已回传发布网址至工作台台账，并开启 3/14/30 天收录追踪！`;
      }
      await loadPendingTasks();
    } catch (err) {
      if (statusEl) {
        statusEl.style.color = "#f53f3f";
        statusEl.textContent = `回传失败：${err.message || err}`;
      }
    }
  }

  window.__GEO_LOAD_PENDING_TASKS__ = loadPendingTasks;
  document.addEventListener("DOMContentLoaded", () => {
    document.getElementById("btnRefreshTasks")?.addEventListener("click", () => void loadPendingTasks());
    document.getElementById("workspaceSelect")?.addEventListener("change", () => void loadPendingTasks());
  });
})();
