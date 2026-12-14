import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { API_URL, api, logout, INTENT_CLASS, INTENT_LABELS } from "./api.js";
import { renderSafeMarkdown, plainText } from "./markdown.js";
import AfterSales from "./AfterSales.jsx";
import WorkbenchPanel from "./WorkbenchPanel.jsx";
import AdminPanel from "./AdminPanel.jsx";
import AttachmentImage from "./AttachmentImage.jsx";
import ImageLightbox from "./ImageLightbox.jsx";

const SHOP_URL = import.meta.env.VITE_SHOP_URL || "http://localhost:8082";

const ORDER_STATUS_LABELS = {
  delivered: "已签收",
  cancelled: "已取消",
  paid: "已支付",
  shipped: "已发货",
};

function OrderCards({ cards }) {
  if (!Array.isArray(cards) || cards.length === 0) return null;
  return (
    <div className="order-cards">
      {cards.map((order) => (
        <div className="order-card" key={order.order_id}>
          <div className="order-card-head">
            <strong>{order.product}</strong>
            <span className={`chip ${order.status === "cancelled" ? "fail" : "pass"}`}>
              {ORDER_STATUS_LABELS[order.status] || order.status}
            </span>
          </div>
          <p className="muted">{order.order_id}</p>
          <span>金额 ¥{((order.amount_cents ?? 0) / 100).toFixed(2)}</span>
          {order.delivered_at && (
            <p className="muted">签收时间 {new Date(order.delivered_at).toLocaleString("zh-CN")}</p>
          )}
        </div>
      ))}
    </div>
  );
}

function formatMeta(value, fallback = "—") {
  if (value === null || value === undefined || value === "") return fallback;
  return String(value);
}

function MetricTable({ title, rows }) {
  return (
    <section className="panel-card">
      <h3>{title}</h3>
      <dl className="kv-list">
        {rows.map(([key, value]) => (
          <div className="kv-row" key={key}>
            <dt>{key}</dt>
            <dd>{formatMeta(value)}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

function OpsPanel() {
  const [tab, setTab] = useState("tools");
  const [tools, setTools] = useState(null);
  const [metrics, setMetrics] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    setError("");
    if (tab === "tools" && tools === null) {
      api("/api/tools")
        .then((data) => !cancelled && setTools(data.tools || []))
        .catch((err) => !cancelled && setError(err.message));
    }
    if (tab === "metrics" && metrics === null) {
      api("/api/metrics")
        .then((data) => !cancelled && setMetrics(data.agent_metrics || {}))
        .catch((err) => !cancelled && setError(err.message));
    }
    return () => {
      cancelled = true;
    };
  }, [tab, tools, metrics]);

  return (
    <aside className="ops-panel">
      <div className="ops-tabs" role="tablist">
        <button
          className={tab === "tools" ? "active" : ""}
          onClick={() => setTab("tools")}
          role="tab"
          aria-selected={tab === "tools"}
        >
          MCP 工具
        </button>
        <button
          className={tab === "metrics" ? "active" : ""}
          onClick={() => setTab("metrics")}
          role="tab"
          aria-selected={tab === "metrics"}
        >
          运行指标
        </button>
      </div>
      <div className="ops-body">
        {error && <p className="error">{error}</p>}
        {tab === "tools" &&
          (tools === null ? (
            <p className="loading-state">正在加载工具列表...</p>
          ) : tools.length === 0 ? (
            <p className="loading-state">暂无可用工具</p>
          ) : (
            tools.map((tool) => (
              <section className="panel-card" key={tool.name}>
                <h3>
                  <code>{tool.name}</code>
                </h3>
                <p className="muted">{tool.description || "暂无描述"}</p>
              </section>
            ))
          ))}
        {tab === "metrics" &&
          (metrics === null ? (
            <p className="loading-state">正在加载指标...</p>
          ) : Object.keys(metrics).length === 0 ? (
            <p className="loading-state">暂无指标；服务重启后计数从零开始。</p>
          ) : (
            Object.entries(metrics).map(([agent, summary]) =>
              typeof summary === "object" && summary !== null ? (
                <MetricTable
                  key={agent}
                  title={agent}
                  rows={Object.entries(summary)}
                />
              ) : (
                <MetricTable key={agent} title={agent} rows={[["值", summary]]} />
              ),
            )
          ))}
      </div>
    </aside>
  );
}

function TraceChips({ meta }) {
  if (!meta) return null;
  const intentLabel = INTENT_LABELS[meta.current_agent] || meta.current_agent;
  const intentClass = INTENT_CLASS[meta.current_agent] || "info";
  return (
    <div className="trace-chips">
      <span className={`chip ${intentClass}`} title="本轮命中的 Agent">
        {intentLabel}
      </span>
      {meta.awaiting_human ? (
        <span className="chip info" title="等待客服审核">等待人工</span>
      ) : meta.compliance_passed ? (
        <span className="chip pass" title="已通过合规审查">
          ✓ 合规
        </span>
      ) : (
        <span className="chip fail" title={meta.compliance_reason || "未通过合规审查"}>
          ⚠ 未过合规
        </span>
      )}
    </div>
  );
}

function attachHistoryImages(messages, attachments) {
  const result = (messages || []).map((message) => ({ ...message }));
  const userIndexes = result
    .map((message, index) => (message.role === "user" ? index : -1))
    .filter((index) => index >= 0);
  if (!userIndexes.length || !attachments?.length) return result;
  for (const attachment of attachments) {
    const created = Date.parse(attachment.created_at || "");
    let index = userIndexes.find((candidate) => {
      const stamp = Date.parse(result[candidate].timestamp || "");
      return Number.isFinite(created) && Number.isFinite(stamp) && stamp >= created;
    });
    if (index === undefined) index = userIndexes[userIndexes.length - 1];
    result[index].attachments = [...(result[index].attachments || []), attachment];
  }
  return result;
}

export default function ChatView({ user, onLogout }) {
  // 平台管理型角色：管理员进管理后台，客服进工作台，普通用户才看个人会话/售后。
  const isAdmin = user.role === "admin";
  const isSupport = user.role === "agent";
  const isStaff = isAdmin || isSupport;
  const [sessionId, setSessionId] = useState(() => crypto.randomUUID());
  const [sessions, setSessions] = useState([]);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [loadingHistory, setLoadingHistory] = useState(false);
  const [error, setError] = useState("");
  const [failedMessage, setFailedMessage] = useState("");
  const [failedImages, setFailedImages] = useState([]);
  const [pendingImages, setPendingImages] = useState([]);
  const [showOps, setShowOps] = useState(false);
  const [showAfterSales, setShowAfterSales] = useState(false);
  const [showWorkbench, setShowWorkbench] = useState(isSupport);
  const [showAdmin, setShowAdmin] = useState(isAdmin);
  const [showNav, setShowNav] = useState(false);
  const [streamStatus, setStreamStatus] = useState("");
  const [imagePreview, setImagePreview] = useState("");
  const messagesEndRef = useRef(null);
  const imageInputRef = useRef(null);

  const hiddenKey = `dianjian.hiddenSessions.${user.id}`;
  const readHiddenSessions = useCallback(() => {
    try {
      const raw = window.localStorage.getItem(hiddenKey);
      return new Set(raw ? JSON.parse(raw) : []);
    } catch {
      return new Set();
    }
  }, [hiddenKey]);

  const refreshSessions = useCallback(async () => {
    const data = await api("/api/sessions");
    const hidden = readHiddenSessions();
    // 仅本机隐藏，不调用服务端删除接口，不改变服务器历史。
    setSessions((data.sessions || []).filter((item) => !hidden.has(item.session_id)));
  }, [readHiddenSessions]);

  const deleteLocalSession = useCallback((event, id) => {
    event.preventDefault();
    event.stopPropagation();
    const hidden = readHiddenSessions();
    hidden.add(id);
    window.localStorage.setItem(hiddenKey, JSON.stringify([...hidden]));
    setSessions((items) => items.filter((item) => item.session_id !== id));
    if (id === sessionId) {
      newConversation();
    }
  }, [hiddenKey, readHiddenSessions, sessionId]);

  const loadHistory = useCallback(async (id) => {
    setShowAfterSales(false);
    setShowWorkbench(false);
    setShowNav(false);
    setLoadingHistory(true);
    setError("");
    try {
      const data = await api(`/api/history/${id}`);
      setSessionId(id);
      // 图片跟随对应的用户消息展示，不再单独放在顶部图库。
      setMessages(attachHistoryImages(data.messages || [], data.attachments || []));
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingHistory(false);
    }
  }, []);

  useEffect(() => {
    refreshSessions().catch((err) => setError(err.message));
    const expireHandler = () => onLogout();
    window.addEventListener("auth-expired", expireHandler);
    return () => window.removeEventListener("auth-expired", expireHandler);
  }, [onLogout, refreshSessions]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, busy, streamStatus]);

  async function sendMessage(message, { isRetry = false, images = [] } = {}) {
    message = (message ?? "").trim();
    const outgoingImages = Array.isArray(images) ? images : [];
    if ((!message && outgoingImages.length === 0) || busy) return;
    if (!message) message = "请分析这张图片。";
    setInput("");
    setPendingImages([]);
    setError("");
    setFailedMessage("");
    setFailedImages([]);
    setBusy(true);
    // 失败重试不再重复追加用户气泡（失败时本轮消息已保留在界面上）。
    if (!isRetry) {
      setMessages((old) => [
        ...old,
        { role: "user", content: message, images: outgoingImages },
      ]);
    }
    setStreamStatus("正在连接...");
    // 连接/流式看门狗：后端无响应或流中断时主动中止，
    // 避免界面永远停在"正在连接"而没有任何错误与重试入口。
    // 连接超时 20s；流建立后每收到数据就重置 90s 静默计时（< 服务端 120s 兜底）。
    const controller = new AbortController();
    let responseReceived = false;
    let lastActivity = Date.now();
    const watchdog = setInterval(() => {
      const budget = responseReceived ? 90000 : 20000;
      if (Date.now() - lastActivity > budget) {
        controller.abort();
      }
    }, 2000);
    try {
      // 优先走 SSE 流式端点，实时展示 Agent 处理阶段。
      const response = await fetch(`${API_URL}/api/chat/stream`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message,
          session_id: sessionId,
          images: outgoingImages,
        }),
        signal: controller.signal,
      });
      responseReceived = true;
      lastActivity = Date.now();
      if (response.status === 401) {
        // B11：SSE 通道与 api() 保持一致的过期处理——广播登出。
        window.dispatchEvent(new Event("auth-expired"));
        throw new Error("登录已过期，请重新登录");
      }
      if (!response.ok || !response.body) {
        const data = await response.json().catch(() => ({}));
        const detail = data.detail;
        const message =
          typeof detail === "string"
            ? detail
            : detail?.message || "请求失败，请稍后重试";
        const error = new Error(message);
        error.status = response.status;
        throw error;
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let finished = false;

      while (!finished) {
        const { done, value } = await reader.read();
        if (done) break;
        lastActivity = Date.now();
        buffer += decoder.decode(value, { stream: true });
        const parts = buffer.split("\n\n");
        buffer = parts.pop();
        for (const part of parts) {
          if (!part.startsWith("data: ")) continue;
          const data = JSON.parse(part.slice(6));
          if (data.event === "status") {
            setStreamStatus(data.message);
          } else if (data.event === "final") {
            finished = true;
            setMessages((old) => [
              ...old,
              {
                role: "assistant",
                content: data.response,
                meta: {
                  current_agent: data.current_agent,
                  intent: data.intent,
                  compliance_passed: data.compliance_passed,
                  compliance_reason: data.compliance_reason,
                  awaiting_human: data.awaiting_human,
                  order_cards: data.order_cards || [],
                },
              },
            ]);
          } else if (data.event === "error") {
            throw new Error(data.message || "Agent processing failed");
          }
        }
      }
      await refreshSessions();
    } catch (err) {
      // 流式失败：保留本轮用户消息，明确报错并提供重试入口。
      const timedOut = err?.name === "AbortError";
      const errorMessage = timedOut
        ? "连接超时或中断，请点击重试"
        : err.message || "请求失败，请稍后重试";
      // 会话因等待人工审核而拒绝新消息：这是业务状态提示，不是网络错误。
      // 放进聊天流（用户消息之后），不占用底部错误区，也不提供无意义的重试。
      if (
        err?.status === 409 &&
        (errorMessage.includes("等待人工审核") ||
          errorMessage.includes("人工审核结果正在恢复"))
      ) {
        setMessages((old) => [
          ...old,
          { role: "notice", content: errorMessage },
        ]);
        setFailedMessage("");
        setError("");
      } else {
        setFailedMessage(message);
        setFailedImages(outgoingImages);
        setError(errorMessage);
      }
    } finally {
      clearInterval(watchdog);
      setBusy(false);
      setStreamStatus("");
    }
  }

  function send(event) {
    event.preventDefault();
    sendMessage(input, { images: pendingImages });
  }

  function addImages(files) {
    const selected = Array.from(files || []);
    if (selected.length === 0) return;
    const remaining = 2 - pendingImages.length;
    if (remaining <= 0) {
      setError("一次最多上传 2 张图片");
      return;
    }
    const accepted = selected.slice(0, remaining);
    for (const file of accepted) {
      if (!file.type.startsWith("image/")) {
        setError("只支持图片文件");
        return;
      }
      if (file.size > 4 * 1024 * 1024) {
        setError("单张图片不能超过 4MB");
        return;
      }
    }
    setError("");
    accepted.forEach((file) => {
      const reader = new FileReader();
      reader.onload = () => {
        setPendingImages((old) =>
          old.length >= 2 ? old : [...old, String(reader.result || "")],
        );
      };
      reader.readAsDataURL(file);
    });
    if (imageInputRef.current) imageInputRef.current.value = "";
  }

  function newConversation() {
    setShowAfterSales(false);
    setShowWorkbench(false);
    setShowNav(false);
    setSessionId(crypto.randomUUID());
    setMessages([]);
    setError("");
  }

  const currentTitle = useMemo(() => {
    const session = sessions.find((item) => item.session_id === sessionId);
    return plainText(session?.title) || "新会话";
  }, [sessionId, sessions]);

  return (
    <main className="app-shell">
      <header className="topbar">
        <div className="topbar-brand">
          <span className="brand-mark">店</span>
          <strong>店见</strong>
          <span className="brand-sub">售后中心</span>
          <span className="status-dot" />
          <span className="brand-online">在线</span>
        </div>
        <div className="user-menu">
          <a className="shop-return" href={SHOP_URL} title="返回店见探店页">
            <span className="shop-return-arrow">←</span>
            <span>返回探店</span>
          </a>
          {/* 顶栏入口按角色分离：管理员进管理后台，客服进工作台，
              普通用户才显示个人会话与订单售后；系统运维仅管理员可见。 */}
          {isAdmin && (
            <button
              className={`text-button inverse ${showAdmin ? "active" : ""}`}
              onClick={() => {
                setShowAdmin(true);
                setShowWorkbench(false);
                setShowAfterSales(false);
                setShowNav(false);
                setShowOps(false);
              }}
            >
              管理后台
            </button>
          )}
          {isSupport && (
            <button
              className={`text-button inverse ${showWorkbench ? "active" : ""}`}
              onClick={() => {
                setShowAdmin(false);
                setShowWorkbench(true);
                setShowAfterSales(false);
                setShowNav(false);
                setShowOps(false);
              }}
            >
              客服工作台
            </button>
          )}
          {!isStaff && (
            <button
              className={`text-button inverse ${!showAfterSales && !showNav ? "active" : ""}`}
              onClick={() => {
                setShowAdmin(false);
                setShowWorkbench(false);
                setShowAfterSales(false);
                setShowNav(false);
                setShowOps(false);
              }}
            >
              在线客服
            </button>
          )}
          {!isStaff && (
            <button
              className={`text-button inverse ${showAfterSales ? "active" : ""}`}
              onClick={() => {
                setShowAdmin(false);
                setShowWorkbench(false);
                setShowNav(false);
                setShowOps(false);
                setShowAfterSales((v) => !v);
              }}
            >
              订单售后
            </button>
          )}
          {!isStaff && (
            <button
              className={`text-button inverse ${showNav ? "active" : ""}`}
              onClick={() => {
                setShowAdmin(false);
                setShowWorkbench(false);
                setShowAfterSales(false);
                setShowOps(false);
                setShowNav((v) => !v);
              }}
            >
              会话记录
            </button>
          )}
          {isAdmin && (
            <button
              className={`text-button inverse ${showOps ? "active" : ""}`}
              onClick={() => setShowOps((v) => !v)}
            >
              {showOps ? "隐藏运维" : "系统运维"}
            </button>
          )}
          <span className="user-badge">{user.username[0].toUpperCase()}</span>
          <span>{user.username}</span>
          <button
            className="text-button inverse"
            onClick={async () => {
              await logout();
              onLogout();
            }}
          >
            退出登录
          </button>
        </div>
      </header>
      <section className={`workspace ${showNav ? "open-nav" : ""}`}>
        {/* 管理/客服工作视图占满整行；客服/管理员也不显示个人会话侧栏。 */}
        {!isStaff && (
        <aside className="sidebar">
          <div className="side-heading">
            <span>我的会话</span>
            <button className="icon-button" title="新建会话" onClick={newConversation}>
              +
            </button>
          </div>
          <button
            className={`session-item ${
              !sessions.some((item) => item.session_id === sessionId) ? "active" : ""
            }`}
            onClick={newConversation}
          >
            <span className="session-title">{currentTitle}</span>
            <span>当前会话</span>
          </button>
          <div className="session-list">
            {sessions.map((session) => (
              <div
                className={`session-item-wrap ${
                  session.session_id === sessionId ? "active" : ""
                }`}
                key={session.session_id}
              >
                <button
                  className={`session-item ${
                    session.session_id === sessionId ? "active" : ""
                  }`}
                  onClick={() => loadHistory(session.session_id)}
                  title={plainText(session.title) || "历史会话"}
                >
                  <span className="session-title">{plainText(session.title) || "历史会话"}</span>
                  <span>{new Date(session.created_at).toLocaleDateString("zh-CN")}</span>
                </button>
                <button
                  className="session-delete"
                  title="仅从本机隐藏，不删除服务器记录"
                  onClick={(event) => deleteLocalSession(event, session.session_id)}
                >
                  删除
                </button>
              </div>
            ))}
          </div>
          <div className="side-footer">
            当前会话
            <br />
            <code>{sessionId.slice(0, 18)}...</code>
          </div>
        </aside>
        )}

        {showAdmin && isAdmin ? <AdminPanel /> : showWorkbench && isSupport ? <WorkbenchPanel /> : showAfterSales && !isStaff ? <AfterSales /> : <section className="chat-panel">
          <div className="messages">
            {loadingHistory && <div className="loading-state">正在加载会话...</div>}
            {!loadingHistory && messages.length === 0 && (
              <div className="empty-state">
                <h3>你好，我是店见售后助手</h3>
                <p>说说你的订单问题，我可以帮你查订单、申请退款或转人工。</p>
                <div className="suggestions">
                  <button onClick={() => sendMessage("查询我的订单")} disabled={busy}>
                    查询我的订单
                  </button>
                  <button onClick={() => sendMessage("我的退款到哪一步了？")} disabled={busy}>
                    退款到哪一步
                  </button>
                  <button onClick={() => sendMessage("商品签收后几天内可以申请退货？")} disabled={busy}>
                    退货政策
                  </button>
                </div>
              </div>
            )}
            {!loadingHistory &&
              messages.map((message, index) => {
                if (message.role === "notice") {
                  return (
                    <div
                      className="message-notice"
                      key={`${index}-notice`}
                      role="status"
                    >
                      {message.content}
                    </div>
                  );
                }
                return (
                  <div className={`message-row ${message.role}`} key={`${index}-${message.content.slice(0, 24)}`}>
                    <div className="avatar">
                      {message.role === "user" ? user.username[0].toUpperCase() : "AI"}
                    </div>
                    <div className="bubble-wrap">
                      {message.role === "assistant" ? (
                        <>
                          {/* 安全 Markdown：先转义 HTML，再白名单渲染 code/粗体/列表。 */}
                          <div className="bubble" dangerouslySetInnerHTML={{ __html: renderSafeMarkdown(message.content) }} />
                          <OrderCards cards={message.meta?.order_cards} />
                        </>
                      ) : (
                        <div className="bubble">
                          {message.content}
                          {(message.images?.length > 0 || message.attachments?.length > 0) && (
                            <div className="bubble-images">
                              {(message.images || []).map((image, imageIndex) => (
                                <img
                                  key={`${index}-image-${imageIndex}`}
                                  src={image}
                                  alt={`用户上传图片 ${imageIndex + 1}`}
                                  style={{ cursor: "zoom-in" }}
                                  onClick={() => setImagePreview(image)}
                                />
                              ))}
                              {(message.attachments || []).map((attachment, imageIndex) => (
                                <AttachmentImage
                                  key={`${index}-attachment-${attachment.id}`}
                                  attachment={attachment}
                                  alt={`用户上传图片 ${imageIndex + 1}`}
                                  onClick={setImagePreview}
                                />
                              ))}
                            </div>
                          )}
                        </div>
                      )}
                      {message.role === "assistant" && (
                        <TraceChips meta={message.meta} />
                      )}
                    </div>
                  </div>
                );
              })}
            {busy && (
              <div className="message-row assistant">
                <div className="avatar">AI</div>
                <div className="bubble-wrap">
                  <div className="bubble status-bubble">
                    <span className="status-spinner" />
                    {streamStatus || "正在处理"}
                    <span className="typing-dots">
                      <span>.</span>
                      <span>.</span>
                      <span>.</span>
                    </span>
                  </div>
                </div>
              </div>
            )}
            <div ref={messagesEndRef} />
          </div>
          {pendingImages.length > 0 && (
            <div className="image-preview">
              {pendingImages.map((image, index) => (
                <div className="image-thumb" key={`pending-${index}`}>
                  <img src={image} alt={`待发送图片 ${index + 1}`} />
                  <button
                    type="button"
                    className="image-remove"
                    onClick={() => setPendingImages((old) => old.filter((_, i) => i !== index))}
                    aria-label="移除图片"
                  >
                    ×
                  </button>
                </div>
              ))}
            </div>
          )}
          <form className="composer" onSubmit={send}>
            <label className="image-attach" title="上传商品图或订单截图" aria-label="上传商品图或订单截图">
              <input
                ref={imageInputRef}
                type="file"
                accept="image/*"
                multiple
                onChange={(event) => addImages(event.target.files)}
              />
              <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M21.4 11.1 12.2 20.3a5.8 5.8 0 0 1-8.2-8.2l8.6-8.6a3.9 3.9 0 0 1 5.5 5.5l-8.6 8.6a2 2 0 0 1-2.8-2.8l7.8-7.8" />
              </svg>
            </label>
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="输入你的问题，按 Enter 发送，Shift + Enter 换行"
              rows="1"
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  send(e);
                }
              }}
            />
            <button className="send-button" disabled={busy || (!input.trim() && pendingImages.length === 0)} title="发送">
              ↑
            </button>
          </form>
          {error && (
            <div className="composer-error" role="alert">
              <p className="error">{error}</p>
              {failedMessage && !busy && (
                <button
                  className="text-button retry-button"
                  onClick={() => sendMessage(failedMessage, { isRetry: true, images: failedImages })}
                >
                  重试上一条
                </button>
              )}
            </div>
          )}
          <p className="chat-footnote">
            回答由 Agent 生成，请以系统记录和公开政策为准
          </p>
        </section>}

        {showOps && <OpsPanel />}
      </section>
      <ImageLightbox src={imagePreview} onClose={() => setImagePreview("")} />
    </main>
  );
}
