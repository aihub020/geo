/**
 * DeepSeek 网页版（chat.deepseek.com）当前页完整回答 + 提问 + 全量引用 URL 提取适配器。
 */
window.__GEO_ADAPTER__ = function extractDeepSeekPage() {
  const selected = (window.getSelection()?.toString() || "").trim();

  // 1. 精准提取最新一条完整 AI 回复（避免只抓到最后一个子段落）
  let answerText = selected;
  let lastAnswerContainer = null;

  if (!answerText) {
    // DeepSeek 回复容器通常是 .ds-markdown，选取最外层（非嵌套在另一 .ds-markdown 内）的最后一个完整回答块
    const mdNodes = Array.from(document.querySelectorAll(".ds-markdown")).filter(
      (el) => !el.parentElement?.closest(".ds-markdown") && (el.innerText || "").trim().length > 15
    );
    if (mdNodes.length > 0) {
      lastAnswerContainer = mdNodes[mdNodes.length - 1];
      answerText = (lastAnswerContainer.innerText || "").trim();
    } else {
      // 兜底：从消息气泡容器中选择文本最长/最新的回复
      const msgNodes = Array.from(
        document.querySelectorAll('[class*="message"], [class*="chat-item"], article')
      ).filter((el) => (el.innerText || "").trim().length > 30);
      if (msgNodes.length > 0) {
        lastAnswerContainer = msgNodes[msgNodes.length - 1];
        answerText = (lastAnswerContainer.innerText || "").trim();
      }
    }
  }

  // 2. 自动提取用户最近一条提问文本（免手填题目）
  let questionText = "";
  const userNodes = Array.from(
    document.querySelectorAll('[class*="user"], [data-role="user"], .fbb737a4')
  ).filter((el) => {
    const t = (el.innerText || "").trim();
    return t.length >= 4 && t.length <= 300 && !el.querySelector(".ds-markdown");
  });
  if (userNodes.length > 0) {
    questionText = (userNodes[userNodes.length - 1].innerText || "").trim();
  }
  if (!questionText) {
    questionText = (document.title || "").replace(/\s*[-–|].*DeepSeek.*/i, "").trim();
  }

  // 3. 提取页面与引用侧栏中的全部外部引用 URL（不局限于单段落，防止漏链接）
  const citations = [];
  const seenUrls = new Set();
  const collectLinks = (rootEl) => {
    if (!rootEl) return;
    rootEl.querySelectorAll('a[href^="http"]').forEach((a) => {
      const url = (a.href || "").trim();
      if (!url || seenUrls.has(url)) return;
      try {
        const host = new URL(url).hostname.toLowerCase();
        if (host.includes("deepseek.com") || host.includes("localhost") || host.includes("127.0.0.1")) {
          return;
        }
      } catch {
        return;
      }
      seenUrls.add(url);
      citations.push({
        title: (a.innerText || a.getAttribute("title") || url).trim().slice(0, 120),
        url,
      });
    });
  };

  // 先收当前回答容器及其父级消息块，再扫整页（包含 DeepSeek 右侧展开的「参考来源」抽屉）
  collectLinks(lastAnswerContainer);
  collectLinks(lastAnswerContainer?.parentElement?.parentElement);
  collectLinks(document.body);

  return {
    platform: "deepseek_web",
    page_url: window.location.href,
    question_text: questionText,
    answer_text: answerText,
    citations: citations.slice(0, 50),
    followup_questions: [],
  };
};
