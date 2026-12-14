import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api.js";
import { createRequestGuard, resolveRows } from "./adminData.js";
import Toast from "./Toast.jsx";
import KnowledgeAdminPanel from "./KnowledgeAdminPanel.jsx";

const tabs = { overview: "概览", users: "账号", knowledge: "知识库", refunds: "退款记录", runs: "运行记录", audit: "操作审计" };
const roleLabels = { user: "用户", agent: "客服", admin: "管理员" };
const statusLabels = {
  pending_review: "待审核",
  approved: "已批准",
  rejected: "已拒绝",
  completed: "已完成",
  cancelled: "已撤回",
};
const ticketStatusLabels = {
  pending: "待处理",
  processing: "处理中",
  resolved: "已解决",
  rejected: "已拒绝",
  cancelled: "已撤回",
};
const kindLabels = { account: "账号", role: "角色", knowledge: "知识库", compliance: "合规", node: "节点", tool: "工具", model: "模型", business: "售后业务" };
const actionLabels = {
  user_created: "创建账号",
  user_updated: "编辑账号",
  user_deleted: "删除账号",
  user_disabled: "停用账号",
  internal_search: "内部知识搜索",
  document_uploaded: "上传知识",
  document_deleted: "删除知识",
  document_reindexed: "重建知识索引",
  role_changed: "角色变更",
  refund_requested: "申请退款",
  refund_cancelled: "撤回退款",
  information_submitted: "补充信息",
  approve: "批准",
  reject: "拒绝",
  need_info: "要求补充",
};
const outcomeLabels = { success: "成功", error: "失败", fallback: "降级", interrupted: "中断" };
const sourceLabels = { unified: "统一登录", provisioned: "预置", local: "本地" };

function formatTime(value) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString("zh-CN");
}

const auditKinds = [
  ["", "全部"],
  ["account", "账号变更"],
  ["role", "角色变更"],
  ["knowledge", "内部知识搜索"],
  ["compliance", "合规命中"],
  ["node", "节点"],
  ["tool", "工具"],
  ["model", "模型调用"],
  ["business", "售后业务"],
];

const tableHeaders = {
  users: ["用户名", "手机号", "角色", "来源", "状态", "创建时间", "操作"],
  refunds: ["退款单", "订单", "用户", "退款状态", "工单状态", "恢复状态", "会话 ID"],
  runs: ["运行 ID", "用户", "开始时间", "事件数", "失败", "降级", "会话 ID"],
  audit: ["时间", "类型", "操作", "执行者", "目标", "结果", "详情"],
};

function Filters({ label, value, onChange, options }) {
  return (
    <div className="admin-filters">
      <label>
        {label}
        <select value={value} onChange={(event) => onChange(event.target.value)}>
          {options.map(([key, text]) => <option key={key} value={key}>{text}</option>)}
        </select>
      </label>
    </div>
  );
}

function Overview({ data }) {
  const stats = [
    ["待处理工单", data.pending_tickets],
    ["失败工单", data.failed_tickets],
    ["等待补充信息", data.waiting_for_customer],
    ["等待恢复", data.pending_resume],
  ];
  const users = data.users || {};
  const system = data.system || {};
  const systemItems = [
    ["Agent", system.agent],
    ["Java 权威层", system.java],
    ["RAG 知识服务", system.rag],
  ];
  return (
    <>
      <section className="panel-card system-status-card">
        <h3>服务状态</h3>
        <div className="system-status-grid">
          {systemItems.map(([label, value]) => (
            <div className={`system-status ${value === "ok" ? "ok" : "down"}`} key={label}>
              <span className="system-status-dot" />
              <div><strong>{label}</strong><span>{value || "未知"}</span></div>
            </div>
          ))}
        </div>
      </section>
      <div className="admin-stat-grid">
        {stats.map(([label, value]) => (
          <div className="admin-stat" key={label}>
            <span>{label}</span>
            <strong>{value ?? "—"}</strong>
          </div>
        ))}
      </div>
      <section className="panel-card">
        <h3>退款状态分布</h3>
        <dl className="kv-list">
          {Object.entries(data.by_status || {}).map(([key, value]) => (
            <div className="kv-row" key={key}><dt>{statusLabels[key] || key}</dt><dd>{value}</dd></div>
          ))}
          {Object.keys(data.by_status || {}).length === 0 && <p className="muted">暂无退款申请</p>}
        </dl>
      </section>
      <section className="panel-card">
        <h3>账号分布</h3>
        <dl className="kv-list">
          {Object.entries(roleLabels).map(([key, label]) => (
            <div className="kv-row" key={key}><dt>{label}</dt><dd>{users[key] ?? 0}</dd></div>
          ))}
        </dl>
      </section>
    </>
  );
}

function Table({ rows, tab, openRun, openEdit, deleteUser, toggleDisabled }) {
  if (rows.length === 0) return <p className="muted">暂无记录</p>;
  return (
    <div className="admin-table-wrap">
      <table className="admin-table">
        <thead>
          <tr>{tableHeaders[tab].map((header) => <th key={header}>{header}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={row.id ? `event-${row.id}` : `row-${index}`}>
              {tab === "users" && (
                <>
                  <td>{row.username}</td>
                  <td>{row.phone || "—"}</td>
                  <td>{roleLabels[row.role] || row.role}</td>
                  <td>{sourceLabels[row.source] || row.source || "—"}</td>
                  <td>{row.disabled ? "已停用" : "正常"}</td>
                  <td>{formatTime(row.created_at)}</td>
                  <td>
                    <button className="text-button" onClick={() => openEdit(row)}>编辑</button>
                    {row.disabled ? (
                      <button className="text-button" onClick={() => toggleDisabled(row, false)}>启用</button>
                    ) : (
                      <button className="text-button" onClick={() => deleteUser(row)}>
                        {row.external_id ? "停用" : "删除"}
                      </button>
                    )}
                  </td>
                </>
              )}
              {tab === "refunds" && (
                <>
                  <td>{row.id}</td>
                  <td>{row.order_id}</td>
                  <td>{row.username || row.user_id}</td>
                  <td>{statusLabels[row.status] || row.status}</td>
                  <td>{ticketStatusLabels[row.ticket_status] || row.ticket_status || "—"}</td>
                  <td>{row.resume_status || "—"}</td>
                  <td>{row.session_id || "—"}</td>
                </>
              )}
              {tab === "runs" && (
                <>
                  <td><button className="text-button" onClick={() => openRun(row.trace_id)}>{row.trace_id}</button></td>
                  <td>{row.actor_id || "—"}</td>
                  <td>{formatTime(row.started_at)}</td>
                  <td>{row.event_count}</td>
                  <td>{row.error_count || 0}</td>
                  <td>{row.fallback_count || 0}</td>
                  <td>{row.session_id || "—"}</td>
                </>
              )}
              {tab === "audit" && (
                <>
                  <td>{formatTime(row.created_at)}</td>
                  <td>{kindLabels[row.kind] || row.kind || "—"}</td>
                  <td>{actionLabels[row.action] || row.action}</td>
                  <td>{row.actor_id || "—"}</td>
                  <td>{row.target_id || row.refund_id || row.session_id || "—"}</td>
                  <td>{outcomeLabels[row.outcome] || row.outcome || "—"}</td>
                  <td>{row.detail || "—"}</td>
                </>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Pager({ offset, count, onPrev, onNext }) {
  return (
    <div className="admin-pager">
      <button disabled={offset === 0} onClick={onPrev}>上一页</button>
      <span>第 {offset / 20 + 1} 页</span>
      <button disabled={count < 20} onClick={onNext}>下一页</button>
    </div>
  );
}

function RunDetail({ events, error }) {
  return (
    <section className="panel-card">
      <h3>运行详情（节点 / 工具 / 失败原因 / 降级结果）</h3>
      {error && <p className="error" role="alert">{error}</p>}
      {!error && events.length === 0 && <p className="muted">暂无事件</p>}
      {events.length > 0 && (
        <div className="admin-table-wrap">
          <table className="admin-table">
            <thead>
              <tr>{["时间", "类型", "操作", "结果", "耗时(ms)", "详情"].map((header) => <th key={header}>{header}</th>)}</tr>
            </thead>
            <tbody>
              {events.map((event) => (
                <tr key={event.id}>
                  <td>{formatTime(event.created_at)}</td>
                  <td>{kindLabels[event.kind] || event.kind}</td>
                  <td>{actionLabels[event.action] || event.action}</td>
                  <td>{outcomeLabels[event.outcome] || event.outcome}</td>
                  <td>{event.duration_ms == null ? "—" : Math.round(event.duration_ms)}</td>
                  <td>{event.detail || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export default function AdminPanel() {
  const [tab, setTab] = useState("overview");
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [selectedRun, setSelectedRun] = useState(null);
  const [runError, setRunError] = useState("");
  const [roleFilter, setRoleFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [kindFilter, setKindFilter] = useState("");
  const [editingUser, setEditingUser] = useState(null);
  const [userForm, setUserForm] = useState({ username: "", phone: "", role: "user" });
  const [formBusy, setFormBusy] = useState(false);
  const [formError, setFormError] = useState("");
  const guardRef = useRef(createRequestGuard());
  const closeMessage = useCallback(() => setMessage(""), []);

  const query = useCallback(() => {
    const params = new URLSearchParams({ limit: "20", offset: String(offset) });
    if (tab === "users" && roleFilter) params.set("role", roleFilter);
    if (tab === "refunds" && statusFilter) params.set("status", statusFilter);
    if (tab === "audit" && kindFilter) params.set("kind", kindFilter);
    return params.toString();
  }, [tab, offset, roleFilter, statusFilter, kindFilter]);

  const load = useCallback(async () => {
    if (tab === "knowledge") {
      setData(null);
      setError("");
      return;
    }
    const requestId = guardRef.current.begin();
    setError("");
    setData(null);
    try {
      const response = await api(`/api/admin/${tab}?${query()}`);
      // 快速切换标签时，旧请求晚到不得覆盖新标签的数据。
      if (guardRef.current.isCurrent(requestId)) setData(response);
    } catch (err) {
      if (guardRef.current.isCurrent(requestId)) setError(err.message);
    }
  }, [tab, query]);

  useEffect(() => { load(); }, [load]);

  function closeUserForm() {
    setEditingUser(null);
    setUserForm({ username: "", phone: "", role: "user" });
    setFormError("");
  }

  function resetTab(next) {
    setTab(next);
    setOffset(0);
    setSelectedRun(null);
    setRunError("");
    setMessage("");
    setError("");
    closeUserForm();
  }

  function openCreateUser() {
    setEditingUser({ id: "", external_id: null });
    setUserForm({ username: "", phone: "", role: "user" });
    setFormError("");
    setMessage("");
    setError("");
  }

  function openEditUser(row) {
    setEditingUser(row);
    setUserForm({
      username: row.username || "",
      phone: row.phone || "",
      role: row.role || "user",
    });
    setFormError("");
    setMessage("");
    setError("");
  }

  async function saveUser(event) {
    event.preventDefault();
    if (formBusy) return;
    setFormBusy(true);
    setFormError("");
    try {
      if (editingUser.id) {
        const payload = {
          username: userForm.username.trim(),
          role: userForm.role,
        };
        if (!editingUser.external_id) payload.phone = userForm.phone.trim();
        await api(`/api/admin/users/${encodeURIComponent(editingUser.id)}`, {
          method: "PATCH",
          body: JSON.stringify(payload),
        });
        setMessage("账号已更新。");
      } else {
        await api("/api/admin/users", {
          method: "POST",
          body: JSON.stringify({
            phone: userForm.phone.trim(),
            username: userForm.username.trim(),
            role: userForm.role,
          }),
        });
        setMessage("账号已创建；该手机号首次统一登录后自动绑定并保留角色。");
      }
      closeUserForm();
      await load();
    } catch (err) {
      setFormError(err.message);
    } finally {
      setFormBusy(false);
    }
  }

  async function deleteUserRow(row) {
    const messageText = row.external_id
      ? `停用账号「${row.username}」？停用后保留订单、退款与审计数据，可再次启用。`
      : `删除账号「${row.username}」？该账号尚未绑定统一登录，删除后不可恢复。`;
    if (!window.confirm(messageText)) return;
    setMessage("");
    setError("");
    try {
      const result = await api(`/api/admin/users/${encodeURIComponent(row.id)}`, {
        method: "DELETE",
      });
      if (editingUser?.id === row.id) closeUserForm();
      setMessage(result.soft ? "账号已停用，业务与审计数据已保留。" : "账号已删除。");
      await load();
    } catch (err) {
      setError(err.message);
    }
  }

  async function toggleUserDisabled(row, disabled) {
    setMessage("");
    setError("");
    try {
      await api(`/api/admin/users/${encodeURIComponent(row.id)}`, {
        method: "PATCH",
        body: JSON.stringify({ disabled }),
      });
      setMessage(disabled ? "账号已停用。" : "账号已启用。");
      await load();
    } catch (err) {
      setError(err.message);
    }
  }

  async function openRun(id) {
    setRunError("");
    try {
      setSelectedRun((await api(`/api/admin/runs/${encodeURIComponent(id)}?limit=100`)).events);
    } catch (err) {
      setRunError(err.message);
    }
  }

  const rows = resolveRows(data, tab);

  return (
    <section className="chat-panel admin-panel">
      <Toast message={message} onClose={closeMessage} />
      <div className="chat-heading">
        <div>
          <h2>管理后台</h2>
          <p className="muted">平台管理视图：账号角色、退款/工单元数据、运行记录与审计；不展示客户聊天全文和订单明细，具体个案由客服处理。</p>
        </div>
        <div className="admin-heading-actions">
          {tab === "users" && (
            <button className="text-button" onClick={openCreateUser}>新增账号</button>
          )}
          {tab !== "knowledge" && (
            <button className="text-button" onClick={load}>刷新</button>
          )}
        </div>
      </div>
      <nav className="ops-tabs" aria-label="管理员功能">
        {Object.entries(tabs).map(([key, label]) => (
          <button key={key} className={tab === key ? "active" : ""} onClick={() => resetTab(key)}>{label}</button>
        ))}
      </nav>
      <div className="ops-body">
        {error && <p className="error" role="alert">{error}</p>}
        {tab === "knowledge" && <KnowledgeAdminPanel />}
        {tab === "users" && editingUser && (
          <section className="panel-card admin-user-form">
            <h3>{editingUser.id ? "编辑账号" : "新增账号"}</h3>
            <form className="after-sales-form" onSubmit={saveUser}>
              <label>
                用户名
                <input
                  value={userForm.username}
                  onChange={(event) => setUserForm((old) => ({ ...old, username: event.target.value }))}
                  required={Boolean(editingUser.id)}
                  maxLength={32}
                  placeholder={editingUser.id ? "" : "留空自动生成"}
                />
              </label>
              <label>
                手机号
                <input
                  value={userForm.phone}
                  onChange={(event) => setUserForm((old) => ({ ...old, phone: event.target.value }))}
                  required
                  inputMode="tel"
                  maxLength={11}
                  disabled={Boolean(editingUser.id && editingUser.external_id)}
                  placeholder="11 位手机号"
                />
              </label>
              <label>
                角色
                <select
                  value={userForm.role}
                  onChange={(event) => setUserForm((old) => ({ ...old, role: event.target.value }))}
                >
                  <option value="user">用户</option>
                  <option value="agent">客服</option>
                  <option value="admin">管理员</option>
                </select>
              </label>
              {editingUser.id && editingUser.external_id ? (
                <p className="muted">统一登录账号的手机号由 Java 侧维护，不能在这里修改。</p>
              ) : !editingUser.id ? (
                <p className="muted">按手机号预置账号；该手机号首次统一登录后自动绑定，并保留这里选择的角色。</p>
              ) : null}
              {formError && <p className="error" role="alert">{formError}</p>}
              <div className="after-sales-actions">
                <button className="primary" disabled={formBusy || !userForm.phone.trim()}>
                  {formBusy ? "保存中..." : "保存"}
                </button>
                <button type="button" className="text-button" onClick={closeUserForm} disabled={formBusy}>取消</button>
              </div>
            </form>
          </section>
        )}
        {tab !== "knowledge" && !data && !error && <p className="muted">正在加载...</p>}
        {data && tab === "overview" && <Overview data={data} />}
        {data && tab !== "overview" && tab !== "knowledge" && (
          <>
            {tab === "users" && (
              <Filters label="角色" value={roleFilter} onChange={(value) => { setRoleFilter(value); setOffset(0); }} options={[["", "全部"], ["user", "用户"], ["agent", "客服"], ["admin", "管理员"]]} />
            )}
            {tab === "refunds" && (
              <Filters label="退款状态" value={statusFilter} onChange={(value) => { setStatusFilter(value); setOffset(0); }} options={[["", "全部"], ...Object.entries(statusLabels)]} />
            )}
            {tab === "audit" && (
              <Filters label="事件类型" value={kindFilter} onChange={(value) => { setKindFilter(value); setOffset(0); }} options={auditKinds} />
            )}
            <Table rows={rows} tab={tab} openRun={openRun} openEdit={openEditUser} deleteUser={deleteUserRow} toggleDisabled={toggleUserDisabled} />
            <Pager offset={offset} count={rows.length} onPrev={() => setOffset(Math.max(0, offset - 20))} onNext={() => setOffset(offset + 20)} />
          </>
        )}
        {selectedRun && <RunDetail events={selectedRun} error={runError} />}
      </div>
    </section>
  );
}
