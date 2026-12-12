import { useEffect, useState } from "react";
import { saveBlog, searchShops } from "../api.js";

export default function BlogEditPage({ onCancel, onPublished }) {
  const [form, setForm] = useState({ title: "", content: "", shopId: "", images: "" });
  const [shops, setShops] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    searchShops("", 1).then((data) => setShops(data || [])).catch(() => {});
  }, []);

  function update(key, value) {
    setForm((old) => ({ ...old, [key]: value }));
  }

  async function submit(event) {
    event.preventDefault();
    if (busy) return;
    if (!form.title.trim() || !form.content.trim()) {
      setError("标题和正文不能为空。");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const id = await saveBlog({
        title: form.title.trim(),
        content: form.content.trim(),
        shopId: form.shopId ? Number(form.shopId) : null,
        images: form.images.trim(),
      });
      onPublished(id);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="page page-sub narrow">
      <button className="text-link back-link" onClick={onCancel}>← 返回笔记</button>
      <section className="page-hero small">
        <span className="eyebrow">WRITE A STORY</span>
        <h1>写一篇探店笔记</h1>
        <p>分享你最近发现的好店，标题和正文会展示在热门/关注流里。</p>
      </section>
      <form className="panel-card editor-form" onSubmit={submit}>
        <label className="field"><span>标题</span><input maxLength={100} value={form.title} onChange={(event) => update("title", event.target.value)} placeholder="例如：藏在巷子里的宝藏烧烤" required /></label>
        <label className="field"><span>关联店铺（可选）</span><select value={form.shopId} onChange={(event) => update("shopId", event.target.value)}><option value="">不关联店铺</option>{shops.map((shop) => <option key={shop.id} value={shop.id}>{shop.name}</option>)}</select></label>
        <label className="field"><span>图片 URL（可选，多张用英文逗号分隔）</span><input value={form.images} onChange={(event) => update("images", event.target.value)} placeholder="https://..." /></label>
        <label className="field"><span>正文</span><textarea rows={12} maxLength={5000} value={form.content} onChange={(event) => update("content", event.target.value)} placeholder="环境、服务、推荐菜……" required /></label>
        {error && <p className="form-error" role="alert">{error}</p>}
        <div className="after-sales-actions">
          <button className="button button-orange" disabled={busy}>{busy ? "发布中..." : "发布笔记"}</button>
          <button type="button" className="button button-ghost" onClick={onCancel} disabled={busy}>取消</button>
        </div>
      </form>
    </main>
  );
}
