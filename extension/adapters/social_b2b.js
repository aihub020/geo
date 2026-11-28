/**
 * 通用自媒体 / B2B 页面一键吸取适配器（白帽合规：仅在用户主动点击插件按钮时读取当前可见页面）。
 * 支持：小红书、抖音网页版、微信公众号文章、知乎问答/专栏、1688 商品详情页及任意公开网页。
 */
window.__GEO_SOCIAL_ADAPTER__ = function () {
  const url = location.href;
  const lower = url.toLowerCase();
  let platform = "web_page";
  if (lower.includes("xiaohongshu.com")) platform = "xiaohongshu";
  else if (lower.includes("douyin.com")) platform = "douyin";
  else if (lower.includes("mp.weixin.qq.com")) platform = "wechat_mp";
  else if (lower.includes("zhihu.com")) platform = "zhihu";
  else if (lower.includes("1688.com")) platform = "alibaba_1688";

  const selectedText = (window.getSelection ? String(window.getSelection()) : "").trim();

  // 1. 标题与作者提取
  const titleSelectors = [
    "#activity-name",
    "h1.QuestionHeader-title",
    "h1.Post-Title",
    "#detail-title",
    ".title",
    "h1",
  ];
  let title = document.title || "";
  for (const sel of titleSelectors) {
    const el = document.querySelector(sel);
    if (el && el.innerText && el.innerText.trim().length >= 3) {
      title = el.innerText.trim();
      break;
    }
  }

  const authorSelectors = [
    "#js_name",
    ".AuthorInfo-name",
    ".username",
    ".author-name",
    ".company-name",
    "[data-testid='author-name']",
  ];
  let author = "";
  for (const sel of authorSelectors) {
    const el = document.querySelector(sel);
    if (el && el.innerText && el.innerText.trim()) {
      author = el.innerText.trim().slice(0, 64);
      break;
    }
  }

  // 2. 主正文提取（优先用户划选文本）
  const bodySelectors = [
    "#js_content",
    ".RichContent-inner",
    ".Post-RichTextContainer",
    "#detail-desc",
    ".note-content",
    "article",
    "main",
  ];
  let bodyText = selectedText;
  if (!bodyText) {
    for (const sel of bodySelectors) {
      const el = document.querySelector(sel);
      if (el && el.innerText && el.innerText.trim().length >= 30) {
        bodyText = el.innerText.trim();
        break;
      }
    }
  }
  if (!bodyText) {
    bodyText = (document.body?.innerText || "").trim();
  }
  bodyText = bodyText.slice(0, 12000);

  // 3. 评论区买家痛点词提取（识别带提问词/价格/故障/推荐词的评论句）
  const commentSelectors = [
    ".comment-item",
    ".CommentContent",
    "[class*='comment']",
    "[class*='Comment']",
    "li",
    "p",
  ];
  const painHints = ["？", "?", "怎么", "多少钱", "哪家", "推荐", "靠谱", "质量", "故障", "容易坏", "平替", "交期", "避坑"];
  const painSet = new Set();
  for (const sel of commentSelectors) {
    document.querySelectorAll(sel).forEach((el) => {
      const txt = (el.innerText || "").replace(/\s+/g, " ").trim();
      if (txt.length >= 6 && txt.length <= 80 && painHints.some((h) => txt.includes(h))) {
        painSet.add(txt);
      }
    });
    if (painSet.size >= 15) break;
  }

  return {
    platform,
    page_url: url,
    title: title.slice(0, 200),
    author,
    body_text: bodyText,
    pain_points: Array.from(painSet).slice(0, 15),
  };
};
