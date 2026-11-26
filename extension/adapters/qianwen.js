/**
 * 通义千问网页版（tongyi.aliyun.com / qianwen.com）当前页可见回答提取适配器。
 */
window.__GEO_ADAPTER__ = function extractQianwenPage() {
  const selected = (window.getSelection()?.toString() || "").trim();
  const candidates = Array.from(
    document.querySelectorAll('[class*="answerItem"], [class*="markdown"], article')
  );
  const lastNode = candidates.length > 0 ? candidates[candidates.length - 1] : null;
  const answerText = selected || (lastNode ? (lastNode.innerText || "").trim() : "");

  const scope = lastNode?.parentElement || document.body;
  const citations = [];
  const seenUrls = new Set();
  scope.querySelectorAll('a[href^="http"]').forEach((a) => {
    const url = (a.href || "").trim();
    if (!url || url.includes("aliyun.com") || url.includes("qianwen.com") || seenUrls.has(url)) {
      return;
    }
    seenUrls.add(url);
    citations.push({
      title: (a.innerText || a.getAttribute("title") || url).trim().slice(0, 120),
      url,
    });
  });

  const followups = [];
  document.querySelectorAll('[class*="suggest"] button, [class*="question"] a').forEach((el) => {
    const txt = (el.innerText || "").trim();
    if (txt.length >= 5 && txt.length <= 100 && !followups.includes(txt)) {
      followups.push(txt);
    }
  });

  return {
    platform: "qianwen_web",
    page_url: window.location.href,
    answer_text: answerText,
    citations: citations.slice(0, 20),
    followup_questions: followups.slice(0, 8),
  };
};
