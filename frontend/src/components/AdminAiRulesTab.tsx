import React, { useEffect, useState } from "react";
import { AiRulesPayload, PlatformRuleItem, fetchAiRulesApi, saveAiRulesApi } from "../services/systemAdminApi";

interface AdminAiRulesTabProps {
  onNotify: (msg: string) => void;
}

export const AdminAiRulesTab: React.FC<AdminAiRulesTabProps> = ({ onNotify }) => {
  const [rules, setRules] = useState<AiRulesPayload | null>(null);
  const [subTab, setSubTab] = useState<"platforms" | "weights" | "stance" | "audit">("platforms");
  const [saving, setSaving] = useState(false);
  const [selectedPlatIdx, setSelectedPlatIdx] = useState(0);

  useEffect(() => {
    void fetchAiRulesApi().then(setRules).catch((e) => onNotify(`加载规则失败：${String(e)}`));
  }, []);

  if (!rules) return <div className="card">正在加载 AI 算法规则与评分权重配置...</div>;

  const weightSum = Number(
    (
      rules.opportunity_weights.demand +
      rules.opportunity_weights.growth +
      rules.opportunity_weights.low_comp +
      rules.opportunity_weights.v_gap +
      rules.opportunity_weights.match
    ).toFixed(4)
  );

  async function handleSave(partial: Partial<AiRulesPayload>, label: string) {
    setSaving(true);
    try {
      const updated = await saveAiRulesApi(partial);
      setRules(updated);
      onNotify(`✅ ${label}已原子写入配置文件并实时生效！`);
    } catch (err) {
      onNotify(`保存失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setSaving(false);
    }
  }

  const activePlat: PlatformRuleItem | undefined = rules.platforms[selectedPlatIdx];

  function updatePlat(patch: Partial<PlatformRuleItem>) {
    if (!rules) return;
    const next = [...rules.platforms];
    next[selectedPlatIdx] = { ...next[selectedPlatIdx], ...patch };
    setRules({ ...rules, platforms: next });
  }

  return (
    <div className="col">
      <div className="tabs">
        <button className={subTab === "platforms" ? "active" : ""} onClick={() => setSubTab("platforms")}>
          🤖 6 大 AI 平台检索偏好与提示词 ({rules.platforms.length})
        </button>
        <button className={subTab === "weights" ? "active" : ""} onClick={() => setSubTab("weights")}>
          ⚖️ 评分权重、好抢词阈值与意向词库
        </button>
        <button className={subTab === "stance" ? "active" : ""} onClick={() => setSubTab("stance")}>
          🧭 正负推荐判定与拒答词库
        </button>
        <button className={subTab === "audit" ? "active" : ""} onClick={() => setSubTab("audit")}>
          🩺 体检扣分权重 ({rules.audit_rules.rules.length})
        </button>
      </div>

      {subTab === "platforms" && activePlat && (
        <div className="card">
          <div className="card-head">
            <div>
              <h2>各大 AI 平台检索偏好信源、格式禁忌与默认写作提示词</h2>
              <p className="sub">修改后实时写回 config/platform_preferences.yaml，驱动内容创作车间</p>
            </div>
            <button className="btn primary" disabled={saving} onClick={() => void handleSave({ platforms: rules.platforms }, "AI 平台检索与写作配方")}>
              {saving ? "保存中..." : "💾 保存全部平台规则"}
            </button>
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 14 }}>
            {rules.platforms.map((p, idx) => (
              <button key={p.key} className={`btn sm ${idx === selectedPlatIdx ? "primary" : ""}`} onClick={() => setSelectedPlatIdx(idx)}>
                {p.name}
              </button>
            ))}
          </div>
          <div className="grid2">
            <div className="field">
              <label>平台展示名称</label>
              <input className="input" value={activePlat.name} onChange={(e) => updatePlat({ name: e.target.value })} />
            </div>
            <div className="field">
              <label>内容格式要求（展示口径）</label>
              <input
                className="input"
                value={activePlat.content_archetype?.display_name || ""}
                onChange={(e) => updatePlat({ content_archetype: { ...activePlat.content_archetype, display_name: e.target.value } })}
              />
            </div>
            <div className="field">
              <label>检索偏好信源（每行一条）</label>
              <textarea
                className="input"
                rows={4}
                value={(activePlat.citation_preference?.high_priority_sources || []).join("\n")}
                onChange={(e) =>
                  updatePlat({
                    citation_preference: {
                      ...activePlat.citation_preference,
                      high_priority_sources: e.target.value.split("\n").map((s) => s.trim()).filter(Boolean),
                    },
                  })
                }
              />
            </div>
            <div className="field">
              <label>扣分禁忌 / 避免格式（每行一条）</label>
              <textarea
                className="input"
                rows={4}
                value={(activePlat.citation_preference?.avoid_formats || []).join("\n")}
                onChange={(e) =>
                  updatePlat({
                    citation_preference: {
                      ...activePlat.citation_preference,
                      avoid_formats: e.target.value.split("\n").map((s) => s.trim()).filter(Boolean),
                    },
                  })
                }
              />
            </div>
          </div>
          <div className="field" style={{ marginTop: 10 }}>
            <label>默认写作提示词 / 平台引用策略说明</label>
            <textarea
              className="input"
              rows={3}
              value={activePlat.default_prompt || activePlat.admin_manual?.why_ai_prefers || ""}
              onChange={(e) =>
                updatePlat({
                  default_prompt: e.target.value,
                  admin_manual: { ...activePlat.admin_manual, why_ai_prefers: e.target.value },
                })
              }
            />
          </div>
        </div>
      )}

      {subTab === "weights" && (
        <div className="card">
          <div className="card-head">
            <div>
              <h2>排名权重、好抢词分类阈值与购买意向分级词库</h2>
              <p className="sub">5 项机会评分权重之和须等于 1.00（当前合计：{weightSum}）</p>
            </div>
            <button
              className="btn primary"
              disabled={saving || Math.abs(weightSum - 1) > 0.001}
              onClick={() =>
                void handleSave(
                  {
                    opportunity_weights: rules.opportunity_weights,
                    position_decay: rules.position_decay,
                    quadrant_thresholds: rules.quadrant_thresholds,
                    intent_keywords: rules.intent_keywords,
                    invalid_keywords: rules.invalid_keywords,
                  },
                  "评分权重与意向词库"
                )
              }
            >
              {saving ? "保存中..." : "💾 保存权重与词库"}
            </button>
          </div>
          <div className="grid3" style={{ marginBottom: 14 }}>
            {(
              [
                ["demand", "需求热度权重"],
                ["growth", "增速权重"],
                ["low_comp", "低竞争权重"],
                ["v_gap", "曝光缺口权重"],
                ["match", "产品匹配度权重"],
              ] as const
            ).map(([k, label]) => (
              <div key={k} className="field">
                <label>{label}</label>
                <input
                  className="input"
                  type="number"
                  step="0.05"
                  min="0"
                  max="1"
                  value={rules.opportunity_weights[k]}
                  onChange={(e) =>
                    setRules({
                      ...rules,
                      opportunity_weights: { ...rules.opportunity_weights, [k]: Number(e.target.value) || 0 },
                    })
                  }
                />
              </div>
            ))}
            <div className="field">
              <label>排名位次衰减系数</label>
              <input
                className="input"
                type="number"
                step="0.05"
                min="0.1"
                max="1"
                value={rules.position_decay}
                onChange={(e) => setRules({ ...rules, position_decay: Number(e.target.value) || 0.9 })}
              />
            </div>
          </div>
          <div className="grid4" style={{ marginBottom: 14 }}>
            <div className="field">
              <label>好抢词可见度分界线</label>
              <input
                className="input"
                type="number"
                step="0.05"
                value={rules.quadrant_thresholds.visibility_mid}
                onChange={(e) => setRules({ ...rules, quadrant_thresholds: { ...rules.quadrant_thresholds, visibility_mid: Number(e.target.value) } })}
              />
            </div>
            <div className="field">
              <label>好抢词需求分界线</label>
              <input
                className="input"
                type="number"
                step="0.05"
                value={rules.quadrant_thresholds.demand_mid}
                onChange={(e) => setRules({ ...rules, quadrant_thresholds: { ...rules.quadrant_thresholds, demand_mid: Number(e.target.value) } })}
              />
            </div>
            <div className="field">
              <label>竞争集中度分界线</label>
              <input
                className="input"
                type="number"
                step="0.05"
                value={rules.quadrant_thresholds.hhi_mid}
                onChange={(e) => setRules({ ...rules, quadrant_thresholds: { ...rules.quadrant_thresholds, hhi_mid: Number(e.target.value) } })}
              />
            </div>
            <div className="field">
              <label>蓝海平均品牌数上限</label>
              <input
                className="input"
                type="number"
                step="0.1"
                value={rules.quadrant_thresholds.avg_brands_blue_ocean_max}
                onChange={(e) => setRules({ ...rules, quadrant_thresholds: { ...rules.quadrant_thresholds, avg_brands_blue_ocean_max: Number(e.target.value) } })}
              />
            </div>
          </div>
          <div className="grid2">
            <div className="field">
              <label>一级黄金采购词（逗号分隔）</label>
              <textarea
                className="input"
                rows={3}
                value={rules.intent_keywords.gold.join("，")}
                onChange={(e) => setRules({ ...rules, intent_keywords: { ...rules.intent_keywords, gold: e.target.value.split(/[,，]/).map((s) => s.trim()).filter(Boolean) } })}
              />
            </div>
            <div className="field">
              <label>二级工程选型词（逗号分隔）</label>
              <textarea
                className="input"
                rows={3}
                value={rules.intent_keywords.silver.join("，")}
                onChange={(e) => setRules({ ...rules, intent_keywords: { ...rules.intent_keywords, silver: e.target.value.split(/[,，]/).map((s) => s.trim()).filter(Boolean) } })}
              />
            </div>
            <div className="field">
              <label>三级无效科普词（逗号分隔）</label>
              <textarea
                className="input"
                rows={2}
                value={rules.intent_keywords.waste.join("，")}
                onChange={(e) => setRules({ ...rules, intent_keywords: { ...rules.intent_keywords, waste: e.target.value.split(/[,，]/).map((s) => s.trim()).filter(Boolean) } })}
              />
            </div>
            <div className="field">
              <label>无效词过滤黑名单（逗号分隔）</label>
              <textarea
                className="input"
                rows={2}
                value={rules.invalid_keywords.join("，")}
                onChange={(e) => setRules({ ...rules, invalid_keywords: e.target.value.split(/[,，]/).map((s) => s.trim()).filter(Boolean) })}
              />
            </div>
          </div>
        </div>
      )}

      {subTab === "stance" && (
        <div className="card">
          <div className="card-head">
            <div>
              <h2>正面推荐 / 负面报错 / 拒答判定词库</h2>
              <p className="sub">驱动实体提及立场判定与无效样本过滤</p>
            </div>
            <button
              className="btn primary"
              disabled={saving}
              onClick={() => void handleSave({ stance_keywords: rules.stance_keywords, refusal_keywords: rules.refusal_keywords }, "正负面与拒答词库")}
            >
              {saving ? "保存中..." : "💾 保存判定词库"}
            </button>
          </div>
          <div className="grid2">
            <div className="field">
              <label>正面推荐触发词（逗号分隔）</label>
              <textarea
                className="input"
                rows={3}
                value={rules.stance_keywords.recommend_keywords.join("，")}
                onChange={(e) => setRules({ ...rules, stance_keywords: { ...rules.stance_keywords, recommend_keywords: e.target.value.split(/[,，]/).map((s) => s.trim()).filter(Boolean) } })}
              />
            </div>
            <div className="field">
              <label>负面报错触发词（逗号分隔）</label>
              <textarea
                className="input"
                rows={3}
                value={rules.stance_keywords.negative_keywords.join("，")}
                onChange={(e) => setRules({ ...rules, stance_keywords: { ...rules.stance_keywords, negative_keywords: e.target.value.split(/[,，]/).map((s) => s.trim()).filter(Boolean) } })}
              />
            </div>
            <div className="field">
              <label>AI 拒答/无效样本判定词（逗号分隔）</label>
              <textarea
                className="input"
                rows={2}
                value={rules.refusal_keywords.join("，")}
                onChange={(e) => setRules({ ...rules, refusal_keywords: e.target.value.split(/[,，]/).map((s) => s.trim()).filter(Boolean) })}
              />
            </div>
          </div>
        </div>
      )}

      {subTab === "audit" && (
        <div className="card">
          <div className="card-head">
            <div>
              <h2>全网 6 维体检扣分权重规则（config/audit_rules.yaml）</h2>
              <p className="sub">直接调整各体检问题项的扣分权重与整改建议</p>
            </div>
            <button className="btn primary" disabled={saving} onClick={() => void handleSave({ audit_rules: rules.audit_rules }, "体检扣分权重")}>
              {saving ? "保存中..." : "💾 保存体检扣分规则"}
            </button>
          </div>
          <div style={{ maxHeight: 440, overflowY: "auto" }}>
            <table className="tbl">
              <thead>
                <tr>
                  <th>问题码</th><th>问题标题</th><th>严重度</th><th style={{ width: 90 }}>扣分</th><th>整改建议</th>
                </tr>
              </thead>
              <tbody>
                {rules.audit_rules.rules.map((r, idx) => (
                  <tr key={r.code}>
                    <td style={{ fontSize: 12 }}><code>{r.code}</code></td>
                    <td><b>{r.title}</b></td>
                    <td>
                      <select
                        className="select"
                        value={r.severity}
                        onChange={(e) => {
                          const next = [...rules.audit_rules.rules];
                          next[idx] = { ...r, severity: e.target.value as typeof r.severity };
                          setRules({ ...rules, audit_rules: { ...rules.audit_rules, rules: next } });
                        }}
                      >
                        <option value="critical">严重</option>
                        <option value="high">高</option>
                        <option value="medium">中</option>
                        <option value="low">低</option>
                      </select>
                    </td>
                    <td>
                      <input
                        className="input"
                        type="number"
                        min="0"
                        max="100"
                        value={r.deduction}
                        onChange={(e) => {
                          const next = [...rules.audit_rules.rules];
                          next[idx] = { ...r, deduction: Number(e.target.value) || 0 };
                          setRules({ ...rules, audit_rules: { ...rules.audit_rules, rules: next } });
                        }}
                      />
                    </td>
                    <td>
                      <input
                        className="input"
                        value={r.recommendation}
                        onChange={(e) => {
                          const next = [...rules.audit_rules.rules];
                          next[idx] = { ...r, recommendation: e.target.value };
                          setRules({ ...rules, audit_rules: { ...rules.audit_rules, rules: next } });
                        }}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
