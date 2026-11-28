import React, { useEffect, useState } from "react";
import { ExecutionGuideCard, type ExecutionProgress } from "../components/ui/ExecutionGuideCard";
import { KpiCard } from "../components/ui/KpiCard";
import { CheckListCard, EmptyChartHint } from "../components/ui/PrototypeBlocks";
import type { AdminTabKey, NavKey } from "../config/navigationConfig";
import {
  DirectoryStatusResult,
  fetchWorkspaceDirectory,
} from "../services/assetApi";
import type { WorkspaceItem } from "../services/workspaceApi";

interface DirectorySitePageProps {
  workspace: WorkspaceItem | null;
  progress: ExecutionProgress;
  onNavigate: (key: NavKey) => void;
  onOpenAdmin: (tab: AdminTabKey) => void;
  onOpenCostConfirm: () => void;
}

type PreviewTab = "html" | "markdown" | "catalog_json" | "llms_txt" | "robots_txt" | "sitemap_xml";

export const DirectorySitePage: React.FC<DirectorySitePageProps> = ({
  workspace,
  progress,
  onNavigate,
  onOpenAdmin,
  onOpenCostConfirm,
}) => {
  const [dirInfo, setDirInfo] = useState<DirectoryStatusResult | null>(null);
  const [previewTab, setPreviewTab] = useState<PreviewTab>("markdown");

  useEffect(() => {
    if (!workspace?.id) {
      setDirInfo(null);
      return;
    }
    fetchWorkspaceDirectory(workspace.id)
      .then(setDirInfo)
      .catch(() => setDirInfo(null));
  }, [workspace?.id]);

  const submissions = Object.values(dirInfo?.index_submissions ?? {});
  const submittedCnt = submissions.filter((s) => s.submitted).length;
  const previews = dirInfo?.previews;

  return (
    <div>
      <div className="page-head">
        <div>
          <div className="eyebrow">Directory · 06 执行 · L1 自有资产</div>
          <h1>AI 档案子站（L1 静态编译）</h1>
          <p className="lede">
            为「{workspace?.name ?? "当前企业"}」编译专供大模型与搜索引擎抓取的结构化档案子站（含 HTML / Markdown / JSON-LD / catalog.json / llms.txt，支持停费一键降级）。
          </p>
        </div>
        <div className="actions">
          <button type="button" className="geo-btn" onClick={() => onNavigate("execute")}>
            查看发布台账
          </button>
          <button
            type="button"
            className="geo-btn primary"
            onClick={() => onOpenAdmin("directory_site")}
          >
            前往后台编译 / 上线子站
          </button>
        </div>
      </div>

      <div className="sec-title">
        <span className="n">01</span>子站状态概览
      </div>
      <div className="kpi-row">
        <KpiCard
          label="子站运行状态"
          value={dirInfo?.initialized ? dirInfo.status_label ?? dirInfo.status ?? "已初始化" : "未编译"}
          tagText={dirInfo?.status === "online" ? "✓ 在线" : "待编译"}
          tagTone={dirInfo?.status === "online" ? "ok" : "warn"}
          deltaText={dirInfo?.public_url ? dirInfo.public_url : "前往后台一键静态编译"}
          metaText="支持停费一键降级 410 Gone"
          onClick={() => onOpenAdmin("directory_site")}
        />
        <KpiCard
          label="已收录事实卡"
          value={String(dirInfo?.current_verified_facts ?? 0)}
          unit="张"
          tagText={`门槛 ≥${dirInfo?.min_facts_for_index ?? 3}张`}
          tagTone={dirInfo?.is_indexable ? "ok" : "warn"}
          deltaText={dirInfo?.is_indexable ? "已达标，允许放开收录" : "事实卡不足，默认 noindex"}
          metaText="点击查看内容生产与事实核验"
          onClick={() => onNavigate("content")}
        />
        <KpiCard
          label="搜索引擎索引提交"
          value={String(submittedCnt)}
          unit={`/ ${submissions.length || 5}`}
          tagText="多引擎推送"
          tagTone={submittedCnt > 0 ? "brand" : "neutral"}
          deltaText="百度 / 头条 / 搜狗 / 360 / IndexNow"
          metaText="加速 AI 联网抓取子站"
          onClick={() => onOpenAdmin("directory_site")}
        />
        <KpiCard
          label="静态产物文件"
          value={dirInfo?.page_files_exist ? "已生成" : "未生成"}
          tagText="全套 7 件"
          tagTone={dirInfo?.page_files_exist ? "ok" : "neutral"}
          deltaText="HTML / MD / JSON-LD / llms.txt"
          metaText={dirInfo?.dist_root ? `输出目录 ${dirInfo.dist_root}` : "零服务器运维负担"}
        />
      </div>

      <div className="sec-title sec-gap">
        <span className="n">02</span>子站产物预览、索引状态与执行指引
      </div>
      <div className="dash">
        <div className="col-stack">
          <section className="geo-card">
            <div className="card-head">
              <div>
                <h2>AI 档案子站产物预览</h2>
                <p className="sub">查看编译生成的真实页面源码、机器可读 catalog.json 与 llms.txt</p>
              </div>
              <button
                type="button"
                className="geo-link"
                onClick={() => onOpenAdmin("directory_site")}
              >
                去编译 / 切换状态
              </button>
            </div>

            {dirInfo?.initialized && previews ? (
              <>
                <div className="detail-tabs">
                  {(
                    [
                      ["markdown", "Markdown 档案"],
                      ["html", "HTML / JSON-LD"],
                      ["catalog_json", "catalog.json"],
                      ["llms_txt", "llms.txt"],
                      ["robots_txt", "robots.txt"],
                      ["sitemap_xml", "sitemap.xml"],
                    ] as const
                  ).map(([k, label]) => (
                    <button
                      key={k}
                      type="button"
                      className={`detail-tab ${previewTab === k ? "active" : ""}`}
                      onClick={() => setPreviewTab(k)}
                    >
                      {label}
                    </button>
                  ))}
                </div>
                <pre
                  style={{
                    margin: 0,
                    padding: 14,
                    background: "var(--card-sub)",
                    border: "1px solid var(--line)",
                    borderRadius: 8,
                    fontSize: 13,
                    lineHeight: "20px",
                    maxHeight: 360,
                    overflow: "auto",
                    whiteSpace: "pre-wrap",
                  }}
                >
                  {previews[previewTab] || "当前产物内容为空。"}
                </pre>
              </>
            ) : (
              <EmptyChartHint
                title="尚未编译 AI 档案子站"
                desc="请先核验至少 3 张企业事实卡，再前往「管理员后台 → 6. AI 档案子站编译与降级」一键生成整套静态档案子站。"
                adminTab="directory_site"
                actionLabel="前往后台编译子站"
                onOpenAdmin={onOpenAdmin}
              />
            )}
          </section>

          <section className="geo-card">
            <div className="card-head">
              <div>
                <h2>搜索引擎索引提交清单</h2>
                <p className="sub">子站上线后逐一提交主流搜索引擎，加速大模型联网引用</p>
              </div>
            </div>
            <table className="geo-tbl" style={{ marginTop: 0 }}>
              <thead>
                <tr>
                  <th>搜索引擎 / 协议</th>
                  <th>提交入口</th>
                  <th>状态</th>
                  <th>提交时间</th>
                </tr>
              </thead>
              <tbody>
                {submissions.map((s) => (
                  <tr key={s.key}>
                    <td><strong>{s.name}</strong></td>
                    <td style={{ fontSize: 13, color: "var(--t2)" }}>{s.url}</td>
                    <td>
                      <span className={`geo-tag ${s.submitted ? "ok" : "warn"}`}>
                        {s.submitted ? "✓ 已提交" : "待提交"}
                      </span>
                    </td>
                    <td>{s.submitted_at ?? "—"}</td>
                  </tr>
                ))}
                {submissions.length === 0 && (
                  <tr>
                    <td colSpan={4} style={{ color: "var(--t3)" }}>
                      编译子站后自动生成百度/头条/搜狗/360/IndexNow 索引提交清单。
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </section>
        </div>

        <div className="col-stack">
          <ExecutionGuideCard
            progress={progress}
            onNavigate={onNavigate}
            onOpenAdmin={onOpenAdmin}
            onOpenCostConfirm={onOpenCostConfirm}
          />
          <CheckListCard
            title="子站防踩坑与控制权检查"
            sub="保障自有资产长期可控"
            items={[
              {
                title: "已核验事实卡达标（≥3 张）",
                note: `当前 ${dirInfo?.current_verified_facts ?? 0} 张，防空壳页面被降权`,
                status: dirInfo?.is_indexable ? "y" : "w",
              },
              {
                title: "内置 Schema.org JSON-LD 与 llms.txt",
                note: "专供大模型与 AI 爬虫结构化读取",
                status: dirInfo?.initialized ? "y" : "n",
              },
              {
                title: "停费一键降级（410 Gone）就绪",
                note: "随时可在管理员后台一键切换下线/降级",
                status: "y",
              },
            ]}
          />
        </div>
      </div>
    </div>
  );
};
