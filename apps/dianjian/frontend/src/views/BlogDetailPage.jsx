import { useEffect, useState } from "react";
import { getBlog, getBlogLikes, likeBlog, isFollowing, followUser } from "../api.js";
import { Cover, EmptyState, ImageLightbox } from "../components/Shared.jsx";

export default function BlogDetailPage({ id, user, onBack }) {
  const [blog, setBlog] = useState(null);
  const [likes, setLikes] = useState([]);
  const [following, setFollowing] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [zoom, setZoom] = useState("");

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError("");
    Promise.all([getBlog(id), getBlogLikes(id)]).then(async ([blogData, likesData]) => {
      if (cancelled) return;
      setBlog(blogData);
      setLikes(likesData || []);
      if (blogData?.userId && blogData.userId !== user.id) {
        try { setFollowing(Boolean(await isFollowing(blogData.userId))); } catch { /* ignore */ }
      }
    }).catch((err) => !cancelled && setError(err.message))
      .finally(() => !cancelled && setLoading(false));
    return () => { cancelled = true; };
  }, [id, user.id]);

  async function handleLike() {
    try {
      await likeBlog(id);
      setBlog((old) => old ? { ...old, isLike: !old.isLike, liked: Number(old.liked || 0) + (old.isLike ? -1 : 1) } : old);
    } catch (err) { setError(err.message); }
  }

  async function toggleFollow() {
    if (!blog?.userId) return;
    try {
      await followUser(blog.userId, !following);
      setFollowing((value) => !value);
      window.dispatchEvent(new Event("follow-changed"));
    } catch (err) { setError(err.message); }
  }

  if (loading) return <main className="page page-sub"><div className="loading-state">正在加载笔记...</div></main>;
  if (!blog) return <main className="page page-sub"><EmptyState icon="✎" title="笔记不存在" description={error || "这篇笔记可能已被删除。"} action={<button className="button button-ghost" onClick={onBack}>返回笔记列表</button>} /></main>;

  const images = String(blog.images || "").split(",").map((value) => value.trim()).filter((value) => /^https?:\/\//i.test(value) || value.startsWith("/blogs/"));
  const isSelf = String(blog.userId) === String(user.id);

  return (
    <main className="page page-sub">
      <button className="text-link back-link" onClick={onBack}>← 返回笔记</button>
      <article className="blog-detail">
        <span className="eyebrow">STORY</span>
        <h1>{blog.title || "无标题笔记"}</h1>
        <div className="blog-detail-author">
          <span className="user-avatar">{(blog.name || "用")[0]}</span>
          <div><strong>{blog.name || "匿名用户"}</strong><span>{blog.createTime ? new Date(blog.createTime).toLocaleString("zh-CN") : ""}</span></div>
          {!isSelf && <button className="button button-ghost" onClick={toggleFollow}>{following ? "已关注" : "关注作者"}</button>}
          <button className={`like-button ${blog.isLike ? "liked" : ""}`} onClick={handleLike}>♥ {blog.liked ?? 0}</button>
        </div>
        {images.length > 0 && <div className="blog-detail-images">{images.map((src, index) => <img key={index} src={src} alt={`笔记图片 ${index + 1}`} style={{ cursor: "zoom-in" }} onClick={() => setZoom(src)} />)}</div>}
        {!images.length && <Cover value={blog.images} label={blog.title} className="blog-detail-cover" kind="blog" />}
        <div className="blog-content">{blog.content || "作者还没有写正文。"}</div>
        {likes.length > 0 && (
          <div className="panel-card likes-card">
            <h3>点赞的人</h3>
            <div className="likes-row">{likes.map((item) => <span key={item.id} className="author"><span className="mini-avatar">{(item.nickName || "用")[0]}</span>{item.nickName || item.username || "用户"}</span>)}</div>
          </div>
        )}
      </article>
      <ImageLightbox src={zoom} onClose={() => setZoom("")} />
    </main>
  );
}
