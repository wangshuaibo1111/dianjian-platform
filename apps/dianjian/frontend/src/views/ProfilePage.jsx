import { useEffect, useState } from "react";
import { getMyBlogs, getSignCount, getSignStatus, getUser, getUserInfo, signIn } from "../api.js";
import { BlogCard, EmptyState, LoadingCards } from "../components/Shared.jsx";

export default function ProfilePage({ user, onOpenBlog, onEdit, onAgent, agentBusy, onOrders }) {
  const [profile, setProfile] = useState(null);
  const [info, setInfo] = useState(null);
  const [signCount, setSignCount] = useState(null);
  const [signed, setSigned] = useState(false);
  const [toast, setToast] = useState("");
  const [blogs, setBlogs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    Promise.all([getUser(user.id), getUserInfo(user.id), getSignCount(), getSignStatus(), getMyBlogs(1)])
      .then(([profileData, infoData, count, signStatus, blogData]) => {
        if (cancelled) return;
        setProfile(profileData || user);
        setInfo(infoData || null);
        setSignCount(count ?? 0);
        setSigned(Boolean(signStatus));
        setBlogs(blogData || []);
      })
      .catch((err) => !cancelled && setError(err.message))
      .finally(() => !cancelled && setLoading(false));
    return () => { cancelled = true; };
  }, [user]);

  useEffect(() => {
    if (!toast) return undefined;
    const timer = setTimeout(() => setToast(""), 2600);
    return () => clearTimeout(timer);
  }, [toast]);

  async function handleSign() {
    if (busy || signed) return;
    setBusy(true);
    setError("");
    try {
      await signIn();
      setSigned(true);
      setSignCount(await getSignCount());
      setToast("签到成功。");
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="page page-sub">
      <section className="profile-hero panel-card">
        <div className="profile-avatar">{(profile?.nickName || user.nickName || "用")[0]}</div>
        <div className="profile-main">
          <span className="eyebrow">MY PROFILE</span>
          <h1>{profile?.nickName || user.nickName || user.username}</h1>
          <p className="muted">{info?.introduce || "这个人很懒，还没有写简介。"}</p>
          <div className="profile-stats">
            <span><strong>{info?.fans ?? 0}</strong> 粉丝</span>
            <span><strong>{info?.followee ?? 0}</strong> 关注</span>
            <span><strong>{info?.credits ?? 0}</strong> 积分</span>
            <span><strong>{signCount ?? "—"}</strong> 本月连续签到</span>
          </div>
        </div>
        <div className="profile-actions">
          <button className="button button-orange" onClick={handleSign} disabled={busy || signed}>{busy ? "签到中..." : signed ? "今日已签到" : "今日签到"}</button>
          <button className="button button-ghost" onClick={onOrders}>我的订单</button>
          <button className="button button-ghost" onClick={onAgent} disabled={agentBusy}>{agentBusy ? "交接中..." : "售后 Agent"}</button>
        </div>
      </section>

      {toast && <div className="toast" role="status">{toast}</div>}
      {error && <p className="error" role="alert">{error}</p>}

      <section className="detail-columns profile-columns">
        <div>
          <div className="section-head"><div><span className="eyebrow">MY NOTES</span><h2>我的探店笔记</h2></div><button className="text-link" onClick={onEdit}>写一篇 →</button></div>
          {loading ? <LoadingCards /> : blogs.length ? <div className="blog-grid">{blogs.map((blog) => <BlogCard key={blog.id} blog={blog} onOpen={onOpenBlog} />)}</div> : <EmptyState icon="✎" title="还没有笔记" description="写下第一篇探店体验吧。" action={<button className="button button-ghost" onClick={onEdit}>写笔记</button>} />}
        </div>
        <aside className="detail-side">
          <div className="panel-card">
            <h3>账户信息</h3>
            <p className="muted">城市</p><p>{info?.city || "未填写"}</p>
            <p className="muted">会员等级</p><p>{info?.level ?? 0} 级</p>
            <p className="muted">用户 ID</p><p>{user.id}</p>
          </div>
        </aside>
      </section>
    </main>
  );
}
