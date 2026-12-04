import React, { useEffect, useState } from "react";
import { API_ENDPOINTS } from "../config/apiConfig";
import { requestApiJson } from "../services/apiClient";
import {
  DocChunkItem,
  SourceDocItem,
  fetchDocumentChunksApi,
  fetchWorkspaceDocumentsApi,
  updateFactCardApi,
} from "../services/factBrainApi";

interface FactRowLite {
  id: string;
  category: string;
  subject: string;
  attribute: string;
  raw_value: string;
  unit?: string | null;
  source_doc_id?: string;
  source_excerpt?: string | null;
  status: string;
}

interface BrainDocVerifyTabProps {
  workspaceId: string;
  workspaceName: string;
  facts: FactRowLite[];
  onReloadFacts: () => Promise<void>;
  onNotify: (msg: string) => void;
}

export const BrainDocVerifyTab: React.FC<BrainDocVerifyTabProps> = ({
  workspaceId,
  workspaceName,
  facts,
  onReloadFacts,
  onNotify,
}) => {
  const [docs, setDocs] = useState<SourceDocItem[]>([]);
  const [selectedDocId, setSelectedDocId] = useState<string>("");
  const [chunks, setChunks] = useState<DocChunkItem[]>([]);
  const [uploading, setUploading] = useState(false);

  async function loadDocs(selectId?: string) {
    try {
      const list = await fetchWorkspaceDocumentsApi(workspaceId);
      setDocs(list || []);
      const targetId = selectId || selectedDocId || list[0]?.id || "";
      if (targetId) {
        setSelectedDocId(targetId);
        const res = await fetchDocumentChunksApi(workspaceId, targetId);
        setChunks(res.chunks || []);
      }
    } catch {
      setDocs([]);
    }
  }

  useEffect(() => {
    void loadDocs();
  }, [workspaceId]);

  async function handleSelectDoc(docId: string) {
    setSelectedDocId(docId);
    try {
      const res = await fetchDocumentChunksApi(workspaceId, docId);
      setChunks(res.chunks || []);
    } catch {
      setChunks([]);
    }
  }

  async function handleUploadDoc(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    try {
      const form = new FormData();
      form.append("file", file);
      const uploaded = await requestApiJson<{ id: string; filename: string }>(
        API_ENDPOINTS.workspaceDocumentUpload(workspaceId),
        { method: "POST", body: form },
        60000
      );
      await requestApiJson(API_ENDPOINTS.documentParse(uploaded.id), { method: "POST" }, 60000);
      await Promise.all([loadDocs(uploaded.id), onReloadFacts()]);
      onNotify(`已上传并分段解析「${uploaded.filename}」，可左右对照勾选入库！`);
    } catch (err) {
      onNotify(`画册识别提示：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setUploading(false);
    }
  }

  async function handleExtractChunkToFact(chunk: DocChunkItem) {
    try {
      await requestApiJson(API_ENDPOINTS.workspaceFacts(workspaceId), {
        method: "POST",
        body: JSON.stringify({
          category: chunk.kind === "table" ? "product_spec" : "company_profile",
          subject: workspaceName,
          attribute: chunk.title.slice(0, 60),
          raw_value: chunk.text.slice(0, 300),
          source_doc_id: selectedDocId || undefined,
          source_page: chunk.page,
          source_excerpt: chunk.text.slice(0, 200),
          status: "verified",
        }),
      });
      await onReloadFacts();
      onNotify(`已从「${chunk.title}」提取并核验入库！`);
    } catch (err) {
      onNotify(`提取失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleVerifyFact(factId: string) {
    try {
      await updateFactCardApi(workspaceId, factId, { status: "verified" });
      await onReloadFacts();
      onNotify("已核验入库，可用于全平台内容创作！");
    } catch (err) {
      onNotify(`核验失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  const docFacts = selectedDocId
    ? facts.filter((f) => f.source_doc_id === selectedDocId)
    : facts;

  return (
    <div className="compare-2">
      <div className="card">
        <div className="card-head">
          <div>
            <h2>左侧：已上传画册 / 文档与原文分段</h2>
            <p className="sub">支持 PDF、Word、TXT，按标题段落与参数表格自动切分保留原文片段</p>
          </div>
        </div>
        <div style={{ marginBottom: 12 }}>
          <input type="file" accept=".pdf,.docx,.txt,.md" disabled={uploading} onChange={(e) => void handleUploadDoc(e)} />
          {uploading && <div className="notice info" style={{ marginTop: 8 }}>正在本地分段识别文档文字与表格...</div>}
        </div>
        {docs.length > 0 && (
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 12 }}>
            {docs.map((d) => (
              <button
                key={d.id}
                className={`btn sm ${d.id === selectedDocId ? "primary" : ""}`}
                onClick={() => void handleSelectDoc(d.id)}
              >
                📄 {d.filename} ({d.chunk_count ?? 0}段 / {d.fact_count}条)
              </button>
            ))}
          </div>
        )}
        <div style={{ maxHeight: 420, overflowY: "auto", display: "flex", flexDirection: "column", gap: 8 }}>
          {chunks.length === 0 ? (
            <div className="notice info">上传并解析文档后，此处将按段落与表格展示原文切片。</div>
          ) : (
            chunks.map((c) => (
              <div key={c.chunk_id} className="step-box" style={{ background: "#fff", padding: 10 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 4 }}>
                  <span className="tag brand">{c.kind === "table" ? "📊 参数表" : "📝 段落"} · {c.title}</span>
                  <button className="btn sm primary" onClick={() => void handleExtractChunkToFact(c)}>
                    + 一键提取入库
                  </button>
                </div>
                <pre style={{ margin: 0, fontSize: 12, whiteSpace: "pre-wrap", color: "var(--t2)" }}>{c.text}</pre>
              </div>
            ))
          )}
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <div>
            <h2>右侧：识别入库核对清单（{docFacts.length} 条）</h2>
            <p className="sub">草稿参数可一键核验入库，已核验参数可直接被内容生产车间调用</p>
          </div>
        </div>
        <div style={{ maxHeight: 500, overflowY: "auto" }}>
          {docFacts.length === 0 ? (
            <div className="notice info">当前文档暂无关联参数，请从左侧原文段落点击「一键提取入库」。</div>
          ) : (
            <table className="tbl">
              <thead>
                <tr><th>型号/对象</th><th>指标</th><th>数值</th><th>状态</th><th>操作</th></tr>
              </thead>
              <tbody>
                {docFacts.map((f) => (
                  <tr key={f.id}>
                    <td><b>{f.subject}</b></td>
                    <td>{f.attribute}</td>
                    <td>{f.raw_value} {f.unit || ""}</td>
                    <td>
                      <span className={`tag ${f.status === "client_signed" ? "ok" : f.status === "verified" ? "brand" : "warn"}`}>
                        {f.status === "client_signed" ? "客户已签收" : f.status === "verified" ? "已核验" : "待核验"}
                      </span>
                    </td>
                    <td>
                      {f.status === "draft" && (
                        <button className="btn sm primary" onClick={() => void handleVerifyFact(f.id)}>✓ 核验入库</button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </div>
  );
};
