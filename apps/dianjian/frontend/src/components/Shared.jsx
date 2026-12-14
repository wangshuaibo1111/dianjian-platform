import { useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";

export function firstImage(value) {
  if (!value) return "";
  const first = String(value).split(",")[0].trim();
  return /^https?:\/\//i.test(first) || first.startsWith("/blogs/") ? first : "";
}

export function ImageLightbox({ src, onClose }) {
  useEffect(() => {
    if (!src) return undefined;
    const onKey = (event) => { if (event.key === "Escape") onClose?.(); };
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = previous;
      window.removeEventListener("keydown", onKey);
    };
  }, [src, onClose]);
  if (!src) return null;
  return createPortal(
    <div className="image-lightbox" role="dialog" aria-modal="true" onClick={onClose}>
      <button className="image-lightbox-close" onClick={onClose} aria-label="关闭图片">×</button>
      <img src={src} alt="笔记图片大图" onClick={(event) => event.stopPropagation()} />
    </div>,
    document.body,
  );
}

export function Cover({ value, label = "店", className = "", kind = "shop", onZoom }) {
  const src = firstImage(value);
  const initial = (label || "店").slice(0, 1);
  if (src) {
    return (
      <img
        className={`cover ${className}`}
        src={src}
        alt={label}
        loading="lazy"
        onClick={onZoom ? (event) => { event.stopPropagation(); onZoom(src); } : undefined}
        style={onZoom ? { cursor: "zoom-in" } : undefined}
      />
    );
  }
  return (
    <div className={`cover cover-fallback ${kind === "blog" ? "cover-blog" : ""} ${className}`} aria-hidden="true">
      <span>{kind === "blog" ? "探店笔记" : initial}</span>
    </div>
  );
}

export function SectionHead({ eyebrow, title, action }) {
  return (
    <div className="section-head">
      <div>
        <span className="eyebrow">{eyebrow}</span>
        <h2>{title}</h2>
      </div>
      {action}
    </div>
  );
}

export function EmptyState({ icon = "○", title, description, action }) {
  return (
    <div className="empty-card">
      <span className="empty-icon">{icon}</span>
      <h3>{title}</h3>
      {description && <p>{description}</p>}
      {action}
    </div>
  );
}

export function LoadingCards({ count = 3 }) {
  return <div className="skeleton-row">{Array.from({ length: count }, (_, index) => <span key={index} />)}</div>;
}

export function ShopCard({ shop, onOpen }) {
  const score = Number(shop.score || 0).toFixed(1);
  return (
    <article className="shop-card">
      <button className="card-cover-button" onClick={() => onOpen(shop.id)}>
        <Cover value={shop.images} label={shop.name} className="shop-cover" />
        <span className="shop-score">{score} 分</span>
      </button>
      <div className="shop-card-body">
        <button className="card-title" onClick={() => onOpen(shop.id)}>{shop.name}</button>
        <p className="muted">{shop.area || "本地生活"} · {shop.address || "地址待补充"}</p>
        <div className="shop-meta">
          <span>人均 ¥{shop.avgPrice ?? "—"}</span>
          <span>已售 {shop.sold ?? 0}</span>
          <span>{shop.comments ?? 0} 条评价</span>
        </div>
        <button className="button button-ghost" onClick={() => onOpen(shop.id)}>查看店铺</button>
      </div>
    </article>
  );
}

export function BlogCard({ blog, onOpen, onLike, compact = false }) {
  const liked = useMemo(() => Number(blog.liked || 0), [blog.liked]);
  const [zoom, setZoom] = useState("");
  return (
    <article className={`blog-card ${compact ? "compact" : ""}`}>
      <button className="card-cover-button" onClick={() => onOpen(blog.id)}>
        <Cover value={blog.images} label={blog.title || "笔记"} className="blog-cover" kind="blog" onZoom={setZoom} />
      </button>
      <div className="blog-card-body">
        <button className="card-title" onClick={() => onOpen(blog.id)}>{blog.title || "无标题笔记"}</button>
        <p className="blog-excerpt">{blog.content || "作者还没有写正文。"}</p>
        <div className="blog-card-foot">
          <span className="author"><span className="mini-avatar">{(blog.name || "用")[0]}</span>{blog.name || "匿名用户"}</span>
          <button className={`like-button ${blog.isLike ? "liked" : ""}`} onClick={() => onLike?.(blog)}>
            ♥ {liked}
          </button>
        </div>
      </div>
      <ImageLightbox src={zoom} onClose={() => setZoom("")} />
    </article>
  );
}
