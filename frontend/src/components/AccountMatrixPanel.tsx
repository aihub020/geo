import React, { useEffect, useState } from "react";
import {
  type AccountMatrixItem,
  addAccountMatrixApi,
  deleteAccountMatrixApi,
  fetchAccountMatrixApi,
  updateAccountMatrixApi,
} from "../services/contentStudioApi";

interface Props {
  workspaceId: string;
  onNotify: (msg: string) => void;
}

export const AccountMatrixPanel: React.FC<Props> = ({ workspaceId, onNotify }) => {
  const [items, setItems] = useState<AccountMatrixItem[]>([]);
  const [name, setName] = useState("");
  const [platform, setPlatform] = useState("zhihu");
  const [accountRole, setAccountRole] = useState<"official" | "observer">("observer");
  const [persona, setPersona] = useState<"official_brand" | "tech_engineer" | "procurement_advisor">("tech_engineer");
  const [createdDate, setCreatedDate] = useState(new Date().toISOString().slice(0, 10));
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);

  async function loadList() {
    try {
      const list = await fetchAccountMatrixApi(workspaceId);
      setItems(list || []);
    } catch {
      // ignore
    }
  }

  useEffect(() => {
    void loadList();
  }, [workspaceId]);

  async function handleAdd(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    setSaving(true);
    try {
      await addAccountMatrixApi(workspaceId, {
        name: name.trim(),
        platform,
        account_role: accountRole,
        persona: accountRole === "official" ? "official_brand" : persona,
        created_date: createdDate,
        notes: notes.trim(),
      });
      setName("");
      setNotes("");
      await loadList();
      onNotify("已新增账号到「账号矩阵清单」，创作页可随时切换该账号视角！");
    } catch (err) {
      onNotify(`新增账号失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setSaving(false);
    }
  }

  async function handleLogPublish(acc: AccountMatrixItem) {
    const title = window.prompt(`为「${acc.name}」登记一条日常发布记录（输入文章/视频标题）：`, "");
    if (!title || !title.trim()) return;
    const url = window.prompt("发布链接（选填，https://...）：", "") || "";
    try {
      await updateAccountMatrixApi(workspaceId, acc.id, {
        add_publish_record: { title: title.trim(), url: url.trim() },
      });
      await loadList();
      onNotify("已登记发布记录，系统将自动监控观察号与官方号 24 小时错峰间隔！");
    } catch (err) {
      onNotify(`登记失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleDelete(accountId: string) {
    try {
      await deleteAccountMatrixApi(workspaceId, accountId);
      await loadList();
      onNotify("已移除该矩阵账号。");
    } catch (err) {
      onNotify(`删除失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  return (
    <div className="col">
      <div className="card">
        <div className="card-head">
          <div>
            <h2>👥 「1 个官方号 + N 个行业观察号」账号矩阵清单</h2>
            <p className="sub">
              区分官方主体号与第三方观察号，自动追踪建号天数（未满 7 天触发养号防限流提醒）与 24 小时错峰发布间隔
            </p>
          </div>
        </div>

        <form onSubmit={(e) => void handleAdd(e)} style={{ display: "grid", gap: 10 }}>
          <div className="grid2">
            <div className="field">
              <label>账号名称</label>
              <input
                className="input"
                placeholder="例如：老李聊工业选型（知乎观察号）"
                value={name}
                onChange={(e) => setName(e.target.value)}
                required
              />
            </div>
            <div className="field">
              <label>所属平台</label>
              <select className="select" value={platform} onChange={(e) => setPlatform(e.target.value)}>
                <option value="zhihu">知乎</option>
                <option value="wechat_mp">微信公众号</option>
                <option value="douyin">抖音</option>
                <option value="weixin_video">微信视频号</option>
                <option value="toutiao">今日头条</option>
                <option value="xiaohongshu">小红书</option>
                <option value="baijiahao">百家号</option>
              </select>
            </div>
          </div>

          <div className="grid2">
            <div className="field">
              <label>账号角色与人设视角</label>
              <div style={{ display: "flex", gap: 8 }}>
                <select
                  className="select"
                  value={accountRole}
                  onChange={(e) => setAccountRole(e.target.value as "official" | "observer")}
                >
                  <option value="observer">行业观察号（第三方客观）</option>
                  <option value="official">官方主体号（权威发布）</option>
                </select>
                {accountRole === "observer" && (
                  <select
                    className="select"
                    value={persona}
                    onChange={(e) =>
                      setPersona(e.target.value as "tech_engineer" | "procurement_advisor")
                    }
                  >
                    <option value="tech_engineer">技术工程师视角</option>
                    <option value="procurement_advisor">采购选型顾问视角</option>
                  </select>
                )}
              </div>
            </div>
            <div className="field">
              <label>建号日期（用于 7 天养号防封检测）</label>
              <input
                className="input"
                type="date"
                value={createdDate}
                onChange={(e) => setCreatedDate(e.target.value)}
              />
            </div>
          </div>

          <div style={{ display: "flex", gap: 8 }}>
            <input
              className="input"
              placeholder="备注说明（选填，例如：专注一线工况对比，不留联系方式）"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
            />
            <button className="btn primary" type="submit" disabled={saving}>
              {saving ? "保存中..." : "+ 添加到账号矩阵"}
            </button>
          </div>
        </form>
      </div>

      <div className="card">
        <table className="tbl">
          <thead>
            <tr>
              <th>账号名称 / 平台</th>
              <th>角色与人设</th>
              <th>建号日期 / 养号状态</th>
              <th>日常发布记录</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            {items.map((acc) => (
              <tr key={acc.id}>
                <td>
                  <b>{acc.name}</b>
                  <div style={{ fontSize: 11, color: "var(--t3)" }}>{acc.platform}</div>
                </td>
                <td>
                  <span className={`tag ${acc.account_role === "official" ? "brand" : "ok"}`}>
                    {acc.persona_label}
                  </span>
                </td>
                <td style={{ fontSize: 12 }}>
                  <div>{acc.created_date}（已建号 {acc.account_age_days} 天）</div>
                  {acc.is_warmup_restricted ? (
                    <span className="tag danger" style={{ marginTop: 4 }}>⚠️ 养号期 &lt;7天 · 建议纯干货</span>
                  ) : (
                    <span className="tag ok" style={{ marginTop: 4 }}>✅ 可正常发布</span>
                  )}
                  {acc.stagger_warning && (
                    <div style={{ color: "#b45309", fontSize: 11, marginTop: 4 }}>{acc.stagger_warning}</div>
                  )}
                </td>
                <td style={{ fontSize: 12 }}>
                  {acc.publish_records.length > 0 ? (
                    <div>
                      最近：{acc.publish_records[0].title.slice(0, 22)}（共 {acc.publish_records.length} 条）
                    </div>
                  ) : (
                    <span style={{ color: "var(--t3)" }}>暂无发布记录</span>
                  )}
                </td>
                <td>
                  <div className="actions" style={{ gap: 6 }}>
                    <button className="btn sm" onClick={() => void handleLogPublish(acc)}>
                      + 记一次发布
                    </button>
                    {acc.id !== "official-default" && (
                      <button className="btn sm danger" onClick={() => void handleDelete(acc.id)}>
                        删除
                      </button>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};
