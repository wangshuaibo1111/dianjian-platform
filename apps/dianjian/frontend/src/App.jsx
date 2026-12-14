import { useCallback, useEffect, useMemo, useState } from "react";
import {
  getMe,
  getToken,
  issueHandoffTicket,
  listOrders,
  loginWithCode,
  logout as clearSession,
  sendLoginCode,
  setToken,
  payOrder,
  getShopTypes,
  getShopsByType,
  getHotBlogs,
  likeBlog,
} from "./api.js";
import { ShopCard, BlogCard, SectionHead, Cover } from "./components/Shared.jsx";
import DiscoverPage from "./views/DiscoverPage.jsx";
import ShopDetailPage from "./views/ShopDetailPage.jsx";
import BlogFeedPage from "./views/BlogFeedPage.jsx";
import BlogDetailPage from "./views/BlogDetailPage.jsx";
import BlogEditPage from "./views/BlogEditPage.jsx";
import ProfilePage from "./views/ProfilePage.jsx";

const ORDER_STATUS = {
  1: { text: "待支付", tone: "muted" },
  2: { text: "已支付", tone: "good" },
  3: { text: "已核销", tone: "muted" },
  4: { text: "已取消", tone: "muted" },
  5: { text: "退款中", tone: "warn" },
  6: { text: "已退款", tone: "orange" },
};

const ORDER_FILTERS = [
  ["all", "全部订单"],
  ["2", "已支付"],
  ["5", "退款中"],
  ["6", "已退款"],
  ["4", "已取消"],
];

function Icon({ name, size = 18 }) {
  const common = {
    width: size,
    height: size,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 1.8,
    strokeLinecap: "round",
    strokeLinejoin: "round",
    "aria-hidden": true,
  };
  if (name === "arrow") return <svg {...common}><path d="M5 12h14M13 6l6 6-6 6" /></svg>;
  if (name === "bag") return <svg {...common}><path d="M6 8h12l1 12H5L6 8Z" /><path d="M9 8V6a3 3 0 0 1 6 0v2" /></svg>;
  if (name === "shield") return <svg {...common}><path d="M12 3 5 6v5c0 4.4 2.9 8.1 7 10 4.1-1.9 7-5.6 7-10V6l-7-3Z" /><path d="m9 12 2 2 4-4" /></svg>;
  if (name === "chat") return <svg {...common}><path d="M4 5h16v11H9l-5 4V5Z" /><path d="M8 9h8M8 12h5" /></svg>;
  if (name === "clock") return <svg {...common}><circle cx="12" cy="12" r="8.5" /><path d="M12 7v5l3 2" /></svg>;
  if (name === "user") return <svg {...common}><circle cx="12" cy="8" r="3.5" /><path d="M5 20c.8-3.5 3.2-5.2 7-5.2s6.2 1.7 7 5.2" /></svg>;
  if (name === "logout") return <svg {...common}><path d="M10 5H5v14h5" /><path d="M13 12h7M17 8l4 4-4 4" /></svg>;
  if (name === "spark") return <svg {...common}><path d="m12 3 1.7 5.3L19 10l-5.3 1.7L12 17l-1.7-5.3L5 10l5.3-1.7L12 3Z" /></svg>;
  return null;
}

function Brand() {
  return (
    <span className="brand">
      <span className="brand-mark"><span>店</span></span>
      <span className="brand-name">店见</span>
      <span className="brand-sub">本地生活</span>
    </span>
  );
}

function formatAmount(cents) {
  if (cents === null || cents === undefined) return "—";
  return `¥${(Number(cents) / 100).toFixed(2)}`;
}

function formatDate(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function Status({ status }) {
  const item = ORDER_STATUS[status] || { text: `状态 ${status}`, tone: "muted" };
  return <span className={`status status-${item.tone}`}>{item.text}</span>;
}

function LoginPage({ onLogin }) {
  const [phone, setPhone] = useState("13900000001");
  const [code, setCode] = useState("");
  const [agreed, setAgreed] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [sending, setSending] = useState(false);
  const [busy, setBusy] = useState(false);
  const [hint, setHint] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (seconds <= 0) return undefined;
    const timer = setInterval(() => setSeconds((value) => Math.max(0, value - 1)), 1000);
    return () => clearInterval(timer);
  }, [seconds]);

  async function sendCode() {
    if (!phone.trim() || sending || seconds > 0) return;
    setSending(true);
    setError("");
    setHint("");
    try {
      const demoCode = await sendLoginCode(phone.trim());
      if (demoCode) {
        setCode(demoCode);
        setHint("演示环境验证码已自动填入，直接登录即可。");
      } else {
        setHint("验证码已发送，请查看本地 Redis 或服务端日志。");
      }
      setSeconds(60);
    } catch (err) {
      setError(err.message);
    } finally {
      setSending(false);
    }
  }

  async function submit(event) {
    event.preventDefault();
    if (busy) return;
    if (!agreed) {
      setError("请先阅读并同意用户协议。");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const token = await loginWithCode(phone.trim(), code.trim());
      setToken(token);
      const user = await getMe();
      onLogin(user);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth">
      <section className="auth-visual">
        <div className="auth-orb auth-orb-one" />
        <div className="auth-orb auth-orb-two" />
        <div className="auth-visual-top"><Brand /></div>
        <div className="auth-visual-copy">
          <span className="eyebrow light">LOCAL LIFE, REIMAGINED</span>
          <h1>发现好店，<br /><em>记录好味与好时光。</em></h1>
          <p>附近好店、限时团购与真实探店笔记，一次逛个够。登录后可以下单、写笔记。</p>
          <div className="auth-points">
            <span><Icon name="spark" /> 附近好店</span>
            <span><Icon name="chat" /> 真实探店笔记</span>
            <span><Icon name="shield" /> 售后有保障</span>
          </div>
        </div>
        <div className="auth-visual-foot">DIANJIAN × LOCAL LIFE</div>
      </section>

      <section className="auth-side">
        <div className="auth-card">
          <div className="auth-card-head">
            <span className="auth-kicker">欢迎回来</span>
            <h2>登录店见</h2>
            <p>使用手机号登录，售后和订单会自动关联到同一个账号。</p>
          </div>
          <form onSubmit={submit}>
            <label className="field">
              <span>手机号</span>
              <input
                value={phone}
                onChange={(event) => setPhone(event.target.value)}
                placeholder="请输入 11 位手机号"
                inputMode="tel"
                maxLength={11}
                autoComplete="tel"
                required
              />
            </label>
            <label className="field">
              <span>验证码</span>
              <div className="code-row">
                <input
                  value={code}
                  onChange={(event) => setCode(event.target.value)}
                  placeholder="6 位验证码"
                  inputMode="numeric"
                  maxLength={6}
                  autoComplete="one-time-code"
                  required
                />
                <button type="button" className="code-button" onClick={sendCode} disabled={sending || seconds > 0 || !phone.trim()}>
                  {sending ? "发送中" : seconds > 0 ? `${seconds}s` : "发送验证码"}
                </button>
              </div>
            </label>
            {hint && <p className="form-hint">{hint}</p>}
            {error && <p className="form-error" role="alert">{error}</p>}
            <label className="agreement">
              <input type="checkbox" checked={agreed} onChange={(event) => setAgreed(event.target.checked)} />
              <span>我已阅读并同意《店见用户服务协议》和《隐私政策》</span>
            </label>
            <button className="button button-dark button-wide" disabled={busy}>
              {busy ? "登录中..." : "登录"}
              {!busy && <Icon name="arrow" />}
            </button>
          </form>
          <p className="auth-note">未注册的手机号验证后会自动创建账户。演示账号：13900000001。</p>
        </div>
      </section>
    </main>
  );
}

function Header({ user, route, onNavigate, onLogout }) {
  return (
    <header className="site-header">
      <button className="brand-button" onClick={() => onNavigate("/")}><Brand /></button>
      <nav className="site-nav">
        <button className={route.name === "home" ? "active" : ""} onClick={() => onNavigate("/")}>首页</button>
        <button className={route.name === "shops" ? "active" : ""} onClick={() => onNavigate("/shops")}>发现好店</button>
        <button className={route.name === "blogs" || route.name === "blog" ? "active" : ""} onClick={() => onNavigate("/blogs")}>探店笔记</button>
        <button className={route.name === "orders" ? "active" : ""} onClick={() => onNavigate("/orders")}>我的订单</button>
      </nav>
      <div className="user-area">
        <button className="user-chip" onClick={() => onNavigate("/profile")} title="个人中心"><span className="user-avatar">{(user.nickName || user.username || "用")[0]}</span><span>{user.nickName || user.username}</span></button>
        <button className="icon-button" title="退出登录" onClick={onLogout}><Icon name="logout" /></button>
      </div>
    </header>
  );
}

function OrderCard({ order, onAgent, agentBusy, onPay, paying }) {
  return (
    <article className="order-card">
      <div className="order-card-top">
        <div className="order-icon"><Icon name="bag" size={20} /></div>
        <div className="order-title">
          <strong>{order.title || "代金券"}</strong>
          <span>订单号 {order.orderId}</span>
        </div>
        <Status status={order.status} />
      </div>
      <div className="order-meta">
        <span>支付金额 <b>{formatAmount(order.payValue)}</b></span>
        <span>下单时间 <b>{formatDate(order.createTime)}</b></span>
      </div>
      <div className="order-card-foot">
        <span className="order-hint">
          {order.status === 1 ? "待支付，支付后可申请售后" : order.status === 2 ? "已支付，可申请售后" : order.status === 5 ? "退款处理中，请耐心等待" : order.status === 6 ? "退款已完成" : "如有问题可联系客服"}
        </span>
        {order.status === 1 ? (
          <button className="button button-orange" onClick={() => onPay?.(order.orderId)} disabled={paying || !onPay}>
            {paying ? "支付中..." : onPay ? "模拟支付" : "去订单页支付"}
          </button>
        ) : (
          <button className="button button-ghost" onClick={onAgent} disabled={agentBusy}>
            {order.status === 2 ? "去售后" : "查看进度"} <Icon name="arrow" size={16} />
          </button>
        )}
      </div>
    </article>
  );
}

function HomePage({ user, orders, loading, onNavigate, onAgent, agentBusy }) {
  const preview = orders.slice(0, 3);
  const [shops, setShops] = useState([]);
  const [blogs, setBlogs] = useState([]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const types = await getShopTypes();
        if (!cancelled && types?.length) setShops(await getShopsByType(types[0].id) || []);
        if (!cancelled) setBlogs((await getHotBlogs(1) || []).slice(0, 3));
      } catch {
        // 首页预览失败不阻塞核心售后入口
      }
    })();
    return () => { cancelled = true; };
  }, []);

  async function likeHomeBlog(blog) {
    try {
      await likeBlog(blog.id);
      setBlogs((old) => old.map((item) => item.id === blog.id
        ? { ...item, isLike: !item.isLike, liked: Number(item.liked || 0) + (item.isLike ? -1 : 1) }
        : item));
    } catch {
      // 首页不做强制错误提示
    }
  }

  return (
    <main className="page">
      <section className="hero">
        <div className="hero-copy">
          <span className="eyebrow">店见 · 本地生活</span>
          <h1>发现好店，<br /><em>记录每一次到店。</em></h1>
          <p>附近好店、限时秒杀、真实探店笔记。先逛再买，发现值得一去的地方。</p>
          <div className="hero-actions">
            <button className="button button-orange" onClick={() => onNavigate("/shops")}>
              发现好店 <Icon name="arrow" />
            </button>
            <button className="button button-outline" onClick={() => onNavigate("/blog/edit")}>写探店笔记</button>
          </div>
          <div className="hero-stats">
            <span><strong>10+</strong> 店铺类型</span>
            <span><strong>真实</strong> 探店笔记</span>
            <span><strong>本地</strong> 好店推荐</span>
          </div>
        </div>
        <div className="hero-art home-hero-art">
          <div className="art-glow" />
          <div className="art-card art-card-main home-place-card">
            <div className="art-card-head"><span>今日好店</span><span className="art-dot" /></div>
            <Cover value={shops[0]?.images} label={shops[0]?.name || "店见"} className="home-art-cover" />
            <div className="home-place-meta">
              <strong>{shops[0]?.name || "发现你附近的好店"}</strong>
              <span>{shops[0]?.area || "本地生活"} · 人均 ¥{shops[0]?.avgPrice ?? "—"}</span>
            </div>
            <div className="home-place-foot"><span>★ {Number(shops[0]?.score || 0).toFixed(1)}</span><span>{shops[0]?.sold ?? 0} 人去过</span><span className="home-place-link">去看看 →</span></div>
          </div>
          <div className="art-card art-card-float"><span className="art-float-icon"><Icon name="spark" /></span><div><strong>今日探店灵感</strong><span>{blogs[0]?.title || "去附近走走，发现一家好店"}</span></div></div>
          <div className="art-badge"><Icon name="bag" /> 到店好券</div>
        </div>
      </section>

      <section className="feature-row">
        <article className="feature-card"><span className="feature-icon orange"><Icon name="bag" /></span><h3>附近好店</h3><p>按类型浏览、按名字搜索，附近的好店和到店好券都在这里。</p></article>
        <article className="feature-card"><span className="feature-icon green"><Icon name="clock" /></span><h3>限时好券</h3><p>店铺优惠券与秒杀活动直接下单，抢到就是赚到。</p></article>
        <article className="feature-card"><span className="feature-icon blue"><Icon name="spark" /></span><h3>真实笔记</h3><p>看大家最近去了哪里、吃了什么，也把你的体验写下来。</p></article>
      </section>

      <section className="home-highlights">
        <SectionHead eyebrow="NEARBY SHOPS" title="附近好店" action={<button className="text-link" onClick={() => onNavigate("/shops")}>全部好店 <Icon name="arrow" size={16} /></button>} />
        <div className="shop-grid">{shops.slice(0, 3).map((shop) => <ShopCard key={shop.id} shop={shop} onOpen={(id) => onNavigate(`/shop/${id}`)} />)}</div>
      </section>

      <section className="home-highlights">
        <SectionHead eyebrow="STORIES" title="热门探店笔记" action={<button className="text-link" onClick={() => onNavigate("/blogs")}>全部笔记 <Icon name="arrow" size={16} /></button>} />
        <div className="blog-grid">{blogs.map((blog) => <BlogCard key={blog.id} blog={blog} onOpen={(id) => onNavigate(`/blog/${id}`)} onLike={likeHomeBlog} />)}</div>
      </section>

      <section className="section-head home-orders-head">
        <div><span className="eyebrow">MY ORDERS</span><h2>最近订单</h2></div>
        <button className="text-link" onClick={() => onNavigate("/orders")}>查看全部 <Icon name="arrow" size={16} /></button>
      </section>
      {loading ? <div className="skeleton-row"><span /><span /><span /></div> : preview.length ? (
        <div className="order-grid">{preview.map((order) => <OrderCard key={order.orderId} order={order} onAgent={onAgent} agentBusy={agentBusy} />)}</div>
      ) : (
        <div className="empty-card"><Icon name="bag" size={28} /><h3>还没有订单</h3><p>下单后，订单会自动出现在这里。</p></div>
      )}

      <section className="after-sales-band">
        <div>
          <span className="eyebrow">AFTER-SALES</span>
          <h2>订单有问题？去售后。</h2>
          <p>7 天无理由退货、退款进度可查、人工审核可追踪。需要时再进入售后 Agent。</p>
        </div>
        <div className="after-sales-actions">
          <button className="button button-ghost" onClick={onAgent} disabled={agentBusy}>{agentBusy ? "正在交接..." : "去售后"}</button>
          <button className="button button-ghost" onClick={() => onNavigate("/orders")}>查看订单</button>
        </div>
      </section>
    </main>
  );
}

function OrdersPage({ orders, loading, onAgent, agentBusy, onRefresh }) {
  const [filter, setFilter] = useState("all");
  const [paying, setPaying] = useState("");
  const [payMessage, setPayMessage] = useState("");
  const [payError, setPayError] = useState("");
  const visible = useMemo(
    () => (filter === "all" ? orders : orders.filter((order) => String(order.status) === filter)),
    [orders, filter],
  );

  async function handlePay(orderId) {
    if (paying) return;
    setPaying(String(orderId));
    setPayMessage("");
    setPayError("");
    try {
      await payOrder(orderId);
      setPayMessage("支付成功，订单已变为已支付，可以去售后了。");
      await onRefresh();
    } catch (err) {
      setPayError(err.message);
    } finally {
      setPaying("");
    }
  }
  return (
    <main className="page page-orders">
      <section className="orders-head">
        <div><span className="eyebrow">MY ORDERS</span><h1>我的订单</h1><p>订单来自店见后端，售后和退款以权威记录为准。</p></div>
        <div className="orders-count"><strong>{orders.length}</strong><span>笔订单</span></div>
      </section>
      <div className="filter-row">
        {ORDER_FILTERS.map(([key, label]) => (
          <button key={key} className={filter === key ? "active" : ""} onClick={() => setFilter(key)}>{label}</button>
        ))}
      </div>
      {payMessage && <p className="form-hint" role="status">{payMessage}</p>}
      {payError && <p className="error" role="alert">{payError}</p>}
      {loading ? <div className="skeleton-list"><span /><span /><span /></div> : visible.length ? (
        <div className="order-grid order-grid-full">{visible.map((order) => <OrderCard key={order.orderId} order={order} onAgent={onAgent} agentBusy={agentBusy} onPay={handlePay} paying={paying === String(order.orderId)} />)}</div>
      ) : (
        <div className="empty-card"><Icon name="bag" size={28} /><h3>这个筛选下没有订单</h3><p>切换筛选，或先去首页看看。</p></div>
      )}
      <div className="orders-note"><Icon name="shield" size={16} /> 售后申请会进入人工审核，未审核通过前不会产生退款。</div>
    </main>
  );
}

function parseRoute() {
  const path = window.location.pathname.replace(/\/+$/, "") || "/";
  if (path === "/orders") return { name: "orders", path };
  if (path === "/shops") return { name: "shops", path };
  if (path === "/blogs") return { name: "blogs", path };
  if (path === "/profile") return { name: "profile", path };
  if (path === "/blog/edit") return { name: "blog-edit", path };
  if (path.startsWith("/blog/")) {
    const id = path.split("/")[2];
    if (id) return { name: "blog", id, path };
  }
  if (path.startsWith("/shop/")) {
    const id = path.split("/")[2];
    if (id) return { name: "shop", id, path };
  }
  return { name: "home", path: "/" };
}

function App() {
  const [user, setUser] = useState(null);
  const [booting, setBooting] = useState(true);
  const [route, setRoute] = useState(parseRoute);
  const [orders, setOrders] = useState([]);
  const [ordersLoading, setOrdersLoading] = useState(false);
  const [agentBusy, setAgentBusy] = useState(false);
  const [error, setError] = useState("");

  const navigate = useCallback((path) => {
    window.history.pushState({}, "", path);
    setRoute(parseRoute());
    window.scrollTo({ top: 0, behavior: "smooth" });
  }, []);

  useEffect(() => {
    const onPop = () => setRoute(parseRoute());
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  useEffect(() => {
    if (!getToken()) {
      setBooting(false);
      return;
    }
    getMe()
      .then((data) => setUser(data))
      .catch(() => setToken(""))
      .finally(() => setBooting(false));
  }, []);

  const refreshOrders = useCallback(async () => {
    if (!user) return;
    setOrdersLoading(true);
    setError("");
    try {
      setOrders(await listOrders());
    } catch (err) {
      setError(err.message);
    } finally {
      setOrdersLoading(false);
    }
  }, [user]);

  useEffect(() => { refreshOrders(); }, [refreshOrders]);

  async function onLogin(nextUser) {
    setUser(nextUser);
    window.history.replaceState({}, "", "/");
    setRoute(parseRoute());
  }

  async function onLogout() {
    await clearSession();
    setUser(null);
    setOrders([]);
    window.history.replaceState({}, "", "/");
    setRoute(parseRoute());
  }

  async function goAgent() {
    if (agentBusy) return;
    setAgentBusy(true);
    setError("");
    try {
      const data = await issueHandoffTicket();
      if (!data?.ticket) throw new Error("未获取到 handoff ticket");
      window.location.href = `http://localhost:8000/api/auth/handoff?ticket=${encodeURIComponent(data.ticket)}`;
    } catch (err) {
      setError(err.message);
      setAgentBusy(false);
    }
  }

  if (booting) return <div className="boot"><span className="boot-mark">店</span><p>正在准备...</p></div>;
  if (!user) return <LoginPage onLogin={onLogin} />;

  let content;
  if (route.name === "orders") {
    content = <OrdersPage orders={orders} loading={ordersLoading} onAgent={goAgent} agentBusy={agentBusy} onRefresh={refreshOrders} />;
  } else if (route.name === "shops") {
    content = <DiscoverPage onOpenShop={(id) => navigate(`/shop/${id}`)} />;
  } else if (route.name === "shop") {
    content = <ShopDetailPage id={route.id} onOpenBlog={(id) => navigate(`/blog/${id}`)} onBack={() => navigate("/shops")} />;
  } else if (route.name === "blogs") {
    content = <BlogFeedPage user={user} onOpenBlog={(id) => navigate(`/blog/${id}`)} onEdit={() => navigate("/blog/edit")} />;
  } else if (route.name === "blog") {
    content = <BlogDetailPage id={route.id} user={user} onBack={() => navigate("/blogs")} />;
  } else if (route.name === "blog-edit") {
    content = <BlogEditPage onCancel={() => navigate("/blogs")} onPublished={(id) => navigate(id ? `/blog/${id}` : "/blogs")} />;
  } else if (route.name === "profile") {
    content = <ProfilePage user={user} onOpenBlog={(id) => navigate(`/blog/${id}`)} onEdit={() => navigate("/blog/edit")} onAgent={goAgent} agentBusy={agentBusy} onOrders={() => navigate("/orders")} />;
  } else {
    content = <HomePage user={user} orders={orders} loading={ordersLoading} onNavigate={navigate} onAgent={goAgent} agentBusy={agentBusy} />;
  }

  return (
    <div className="app">
      <Header user={user} route={route} onNavigate={navigate} onLogout={onLogout} />
      {error && <div className="global-error" role="alert"><span>{error}</span><button onClick={() => setError("")}>×</button></div>}
      {content}
      <footer className="site-footer"><Brand /><span>发现好店 · 记录每一次到店</span><span>售后 Agent · HITL 审核</span></footer>
    </div>
  );
}

export default App;
