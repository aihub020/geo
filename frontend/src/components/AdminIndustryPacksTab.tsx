import React, { useEffect, useState } from "react";
import {
  IndustryPackFull,
  createIndustryPackApi,
  fetchSystemIndustryPacksApi,
  updateIndustryPackApi,
} from "../services/systemAdminApi";

interface AdminIndustryPacksTabProps {
  onNotify: (msg: string) => void;
}

const TEMPLATE_PACK: IndustryPackFull = {
  pack_id: "",
  name: "",
  version: "1.0.0",
  description: "",
  benchmark_enterprise: {},
  entity_anchors: { cas_numbers: [], grade_patterns: [], standards: [], major_origins: [] },
  seed_keywords: { products: ["核心产品"], processes: [], applications: ["工业应用"] },
  units: {
    custom_definitions: [],
    nonlinear_conversions: {},
    key_parameters: [{ name: "核心指标", canonical_unit: "percent", aliases: [], tolerance: 0.05 }],
  },
  platforms: { b2b: [], media_and_associations: [], wiki_and_registry: [] },
  question_templates: {
    selection: ["{application}应该选什么型号的{product}？"],
    comparison: ["不同产地的{product}在{application}上有什么差异？"],
    troubleshooting: ["{application}使用{product}常见问题怎么解决？"],
    supplier: ["国内{product}靠谱的源头厂家有哪些？"],
    pricing: ["{product}一吨大概多少钱？"],
    compliance: ["出口{product}需要哪些资质证书？"],
  },
  signal_sources: { openalex_queries: [], policy_watch_keywords: [], rsshub_routes: [], suggest_seed_queries: [], changedetection_tags: [] },
};

export const AdminIndustryPacksTab: React.FC<AdminIndustryPacksTabProps> = ({ onNotify }) => {
  const [packs, setPacks] = useState<IndustryPackFull[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [draft, setDraft] = useState<IndustryPackFull | null>(null);
  const [isNew, setIsNew] = useState(false);
  const [saving, setSaving] = useState(false);

  async function loadPacks(selectId?: string) {
    try {
      const list = await fetchSystemIndustryPacksApi();
      setPacks(list);
      const target = list.find((p) => p.pack_id === (selectId || selectedId)) || list[0];
      if (target) {
        setSelectedId(target.pack_id);
        setDraft(structuredClone(target));
        setIsNew(false);
      }
    } catch (err) {
      onNotify(`加载行业包失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  useEffect(() => {
    void loadPacks();
  }, []);

  async function handleSave() {
    if (!draft) return;
    setSaving(true);
    try {
      if (isNew) {
        const created = await createIndustryPackApi(draft);
        await loadPacks(created.pack_id);
        onNotify(`✅ 已新建行业包「${created.name}」！`);
      } else {
        const updated = await updateIndustryPackApi(draft.pack_id, draft);
        await loadPacks(updated.pack_id);
        onNotify(`✅ 行业包「${updated.name}」配置已保存并热刷新！`);
      }
    } catch (err) {
      onNotify(`保存失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="card">
      <div className="card-head">
        <div>
          <h2>📦 行业模板与全局客户问题母库</h2>
          <p className="sub">在线新建或编辑行业种子词、核心技术指标与单位容差、换算规则及客户问题模板</p>
        </div>
        <div className="actions">
          <select
            className="select"
            style={{ width: 220 }}
            value={isNew ? "__new__" : selectedId}
            onChange={(e) => {
              const found = packs.find((p) => p.pack_id === e.target.value);
              if (found) {
                setIsNew(false);
                setSelectedId(found.pack_id);
                setDraft(structuredClone(found));
              }
            }}
          >
            {packs.map((p) => (
              <option key={p.pack_id} value={p.pack_id}>{p.name} ({p.pack_id})</option>
            ))}
          </select>
          <button
            className="btn"
            onClick={() => {
              setIsNew(true);
              setDraft(structuredClone(TEMPLATE_PACK));
            }}
          >
            + 新建行业包
          </button>
          {draft && (
            <button className="btn primary" disabled={saving} onClick={() => void handleSave()}>
              {saving ? "保存中..." : "💾 保存行业包"}
            </button>
          )}
        </div>
      </div>

      {draft && (
        <div className="col">
          <div className="grid3">
            <div className="field">
              <label>行业包标识（小写字母/数字/下划线）</label>
              <input
                className="input"
                disabled={!isNew}
                value={draft.pack_id}
                onChange={(e) => setDraft({ ...draft, pack_id: e.target.value })}
                placeholder="如：pump_valve"
              />
            </div>
            <div className="field">
              <label>行业名称</label>
              <input
                className="input"
                value={draft.name}
                onChange={(e) => setDraft({ ...draft, name: e.target.value })}
                placeholder="如：工业泵阀与流体装备"
              />
            </div>
            <div className="field">
              <label>版本号</label>
              <input className="input" value={draft.version} onChange={(e) => setDraft({ ...draft, version: e.target.value })} />
            </div>
          </div>

          <div className="field">
            <label>行业简介</label>
            <input className="input" value={draft.description} onChange={(e) => setDraft({ ...draft, description: e.target.value })} />
          </div>

          <div className="grid3">
            <div className="field">
              <label>核心产品种子词（每行一个）</label>
              <textarea
                className="input"
                rows={4}
                value={draft.seed_keywords.products.join("\n")}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    seed_keywords: { ...draft.seed_keywords, products: e.target.value.split("\n").map((s) => s.trim()).filter(Boolean) },
                  })
                }
              />
            </div>
            <div className="field">
              <label>工艺/加工种子词（每行一个）</label>
              <textarea
                className="input"
                rows={4}
                value={(draft.seed_keywords.processes || []).join("\n")}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    seed_keywords: { ...draft.seed_keywords, processes: e.target.value.split("\n").map((s) => s.trim()).filter(Boolean) },
                  })
                }
              />
            </div>
            <div className="field">
              <label>下游应用场景词（每行一个）</label>
              <textarea
                className="input"
                rows={4}
                value={draft.seed_keywords.applications.join("\n")}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    seed_keywords: { ...draft.seed_keywords, applications: e.target.value.split("\n").map((s) => s.trim()).filter(Boolean) },
                  })
                }
              />
            </div>
          </div>

          <div>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
              <b>核心技术指标与单位容差 ({draft.units.key_parameters.length})</b>
              <button
                className="btn sm"
                onClick={() =>
                  setDraft({
                    ...draft,
                    units: {
                      ...draft.units,
                      key_parameters: [
                        ...draft.units.key_parameters,
                        { name: "新指标", canonical_unit: "percent", aliases: [], tolerance: 0.05 },
                      ],
                    },
                  })
                }
              >
                + 新增指标
              </button>
            </div>
            <table className="tbl">
              <thead>
                <tr><th>指标名称</th><th>标准单位</th><th>别名（逗号分隔）</th><th>比对容差</th><th>操作</th></tr>
              </thead>
              <tbody>
                {draft.units.key_parameters.map((kp, idx) => (
                  <tr key={idx}>
                    <td>
                      <input
                        className="input"
                        value={kp.name}
                        onChange={(e) => {
                          const next = [...draft.units.key_parameters];
                          next[idx] = { ...kp, name: e.target.value };
                          setDraft({ ...draft, units: { ...draft.units, key_parameters: next } });
                        }}
                      />
                    </td>
                    <td>
                      <input
                        className="input"
                        value={kp.canonical_unit}
                        onChange={(e) => {
                          const next = [...draft.units.key_parameters];
                          next[idx] = { ...kp, canonical_unit: e.target.value };
                          setDraft({ ...draft, units: { ...draft.units, key_parameters: next } });
                        }}
                      />
                    </td>
                    <td>
                      <input
                        className="input"
                        value={kp.aliases.join("，")}
                        onChange={(e) => {
                          const next = [...draft.units.key_parameters];
                          next[idx] = { ...kp, aliases: e.target.value.split(/[,，]/).map((s) => s.trim()).filter(Boolean) };
                          setDraft({ ...draft, units: { ...draft.units, key_parameters: next } });
                        }}
                      />
                    </td>
                    <td style={{ width: 100 }}>
                      <input
                        className="input"
                        type="number"
                        step="0.01"
                        min="0.01"
                        max="0.99"
                        value={kp.tolerance}
                        onChange={(e) => {
                          const next = [...draft.units.key_parameters];
                          next[idx] = { ...kp, tolerance: Number(e.target.value) || 0.05 };
                          setDraft({ ...draft, units: { ...draft.units, key_parameters: next } });
                        }}
                      />
                    </td>
                    <td>
                      <button
                        className="btn sm danger"
                        disabled={draft.units.key_parameters.length <= 1}
                        onClick={() => {
                          const next = draft.units.key_parameters.filter((_, i) => i !== idx);
                          setDraft({ ...draft, units: { ...draft.units, key_parameters: next } });
                        }}
                      >
                        删除
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="grid2">
            {(
              [
                ["selection", "选型类客户问题母版"],
                ["comparison", "对比替代类问题母版"],
                ["troubleshooting", "工况排障类问题母版"],
                ["supplier", "找厂寻源类问题母版"],
                ["pricing", "价格行情类问题母版"],
                ["compliance", "资质标准类问题母版"],
              ] as const
            ).map(([k, label]) => (
              <div key={k} className="field">
                <label>{label}（每行一条）</label>
                <textarea
                  className="input"
                  rows={2}
                  value={(draft.question_templates[k] || []).join("\n")}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      question_templates: {
                        ...draft.question_templates,
                        [k]: e.target.value.split("\n").map((s) => s.trim()).filter(Boolean),
                      },
                    })
                  }
                />
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
