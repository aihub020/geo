import React from "react";
import type { GrabOrderReportResult, GrabOrderRival } from "../services/grabOrderApi";

interface GrabOrderTruthBlocksProps {
  report: GrabOrderReportResult;
  expandedQuoteKey: string | null;
  onToggleQuote: (key: string | null) => void;
  converting: boolean;
  onConvertOfficial: () => void;
}

const QUOTE_STYLE: React.CSSProperties = {
  marginTop: 6,
  padding: "8px 12px",
  background: "var(--card-sub)",
  borderLeft: "3px solid var(--brand)",
  borderRadius: 6,
  fontSize: 13,
  color: "var(--t1)",
  whiteSpace: "pre-wrap",
};

/** AI 原话单元格：默认节选，可按需展开完整回答。 */
const AnswerCell: React.FC<{
  quoteKey: string;
  excerpt: string;
  full: string;
  expandedKey: string | null;
  onToggle: (key: string | null) => void;
}> = ({ quoteKey, excerpt, full, expandedKey, onToggle }) => {
  const expanded = expandedKey === quoteKey;
  const text = expanded && full ? full : excerpt;
  return (
    <div style={QUOTE_STYLE}>
      {text || "（本条回答无正文留痕）"}
      {full && full.length > excerpt.length && (
        <button
          className="btn sm ghost"
          style={{ marginLeft: 8 }}
          onClick={() => onToggle(expanded ? null : quoteKey)}
        >
          {expanded ? "收起原话" : "展开完整 AI 原话"}
        </button>
      )}
    </div>
  );
};

const RivalRow: React.FC<{ rival: GrabOrderRival }> = ({ rival }) => (
  <div className="todo-item" style={{ alignItems: "flex-start" }}>
    <div className="todo-body" style={{ width: "100%" }}>
      <div className="todo-title">
        <span>{rival.name}</span>
        <span className="tag danger">
          提及 {rival.mention_count} 次
          {rival.recommend_count > 0 ? ` · 主动推荐 ${rival.recommend_count} 次` : ""}
        </span>
        {rival.best_rank ? <span className="tag warn">最好位次第 {rival.best_rank}</span> : null}
        {(rival.feature_tags || []).map((tag) => (
          <span key={tag} className="tag neutral">
            AI 认出：{tag}
          </span>
        ))}
      </div>
      <div style={{ fontSize: 12, color: "var(--t3)", marginTop: 4 }}>
        {rival.question_kind ? `${rival.question_kind} · ` : ""}测试问法：{rival.question_text}
      </div>
      <div style={QUOTE_STYLE}>{rival.quote_excerpt || "（本条回答未留可引用原句）"}</div>
    </div>
  </div>
);

/**
 * 一键诊断报告四块：AI 现状 / 企业优势短板与同行依据 / 市场与蓝海参考 / 三条诊断判断。
 * 口径：只呈现真实 AI 原话与已采集事实，缺数据直说；不推用户进其他页面做优化动作。
 */
export const GrabOrderTruthBlocks: React.FC<GrabOrderTruthBlocksProps> = ({
  report,
  expandedQuoteKey,
  onToggleQuote,
  converting,
  onConvertOfficial,
}) => {
  const b1 = report.block1_ai_recommendations;
  const b2 = report.block2_enterprise_reality;
  const b3 = report.block3_market_opportunities;
  const b4 = report.block4_diagnosis_conclusions || [];
  const market = b3.market_summary;
  const probe = b1.probe || report.probe;

  return (
    <div className="col">
      {/* 块 1 */}
      <div className="card" style={{ marginBottom: 16 }}>
        <div className="card-head">
          <div>
            <h2>一、企业现在在 AI 里是什么位置</h2>
            <p className="sub">真实联网实测：AI 有没有提到你、把采购需求指向了哪几家同行</p>
          </div>
        </div>

        {!probe?.ran && (
          <div className="notice warn">
            <b>本次报告没有 AI 回答数据：</b>
            {probe?.message || "一键诊断未跑真实 AI 实测。"}
          </div>
        )}
        {probe?.ran && b1.total_samples === 0 && (
          <div className="notice warn">
            <b>实测已发起但没拿到有效回答：</b>
            {probe.message || "换通道或稍后重试。"}
          </div>
        )}

        <div className={`notice ${b1.has_ai_probe_data ? (b1.self_mentioned_count > 0 ? "ok" : "warn") : "info"}`}>
          <b>实测结论：</b>
          {b1.verdict_text || "暂无结论。"}
        </div>

        <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginBottom: 12 }}>
          <span className="tag neutral">实测通道：{probe?.channel_name || "未运行"}</span>
          {probe?.mode ? (
            <span className="tag neutral">
              入口：{probe.mode === "paid" ? "付费（原生联网）" : "免费（只回正文）"}
            </span>
          ) : null}
          {probe?.model_id ? <span className="tag neutral">模型：{probe.model_id}</span> : null}
          <span className="tag neutral">有效回答 {b1.total_samples} 条</span>
          <span className="tag neutral">提到你 {b1.self_mentioned_count} 条</span>
          <span className="tag neutral">AI 点名同行 {b1.ai_mentioned_competitors.length} 家</span>
          {probe?.ran ? (
            <span className={`tag ${probe.citation_count > 0 ? "ok" : "neutral"}`}>
              真实引用网页 {probe.citation_count} 条
            </span>
          ) : null}
          {probe && probe.actual_cost_cny > 0 ? (
            <span className="tag warn">本轮回写费用 ¥{probe.actual_cost_cny.toFixed(4)}</span>
          ) : null}
        </div>
        {probe?.ran && probe.citation_note ? (
          <div className="notice info" style={{ marginBottom: 12 }}>
            {probe.citation_note}
          </div>
        ) : null}

        {b1.self_quotes.length > 0 && (
          <div style={{ display: "grid", gap: 10 }}>
            <div style={{ fontWeight: 700 }}>① 逐条问法：AI 有没有提到你（逐字原话）</div>
            {b1.self_quotes.map((q, idx) => (
              <div key={`self-${idx}`} className="todo-item" style={{ alignItems: "flex-start" }}>
                <div className="todo-body" style={{ width: "100%" }}>
                  <div className="todo-title">
                    <span className={q.is_self_mentioned ? "tag ok" : "tag danger"}>
                      {q.is_self_mentioned ? "提及贵司" : "未提及贵司"}
                      {q.is_self_recommended ? " · 主动推荐" : ""}
                    </span>
                    {q.question_kind ? <span className="tag brand">{q.question_kind}</span> : null}
                    <span className="tag neutral">{q.channel_name}</span>
                  </div>
                  <div style={{ fontSize: 12, color: "var(--t3)", marginTop: 4 }}>测试问题：{q.question_text}</div>
                  <AnswerCell
                    quoteKey={`self-${idx}`}
                    excerpt={q.answer_excerpt}
                    full={q.full_answer}
                    expandedKey={expandedQuoteKey}
                    onToggle={onToggleQuote}
                  />
                  {q.citations.length > 0 && (
                    <div style={{ display: "flex", flexWrap: "wrap", gap: 10, marginTop: 6, fontSize: 12 }}>
                      {q.citations.map((cit, ci) => (
                        <a key={ci} href={cit.url} target="_blank" rel="noreferrer">
                          [{cit.platform}] {cit.domain}
                        </a>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}

        {b1.ai_mentioned_competitors.length > 0 && (
          <div style={{ display: "grid", gap: 10, marginTop: 16 }}>
            <div style={{ fontWeight: 700 }}>② AI 现在优先指向的同行</div>
            {b1.ai_mentioned_competitors.map((rival) => (
              <RivalRow key={rival.name} rival={rival} />
            ))}
          </div>
        )}

        {b1.poison_sources.length > 0 && (
          <div style={{ marginTop: 16 }}>
            <div style={{ fontWeight: 700, color: "var(--danger)", marginBottom: 8 }}>
              AI 说错了我方信息（已核对的企业口径在下方）
            </div>
            {b1.poison_sources.map((p, idx) => (
              <div key={idx} className="notice danger" style={{ marginBottom: 8 }}>
                <div style={{ display: "grid", gap: 4 }}>
                  <div style={{ fontWeight: 700 }}>{p.claim_summary}</div>
                  <div style={{ fontSize: 12 }}>{p.correct_fact}</div>
                  {p.answer_excerpt && <div style={{ fontSize: 12 }}>AI 原话：{p.answer_excerpt}</div>}
                  <div style={{ fontSize: 12 }}>
                    问题：{p.question_text}
                    {p.source_urls.length > 0 && (
                      <>
                        {" "}· 疑似来源：
                        {p.source_urls.map((u, ui) => (
                          <a key={ui} href={u.url} target="_blank" rel="noreferrer" style={{ marginRight: 8 }}>
                            [{u.platform}] {u.url}
                          </a>
                        ))}
                      </>
                    )}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* 块 2 */}
      <div className="card" style={{ marginBottom: 16 }}>
        <div className="card-head">
          <div>
            <h2>二、企业优势与短板，以及同行凭什么被 AI 优先选中</h2>
            <p className="sub">优势与短板只来自已采集的真实信息；同行依据只引 AI 原话与真实引用网页</p>
          </div>
        </div>

        <div className="grid2">
          <div>
            <h4 style={{ margin: "0 0 8px", fontSize: 13, color: "var(--ok)" }}>企业优势</h4>
            {(() => {
              const items = b2.strength_items || [];
              if (items.length === 0) {
                return <p className="sub">{b2.strength_note || "暂无可核验的企业优势信息。"}</p>;
              }
              return (
                <>
                  <ul style={{ margin: 0, paddingLeft: 20, fontSize: 13, color: "var(--t2)" }}>
                    {items.map((it, i) => (
                      <li key={`st-${i}`} style={{ marginBottom: 8 }}>
                        {it.text}
                        <span className="tag neutral" style={{ marginLeft: 6 }}>
                          {it.source_detail ? `${it.source}｜${it.source_detail}` : it.source}
                        </span>
                      </li>
                    ))}
                  </ul>
                  <p className="sub" style={{ marginTop: 8, marginBottom: 0 }}>
                    来源统计：官网抓取 {(b2.strength_sources?.crawl_items ?? 0)} 条 · 你填写{" "}
                    {(b2.strength_sources?.self_items ?? 0)} 条 · 上传资料{" "}
                    {(b2.strength_sources?.doc_items ?? 0)} 条
                  </p>
                </>
              );
            })()}
          </div>
          <div>
            <h4 style={{ margin: "0 0 8px", fontSize: 13, color: "var(--danger)" }}>企业短板（AI 判断你时缺什么）</h4>
            {b2.gaps.length === 0 ? (
              <p className="sub">暂未发现明显短板。</p>
            ) : (
              <ul style={{ margin: 0, paddingLeft: 20, fontSize: 13, color: "var(--t2)" }}>
                {b2.gaps.map((g, i) => (
                  <li key={i} style={{ marginBottom: 6 }}>{g}</li>
                ))}
              </ul>
            )}
          </div>
        </div>

        <h4 style={{ margin: "18px 0 8px", fontSize: 13 }}>同行被 AI 优先推荐的依据</h4>
        {b2.competitor_edges.length === 0 ? (
          <p className="sub">本轮没有可对照的同行被推荐依据。</p>
        ) : (
          <table className="tbl">
            <thead>
              <tr>
                <th style={{ width: 160 }}>同行</th>
                <th style={{ width: 220 }}>AI 认它的依据</th>
                <th>AI 原话节选 / 来源问法</th>
              </tr>
            </thead>
            <tbody>
              {b2.competitor_edges.map((e) => (
                <tr key={e.name}>
                  <td style={{ fontWeight: 700 }}>{e.name}</td>
                  <td>{e.why_ai_prefers}</td>
                  <td>
                    {e.evidence_quote || "（无原句）"}
                    <div className="sub">问题：{e.source_question}</div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}

        <h4 style={{ margin: "18px 0 8px", fontSize: 13 }}>AI 回答引用过的网页</h4>
        {b2.platform_summary.length > 0 && (
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginBottom: 8 }}>
            {b2.platform_summary.map((ps) => (
              <span key={ps.platform} className="tag brand">
                {ps.platform} · {ps.count} 次
              </span>
            ))}
          </div>
        )}
        {b2.cited_pages.length === 0 ? (
          <p className="sub">{b2.citation_gap_note || "本轮没有可核对的 AI 引用网页。"}</p>
        ) : (
          <table className="tbl">
            <thead>
              <tr>
                <th style={{ width: 130 }}>平台</th>
                <th>引用网页</th>
                <th style={{ width: 80 }}>被引次数</th>
              </tr>
            </thead>
            <tbody>
              {b2.cited_pages.map((p) => (
                <tr key={p.url}>
                  <td>{p.platform_label}</td>
                  <td>
                    <a href={p.url} target="_blank" rel="noreferrer">
                      {p.title}
                    </a>
                    <div className="sub">{p.domain}</div>
                    {p.question_texts.length > 0 && (
                      <div className="sub">引用于：{p.question_texts.join("；")}</div>
                    )}
                  </td>
                  <td>{p.hit_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* 块 3 */}
      <div className="card" style={{ marginBottom: 16 }}>
        <div className="card-head">
          <div>
            <h2>三、市场格局与蓝海参考（客户会怎么问 AI）</h2>
            <p className="sub">只列客户真实会问的采购问法，标注 AI 是否已经在答、答案里有没有你</p>
          </div>
        </div>

        <div className="notice info">
          <b>市场判断：</b>
          {market.verdict_text || "暂无市场判断。"}
        </div>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginBottom: 10 }}>
          <span className="tag neutral">AI 样本 {market.ai_sample_count} 条</span>
          <span className="tag neutral">AI 点名同行 {market.rival_count} 家</span>
          <span className="tag warn">AI 在答却不提你 {market.uncovered_question_count} 个问法</span>
          <span className="tag neutral">本轮未覆盖 {market.blank_question_count} 个问法</span>
        </div>
        {market.rival_names.length > 0 && (
          <p className="sub" style={{ marginTop: 0 }}>
            AI 在这类问题上反复指向：{market.rival_names.join("、")}
            {market.repeat_rivals.length > 0 ? `（${market.repeat_rivals.join("、")} 在不止一条回答里出现）` : ""}
          </p>
        )}

        {b3.items.length === 0 ? (
          <p className="sub">暂无可用采购问法：补 2~3 条客户最常问的问题，或补齐主推产品即可生成诊断样本问法。</p>
        ) : (
          <table className="tbl">
            <thead>
              <tr>
                <th>采购问法</th>
                <th style={{ width: 100 }}>来源</th>
                <th style={{ width: 110 }}>采购意图</th>
                <th style={{ width: 120 }}>AI 覆盖</th>
                <th>说明</th>
              </tr>
            </thead>
            <tbody>
              {b3.items.map((k) => (
                <tr key={k.keyword}>
                  <td style={{ fontWeight: 700 }}>{k.keyword}</td>
                  <td>{k.kind_label}</td>
                  <td>{k.intent_label}</td>
                  <td>
                    <span
                      className={`tag ${
                        k.ai_coverage === "covered_self" ? "ok" : k.ai_coverage === "covered_others" ? "danger" : "neutral"
                      }`}
                    >
                      {k.ai_coverage_label}
                    </span>
                  </td>
                  <td className="sub">{k.why_easy}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* 块 4 */}
      <div className="card">
        <div className="card-head">
          <div>
            <h2>四、三条诊断判断（供企业参考）</h2>
            <p className="sub">只给判断和依据；是否投入优化由企业自己决定，本报告不替你下命令</p>
          </div>
        </div>

        <div className="grid3">
          {b4.map((c) => (
            <div key={c.no} className="step-box">
              <h4>{c.title}</h4>
              <p>{c.detail}</p>
              <p className="sub" style={{ marginTop: 8 }}>
                依据：{c.basis}
              </p>
            </div>
          ))}
        </div>

        <div style={{ marginTop: 16, paddingTop: 14, borderTop: "1px solid var(--line)" }}>
          <div className="sub" style={{ marginBottom: 8 }}>
            报告到此为止即可满足诊断参考。若之后确实要落地优化，可把这份诊断转成正式工作台：会继承
            {" "}
            {report.inherited_summary.products_count} 个主推产品、
            {report.inherited_summary.competitors_count} 家同行、
            {report.inherited_summary.keywords_count} 个问法与
            {report.inherited_summary.facts_count} 条企业事实，不额外重复采集。
          </div>
          <button
            className="btn"
            disabled={converting || Boolean(report.is_official_workbench)}
            onClick={onConvertOfficial}
          >
            {report.is_official_workbench ? "已在正式工作台" : converting ? "正在继承数据..." : "可选：一键转正式工作台"}
          </button>
        </div>
      </div>
    </div>
  );
};