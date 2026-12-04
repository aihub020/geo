import React, { useState } from "react";
import { API_ENDPOINTS } from "../config/apiConfig";
import { requestApiJson } from "../services/apiClient";

export interface SiteFixPackData {
  html_spec_table: string;
  tdk_and_about: string;
  json_ld_snippet: string;
  robots_txt: string;
  llms_txt: string;
  catalog_json: string;
  page_templates?: {
    homepage_html: string;
    product_detail_html: string;
    tech_article_html: string;
  };
}

interface SiteFixPackPanelProps {
  workspaceId: string;
  website?: string;
  onNotify: (msg: string) => void;
}

export const SiteFixPackPanel: React.FC<SiteFixPackPanelProps> = ({ workspaceId, website, onNotify }) => {
  const [fixPack, setFixPack] = useState<SiteFixPackData | null>(null);
  const [buildingPack, setBuildingPack] = useState(false);
  const [tplKey, setTplKey] = useState<"homepage_html" | "product_detail_html" | "tech_article_html">(
    "homepage_html"
  );

  const hasWebsite = Boolean(website && /^https?:\/\//i.test(website.trim()));

  async function handleBuildFixPack() {
    if (!hasWebsite) {
      onNotify("当前企业尚未登记真实官网网址，请先到「1. 企业建档」补充官网后再生成官网改造包！");
      return;
    }
    setBuildingPack(true);
    try {
      const res = await requestApiJson<SiteFixPackData>(
        `${API_ENDPOINTS.workspaceAssets(workspaceId)}/site-fix-pack`,
        { method: "POST", body: JSON.stringify({}) }
      );
      setFixPack(res);
      onNotify("已生成官网改造包（含单品级 Product 标记与首页/产品页/技术文章页 3 套 HTML 模板）！");
    } catch (err) {
      onNotify(`生成失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setBuildingPack(false);
    }
  }

  const tplOptions = [
    { key: "homepage_html" as const, label: "🏠 首页模板 (HTML+元信息)" },
    { key: "product_detail_html" as const, label: "📦 产品详情页 (含单品 Product 标记)" },
    { key: "tech_article_html" as const, label: "📄 技术文章页 (含 FAQ 标记)" },
  ];

  return (
    <div className="col">
      <div className="card">
        <div className="card-head">
          <div>
            <h2>官网傻瓜复制成品工坊（直接粘贴进老网站后台源码即可生效）</h2>
            <p className="sub">
              自动融入本厂已核验参数卡并修复体检发现的违禁词与笔误，补齐单品级 Product 结构化标记
            </p>
          </div>
          <button className="btn primary" disabled={buildingPack || !hasWebsite} onClick={() => void handleBuildFixPack()}>
            {buildingPack ? "正在编译官网改造包..." : "⚡ 一键生成官网改造包"}
          </button>
        </div>
        {!hasWebsite ? (
          <div className="notice warn">
            ⚠️ 当前企业尚未登记真实官网网址（<code>http://</code> 或 <code>https://</code>），严禁虚构网址生成官网改造包。请先到「1. 企业建档」补充真实官网；若暂无独立官网，请直接切换至右侧「🤖 给 AI 看的官网引导文件（8 件套）」使用托管说明书页。
          </div>
        ) : !fixPack ? (
          <div className="notice info">
            当前目标官网：<b>{website}</b>。点击右上角按钮，立即基于「01 企业数字家底」与「05 全网体检」结果生成可直接复制上线的 5 份成品代码 + 3 套整页 HTML 模板。
          </div>
        ) : (
          <div style={{ display: "grid", gap: 14 }}>
            {[
              { title: "① 产品纯文字 HTML <table> 规格总表（彻底解决图片参数盲区）", code: fixPack.html_spec_table },
              { title: "② 修正错字与违禁词后的标准 TDK 与合规版《关于我们》", code: fixPack.tdk_and_about },
              { title: "③ 嵌入组织 + 单品级 Product + 高频问答的 JSON-LD 代码块", code: fixPack.json_ld_snippet },
              { title: "④ 放行主流搜索与 AI 爬虫的 robots.txt 标准全文", code: fixPack.robots_txt },
              {
                title: "⑤ 面向 AI Agent 自主寻源的 llms.txt & catalog.json",
                code: `${fixPack.llms_txt}\n\n--- catalog.json ---\n${fixPack.catalog_json}`,
              },
            ].map((blk, i) => (
              <div key={i} style={{ border: "1px solid var(--line)", borderRadius: 10, padding: 12 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
                  <b>{blk.title}</b>
                  <button
                    className="btn sm primary"
                    onClick={() => {
                      void navigator.clipboard.writeText(blk.code);
                      onNotify(`已复制「${blk.title}」！`);
                    }}
                  >
                    📋 一键复制代码
                  </button>
                </div>
                <pre className="pre-box" style={{ maxHeight: 160, overflowY: "auto", margin: 0 }}>
                  {blk.code}
                </pre>
              </div>
            ))}

            {fixPack.page_templates && (
              <div style={{ border: "1px solid var(--line)", borderRadius: 10, padding: 12 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8, flexWrap: "wrap", gap: 8 }}>
                  <b>⑥ 官网整页 HTML + 元信息模板（首页 / 产品详情页 / 技术文章页）</b>
                  <button
                    className="btn sm primary"
                    onClick={() => {
                      const code = fixPack.page_templates?.[tplKey] || "";
                      void navigator.clipboard.writeText(code);
                      onNotify("已复制整页 HTML 模板代码！");
                    }}
                  >
                    📋 复制当前页面模板
                  </button>
                </div>
                <div className="tabs" style={{ marginBottom: 8 }}>
                  {tplOptions.map((opt) => (
                    <button
                      key={opt.key}
                      className={tplKey === opt.key ? "active" : ""}
                      onClick={() => setTplKey(opt.key)}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
                <pre className="pre-box" style={{ maxHeight: 200, overflowY: "auto", margin: 0 }}>
                  {fixPack.page_templates[tplKey]}
                </pre>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
