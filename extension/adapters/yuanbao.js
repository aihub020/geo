/**
 * 腾讯元宝网页版（yuanbao.tencent.com）当前页可见回答提取适配器。
 */
window.__GEO_ADAPTER__ = function extractYuanbaoPage() {
  const selected = (window.getSelection()?.toString() || "").trim();
  const candidates = Array.from(
    document.querySelectorAll('[class*="hyc-content"], [class*="markdown"], article')
  );
  const lastNode = candidates.length > 0 ? candidates[candidates.length - 1] : null;
  const answerText = selected || (lastNode ? (lastNode.innerText || "").trim() : "");

  const scope = lastNode?.parentElement || document.body;
  const citations = [];
  const seenUrls = new Set();
  scope.querySelectorAll('a[href^="http"]').forEach((a) => {
    const url = (a.href || "").trim();
    if (!url || url.includes("yuanbao.tencent.com") || seenUrls.has(url)) return;
    seenUrls.add(url);
    citations.push({
      title: (a.innerText || a.getAttribute("title") || url).trim().slice(0, 120),
      url,
    });
  });

  const followups = [];
  document.querySelectorAll('[class*="recommend"] button, [class*="suggest"] div').forEach((el) => {
    const txt = (el.innerText || "").trim();
    if (txt.length >= 5 && txt.length <= 100 && !followups.includes(txt)) {
      followups.push(txt);
    }
  });

  return {
    platform: "yuanbao_web",
    page_url: window.location.href,
    answer_text: answerText,
    citations: citations.slice(0, 20),
    followup_questions: followups.slice(0, 8),
  };
};
