/**
 * 轨道 B：自媒体/B2B 编辑器一键自动填表适配器（白帽合规：不保存任何平台密码，仅在用户主动点击时填充当前可见编辑器）。
 * 支持：微信公众号图文、知乎写文章、今日头条、百家号、1688 详情页。
 */
window.__GEO_PUBLISH_FILL__ = function (payload) {
  const title = String((payload && payload.title) || "").trim();
  const contentHtml = String((payload && payload.content_html) || "");
  const contentMd = String((payload && payload.content_markdown) || "");
  const host = (location.hostname || "").toLowerCase();

  let filledTitle = false;
  let filledBody = false;

  const setNativeValue = (el, val) => {
    const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
    if (setter) setter.call(el, val);
    else el.value = val;
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  };

  // 1. 填充标题
  const titleSelectors = [
    "#title",
    "textarea[placeholder*='标题']",
    "input[placeholder*='标题']",
    ".WriteIndex-titleInput textarea",
    ".article-title input",
    "#subject",
  ];
  if (title) {
    for (const sel of titleSelectors) {
      const el = document.querySelector(sel);
      if (el && el.offsetParent !== null) {
        setNativeValue(el, title);
        filledTitle = true;
        break;
      }
    }
  }

  // 2. 填充富文本正文
  const htmlToInsert = contentHtml || contentMd.replace(/\n/g, "<br/>");
  const editorSelectors = [
    ".ProseMirror[contenteditable='true']",
    ".ql-editor[contenteditable='true']",
    "#ueditor_0",
    "div[contenteditable='true']",
  ];

  for (const sel of editorSelectors) {
    const el = document.querySelector(sel);
    if (!el) continue;
    if (el.tagName === "IFRAME") {
      try {
        const doc = el.contentDocument || el.contentWindow?.document;
        if (doc && doc.body) {
          doc.body.innerHTML = htmlToInsert;
          doc.body.dispatchEvent(new Event("input", { bubbles: true }));
          filledBody = true;
          break;
        }
      } catch {
        // cross-origin iframe ignore
      }
    } else if (el.isContentEditable) {
      el.focus();
      el.innerHTML = htmlToInsert;
      el.dispatchEvent(new Event("input", { bubbles: true }));
      filledBody = true;
      break;
    }
  }

  return {
    ok: filledTitle || filledBody,
    host,
    filled_title: filledTitle,
    filled_body: filledBody,
  };
};
