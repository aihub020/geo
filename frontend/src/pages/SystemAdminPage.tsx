import React, { useEffect, useState } from "react";
import {
  PlatformCatalogData,
  PlatformCatalogItem,
  SystemHealthData,
  fetchAdminOverview,
  fetchPlatformsCatalog,
  saveBannedWordsApi,
  savePlatformsCatalog,
} from "../services/workbenchApi";

interface SystemAdminPageProps {
  health: SystemHealthData | null;
  onRefreshHealth: () => Promise<void>;
  onNotify: (msg: string) => void;
}

export const SystemAdminPage: React.FC<SystemAdminPageProps> = ({
  health,
  onRefreshHealth,
  onNotify,
}) => {
  const [tab, setTab] = useState<"platforms" | "engines" | "banned" | "recipes">("platforms");
  const [catalog, setCatalog] = useState<PlatformCatalogData>({ categories: [], platforms: [] });
  const [bannedWords, setBannedWords] = useState<string[]>([]);
  const [newBannedWord, setNewBannedWord] = useState("");
  const [recipes, setRecipes] = useState<Record<string, unknown>>({});
  const [allowPaidAi, setAllowPaidAi] = useState(false);

  // 新增自定义平台表单
  const [newKey, setNewKey] = useState("");
  const [newName, setNewName] = useState("");
  const [newCat, setNewCat] = useState("media");
  const [newDomain, setNewDomain] = useState("");
  const [newAdvice, setNewAdvice] = useState("");

  async function loadAll() {
    try {
      const [catData, overview] = await Promise.all([fetchPlatformsCatalog(), fetchAdminOverview()]);
      setCatalog(catData);
      setBannedWords(overview.banned_words || []);
      setRecipes(overview.platform_preferences || {});
    } catch (err) {
      onNotify(`加载后台配置失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  useEffect(() => {
    void loadAll();
  }, []);

  async function handleAddPlatform(e: React.FormEvent) {
    e.preventDefault();
    if (!newKey.trim() || !newName.trim()) return;
    const next: PlatformCatalogItem = {
      key: newKey.trim(),
      name: newName.trim(),
      category: newCat,
      domain: newDomain.trim().toLowerCase(),
      cost_tag: "🟢 自定义行业平台",
      ai_affinity: "搜索引擎与综合 AI",
      login_wall: false,
      default_enabled: true,
      advice: newAdvice.trim() || "定期同步产品型号、参数表与官方联系方式。",
    };
    try {
      const saved = await savePlatformsCatalog({
        categories: catalog.categories,
        platforms: [...catalog.platforms, next],
      });
      setCatalog(saved);
      setNewKey("");
      setNewName("");
      setNewDomain("");
      setNewAdvice("");
      onNotify(`已将「${next.name}」加入全网平台字典并持久化保存！`);
    } catch (err) {
      onNotify(`保存平台失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleDeletePlatform(key: string) {
    const remaining = catalog.platforms.filter((p) => p.key !== key);
    try {
      const saved = await savePlatformsCatalog({
        categories: catalog.categories,
        platforms: remaining,
      });
      setCatalog(saved);
      onNotify("已从全网平台字典移除该平台。");
    } catch (err) {
      onNotify(`删除失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleSaveBannedWords(nextWords: string[]) {
    try {
      const res = await saveBannedWordsApi(nextWords);
      setBannedWords(res.banned_words);
      onNotify(`违禁词库已实时保存（共 ${res.count} 个词），内容生产车间已同步生效！`);
    } catch (err) {
      onNotify(`保存违禁词失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  const engines = health?.engines_health;

  return (
    <div className="fade-in">
      <div className="admin-banner">
        <div>
          <h2 style={{ margin: 0, fontSize: 22 }}>⚙️ 系统后台配置中心（操盘手专属控制塔）</h2>
          <div style={{ fontSize: 13, opacity: 0.9, marginTop: 4 }}>
            管理全网 25+ 平台字典、实时监测本地采集引擎健康灯、控制费用总闸门与广告法违禁词库
          </div>
        </div>
        <button className="btn" style={{ color: "#14202F" }} onClick={() => void onRefreshHealth()}>
          🔄 立即探活全部采集引擎
        </button>
      </div>

      <div className="tabs">
        <button className={tab === "platforms" ? "active" : ""} onClick={() => setTab("platforms")}>
          🌐 全网平台字典（{catalog.platforms.length}）
        </button>
        <button className={tab === "engines" ? "active" : ""} onClick={() => setTab("engines")}>
          🔌 采集引擎状态灯与费用闸门
        </button>
        <button className={tab === "banned" ? "active" : ""} onClick={() => setTab("banned")}>
          🚫 广告法违禁词库（{bannedWords.length}）
        </button>
        <button className={tab === "recipes" ? "active" : ""} onClick={() => setTab("recipes")}>
          📋 分平台内容规则配方
        </button>
      </div>

      {tab === "platforms" && (
        <div className="col">
          <div className="card">
            <div className="card-head">
              <div>
                <h2>新增自定义自媒体或行业垂直网站</h2>
                <p className="sub">添加后立即同步写入配置字典，全网阵地体检将自动探测该平台收录</p>
              </div>
            </div>
            <form onSubmit={(e) => void handleAddPlatform(e)} className="grid4">
              <input
                className="input"
                placeholder="唯一标识，如 chemnet"
                value={newKey}
                onChange={(e) => setNewKey(e.target.value)}
                required
              />
              <input
                className="input"
                placeholder="平台名称，如 中国化工网"
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                required
              />
              <input
                className="input"
                placeholder="主域名，如 chemnet.com"
                value={newDomain}
                onChange={(e) => setNewDomain(e.target.value)}
              />
              <div style={{ display: "flex", gap: 8 }}>
                <select className="select" value={newCat} onChange={(e) => setNewCat(e.target.value)}>
                  <option value="media">自媒体/社区</option>
                  <option value="b2b">B2B 平台</option>
                  <option value="search">搜索引擎</option>
                  <option value="wiki_registry">百科/工商</option>
                </select>
                <button className="btn primary" type="submit">
                  + 新增
                </button>
              </div>
            </form>
          </div>

          <div className="card">
            <div className="card-head">
              <h2>已配置的 5 大类全网平台矩阵（共 {catalog.platforms.length} 个）</h2>
            </div>
            <div style={{ overflowX: "auto" }}>
              <table className="tbl">
                <thead>
                  <tr>
                    <th>平台名称</th>
                    <th>所属分类</th>
                    <th>匹配域名</th>
                    <th>属性与 AI 生态</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {catalog.platforms.map((p) => (
                    <tr key={p.key}>
                      <td>
                        <b>{p.name}</b>
                        <div style={{ fontSize: 12, color: "var(--t3)" }}>{p.key}</div>
                      </td>
                      <td>
                        <span className="tag brand">{p.category}</span>
                      </td>
                      <td>{p.domain || "—"}</td>
                      <td style={{ fontSize: 13 }}>
                        <div>{p.cost_tag}</div>
                        <div style={{ color: "var(--t3)" }}>{p.ai_affinity}</div>
                      </td>
                      <td>
                        <button className="btn sm" onClick={() => void handleDeletePlatform(p.key)}>
                          移除
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {tab === "engines" && (
        <div className="col">
          <div className="card">
            <div className="card-head">
              <div>
                <h2>本地开源采集引擎真实探活状态</h2>
                <p className="sub">实时探测本地 Python 模块与容器 HTTP 端口，绝不伪造在线状态</p>
              </div>
              <button className="btn sm primary" onClick={() => void onRefreshHealth()}>
                重新探活
              </button>
            </div>
            <div className="grid3">
              {[
                { key: "crawl4ai", label: "网页动态深爬引擎（含无头浏览器）", data: engines?.crawl4ai },
                { key: "document_parser", label: "画册/PDF 表格与图片识别引擎", data: engines?.document_parser },
                { key: "searxng", label: "本地全网聚合搜索引擎（18080 端口）", data: engines?.searxng },
                { key: "changedetection", label: "同行网页改版监控服务（5000 端口）", data: engines?.changedetection },
                { key: "rsshub", label: "行业资讯与专栏订阅服务（1200 端口）", data: engines?.rsshub },
              ].map((item) => {
                const online = item.data?.status === "online";
                return (
                  <div key={item.key} className={`kpi ${online ? "ok" : "warn"}`}>
                    <div className="kpi-label">
                      <span>{item.label}</span>
                      <span className={`tag ${online ? "ok" : "danger"}`}>{online ? "在线" : "未启动"}</span>
                    </div>
                    <div style={{ fontSize: 13, color: "var(--t2)", marginTop: 10 }}>
                      协议备查：{item.data?.license || "开源"}
                    </div>
                    {!online && (
                      <div style={{ fontSize: 12, color: "var(--warn)", marginTop: 6 }}>
                        提示：启动本机 Docker Desktop 并运行 docker compose up -d searxng changedetection rsshub 即可上线。
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>

          <div className="card">
            <div className="card-head">
              <div>
                <h2>AI 费用安全总闸门</h2>
                <p className="sub">默认锁定为「免费网页实采模式」，严防未经确认消耗在线大模型费用</p>
              </div>
              <label className="switch">
                <input type="checkbox" checked={allowPaidAi} onChange={(e) => setAllowPaidAi(e.target.checked)} />
                <span className="slider" />
              </label>
            </div>
            <div className={`notice ${allowPaidAi ? "warn" : "ok"}`}>
              {allowPaidAi
                ? "🟠 已允许在「AI 监测与错漏排雷」中发起付费实测（每次仍须弹窗确认预估金额）。"
                : "🟢 当前处于「免费网页实采模式（默认）」：所有诊断、深爬、同行扒皮与词库挖掘均 0 API 费用。"}
            </div>
          </div>
        </div>
      )}

      {tab === "banned" && (
        <div className="card">
          <div className="card-head">
            <div>
              <h2>全局广告法绝对化禁用词库</h2>
              <p className="sub">增删后实时联动「分平台内容生产车间」的自动合规把关条</p>
            </div>
          </div>
          <div style={{ display: "flex", gap: 8, marginBottom: 16 }}>
            <input
              className="input"
              style={{ maxWidth: 320 }}
              placeholder="输入新违禁词，如：全网第一"
              value={newBannedWord}
              onChange={(e) => setNewBannedWord(e.target.value)}
            />
            <button
              className="btn primary"
              onClick={() => {
                const w = newBannedWord.trim();
                if (!w) return;
                setNewBannedWord("");
                void handleSaveBannedWords([...bannedWords, w]);
              }}
            >
              + 添加违禁词
            </button>
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            {bannedWords.map((w) => (
              <span key={w} className="tag danger" style={{ gap: 6 }}>
                {w}
                <button
                  style={{ color: "inherit", fontWeight: 800 }}
                  onClick={() => void handleSaveBannedWords(bannedWords.filter((x) => x !== w))}
                >
                  ×
                </button>
              </span>
            ))}
          </div>
        </div>
      )}

      {tab === "recipes" && (
        <div className="card">
          <div className="card-head">
            <div>
              <h2>分平台内容结构配方（内部操盘手参考）</h2>
              <p className="sub">读取自 config/platform_preferences.yaml，驱动各平台专属成品排版</p>
            </div>
          </div>
          <pre className="pre-box">{JSON.stringify(recipes, null, 2)}</pre>
        </div>
      )}
    </div>
  );
};
