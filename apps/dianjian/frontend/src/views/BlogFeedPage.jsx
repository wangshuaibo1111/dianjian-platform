import { useCallback, useEffect, useState } from "react";
import { getHotBlogs, getFollowFeed, getMyBlogs, likeBlog } from "../api.js";
import { BlogCard, EmptyState, LoadingCards } from "../components/Shared.jsx";

const TABS = [
  ["hot", "热门笔记"],
  ["follow", "关注动态"],
  ["mine", "我的笔记"],
];

export default function BlogFeedPage({ user, onOpenBlog, onEdit }) {
  const [tab, setTab] = useState("hot");
  const [blogs, setBlogs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      let data;
      if (tab === "hot") data = await getHotBlogs(1);
      else if (tab === "mine") data = await getMyBlogs(1);
      else {
        const feed = await getFollowFeed(Date.now(), 0);
        data = feed?.list || [];
      }
      setBlogs(data || []);
    } catch (err) {
      setError(err.message);
      setBlogs([]);
    } finally {
      setLoading(false);
    }
  }, [tab]);

  useEffect(() => { load(); }, [load]);

  useEffect(() => {
    const handleFollowChange = () => {
      if (tab === "follow") load();
    };
    window.addEventListener("follow-changed", handleFollowChange);
    return () => window.removeEventListener("follow-changed", handleFollowChange);
  }, [tab, load]);

  async function handleLike(blog) {
    try {
      await likeBlog(blog.id);
      setBlogs((old) => old.map((item) => item.id === blog.id
        ? { ...item, isLike: !item.isLike, liked: Number(item.liked || 0) + (item.isLike ? -1 : 1) }
        : item));
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <main className="page page-sub">
      <section className="page-hero small">
        <span className="eyebrow">STORIES</span>
        <h1>探店笔记</h1>
        <p>看看大家最近发现了什么好店，也可以分享你的体验。</p>
        <button className="button button-orange" onClick={onEdit}>写一篇笔记</button>
      </section>

      <div className="filter-row">
        {TABS.map(([key, label]) => (
          <button key={key} className={tab === key ? "active" : ""} onClick={() => setTab(key)}>
            {key === "mine" ? `${label}（${user.nickName || user.username}）` : label}
          </button>
        ))}
      </div>

      {error && <p className="error" role="alert">{error}</p>}
      {loading ? <LoadingCards /> : blogs.length ? (
        <div className="blog-grid">{blogs.map((blog) => <BlogCard key={blog.id} blog={blog} onOpen={onOpenBlog} onLike={handleLike} />)}</div>
      ) : (
        <EmptyState
          icon="✎"
          title={tab === "mine" ? "你还没有发布笔记" : tab === "follow" ? "关注的人还没有更新" : "暂无笔记"}
          description={tab === "mine" ? "写下第一篇探店体验吧。" : "去发现好店，关注喜欢的作者。"}
          action={tab === "mine" ? <button className="button button-ghost" onClick={onEdit}>写第一篇笔记</button> : null}
        />
      )}
    </main>
  );
}
