import { useCallback, useEffect, useRef, useState } from "react";
import { api, apiForm } from "./api.js";
import Toast from "./Toast.jsx";
import { summarizeDocuments, documentError } from "./knowledgeStatus.js";

const statusLabels = {
  pending: "排队中",
  parsing: "解析中",
  embedding: "索引中",
  ready: "就绪",
  failed: "失败",
};

export default function KnowledgeAdminPanel() {
  const [visibility, setVisibility] = useState("public");
  const [documents, setDocuments] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [file, setFile] = useState(null);
  const [form, setForm] = useState({
    doc_type: "policy",
    version: "v1",
    is_active: true,
    effective_from: "",
    effective_to: "",
  });
  const fileRef = useRef(null);
  const summary = summarizeDocuments(documents);
  const closeNotice = useCallback(() => setNotice(""), []);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await api(
        `/api/admin/knowledge/documents?visibility=${encodeURIComponent(visibility)}&page_size=100`,
      );
      setDocuments(data.items || []);
      setTotal(data.total || 0);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [visibility]);

  useEffect(() => {
    load();
  }, [load]);

  async function upload(event) {
    event.preventDefault();
    if (busy || !file) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const body = new FormData();
      body.append("file", file);
      body.append("visibility", visibility);
      body.append("doc_type", form.doc_type || "general");
      body.append("version", form.version || "v1");
      body.append("is_active", String(form.is_active));
      if (form.effective_from) body.append("effective_from", form.effective_from);
      if (form.effective_to) body.append("effective_to", form.effective_to);
      await apiForm("/api/admin/knowledge/documents", body);
      setFile(null);
      if (fileRef.current) fileRef.current.value = "";
      setNotice("文档已上传，后台正在解析/索引；稍后刷新查看状态。");
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function remove(document) {
    if (busy) return;
    if (!window.confirm(`删除「${document.filename}」？会同时删除向量和原文件。`)) return;
    setBusy(true);
    setError("");
    try {
      await api(`/api/admin/knowledge/documents/${document.id}`, { method: "DELETE" });
      setNotice("文档已删除。");
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function reindex(document) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await api(`/api/admin/knowledge/documents/${document.id}/reindex`, {
        method: "POST",
      });
      setNotice("索引已重建。");
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="knowledge-admin">
      <Toast message={notice} onClose={closeNotice} />
      <div className="knowledge-admin-head">
        <div>
          <h3>知识库</h3>
          <p className="muted">
            公开库给客户 Agent 检索；内部库只给客服工作台。上传/删除/重建索引都会记录审计。
          </p>
        </div>
        <button className="text-button" onClick={load} disabled={loading || busy}>刷新</button>
      </div>

      <nav className="ops-tabs knowledge-tabs" aria-label="知识库可见范围">
        <button className={visibility === "public" ? "active" : ""} onClick={() => setVisibility("public")}>公开知识</button>
        <button className={visibility === "internal" ? "active" : ""} onClick={() => setVisibility("internal")}>内部知识</button>
      </nav>

      <form className="panel-card knowledge-upload" onSubmit={upload}>
        <h4>上传文档到{visibility === "public" ? "公开库" : "内部库"}</h4>
        <div className="knowledge-upload-grid">
          <label>
            文件
            <input
              ref={fileRef}
              type="file"
              accept=".pdf,.txt,.md,.csv,.json,.docx,.xlsx"
              onChange={(event) => setFile(event.target.files?.[0] || null)}
              required
            />
          </label>
          <label>
            类型
            <input value={form.doc_type} onChange={(event) => setForm((old) => ({ ...old, doc_type: event.target.value }))} />
          </label>
          <label>
            版本
            <input value={form.version} onChange={(event) => setForm((old) => ({ ...old, version: event.target.value }))} />
          </label>
          <label>
            生效时间（可选）
            <input type="datetime-local" value={form.effective_from} onChange={(event) => setForm((old) => ({ ...old, effective_from: event.target.value }))} />
          </label>
          <label>
            失效时间（可选）
            <input type="datetime-local" value={form.effective_to} onChange={(event) => setForm((old) => ({ ...old, effective_to: event.target.value }))} />
          </label>
          <label className="knowledge-active">
            <input type="checkbox" checked={form.is_active} onChange={(event) => setForm((old) => ({ ...old, is_active: event.target.checked }))} />
            启用
          </label>
        </div>
        <div className="after-sales-actions">
          <button className="primary" disabled={busy || !file}>上传并索引</button>
          <span className="muted">支持 md/txt/pdf/csv/json/docx/xlsx，最大 20MB</span>
        </div>
      </form>

      {error && <p className="error" role="alert">{error}</p>}
      <div className="knowledge-summary">
        <span>共 <strong>{summary.total}</strong> 篇</span>
        <span className="ok">就绪 <strong>{summary.ready}</strong></span>
        <span>处理中 <strong>{summary.processing}</strong></span>
        <span className={summary.failed ? "bad" : ""}>失败 <strong>{summary.failed}</strong></span>
      </div>
      {loading ? <p className="muted">正在加载知识文档...</p> : (
        <>
          <p className="muted">共 {total} 篇（{visibility === "public" ? "公开" : "内部"}）</p>
          <div className="admin-table-wrap">
            <table className="admin-table">
              <thead>
                <tr>
                  {["文件名", "类型", "版本", "状态", "Chunks", "创建时间", "操作"].map((header) => <th key={header}>{header}</th>)}
                </tr>
              </thead>
              <tbody>
                {documents.map((document) => (
                  <tr key={document.id}>
                    <td>{document.filename}</td>
                    <td>{document.doc_type}</td>
                    <td>{document.version}</td>
                    <td title={documentError(document)}>
                      <span className={document.status === "failed" ? "error" : ""}>{statusLabels[document.status] || document.status}</span>
                      {document.status === "failed" && documentError(document) && <span className="muted"> · {documentError(document)}</span>}
                    </td>
                    <td>{document.chunk_count ?? 0}</td>
                    <td>{document.created_at ? new Date(document.created_at).toLocaleString("zh-CN") : "—"}</td>
                    <td>
                      <button className="text-button" disabled={busy} onClick={() => reindex(document)}>重建索引</button>
                      <button className="text-button" disabled={busy} onClick={() => remove(document)}>删除</button>
                    </td>
                  </tr>
                ))}
                {documents.length === 0 && (
                  <tr><td colSpan="7" className="muted">暂无文档</td></tr>
                )}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
