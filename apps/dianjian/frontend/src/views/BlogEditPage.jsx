import { useEffect, useMemo, useState } from "react";
import { getNearbyShops, saveBlog, uploadBlogImage } from "../api.js";

const DEMO_LOCATIONS = [
  { key: "daguan", label: "杭州 · 大关金华路", x: 120.1492, y: 30.3161 },
  { key: "gongchen", label: "杭州 · 拱宸桥上塘路", x: 120.1515, y: 30.3334 },
  { key: "yunhe", label: "杭州 · 运河上街", x: 120.1467, y: 30.3127 },
];

function imageList(value) {
  return String(value || "").split(",").map((item) => item.trim()).filter(Boolean);
}

export default function BlogEditPage({ onCancel, onPublished }) {
  const [form, setForm] = useState({ title: "", content: "", shopId: "", images: "" });
  const [locationKey, setLocationKey] = useState(DEMO_LOCATIONS[0].key);
  const [nearbyShops, setNearbyShops] = useState([]);
  const [nearbyLoading, setNearbyLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const location = DEMO_LOCATIONS.find((item) => item.key === locationKey) || DEMO_LOCATIONS[0];
  const previews = useMemo(() => imageList(form.images), [form.images]);

  useEffect(() => {
    let cancelled = false;
    setNearbyLoading(true);
    getNearbyShops(location.x, location.y, 10)
      .then((data) => {
        if (!cancelled) setNearbyShops(data || []);
      })
      .catch((err) => {
        if (!cancelled) {
          setNearbyShops([]);
          setError(err.message);
        }
      })
      .finally(() => !cancelled && setNearbyLoading(false));
    return () => { cancelled = true; };
  }, [location.x, location.y]);

  function update(key, value) {
    setForm((old) => ({ ...old, [key]: value }));
  }

  async function handleFiles(event) {
    const files = Array.from(event.target.files || []);
    if (!files.length || uploading) return;
    setUploading(true);
    setError("");
    try {
      const paths = [];
      for (const file of files) {
        const path = await uploadBlogImage(file);
        if (path) paths.push(path);
      }
      if (paths.length) {
        update("images", [...imageList(form.images), ...paths].join(","));
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setUploading(false);
      event.target.value = "";
    }
  }

  function removeImage(src) {
    update("images", imageList(form.images).filter((item) => item !== src).join(","));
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
        <p>选择演示位置，从附近真实店铺中选一家，再上传你拍的照片。</p>
      </section>
      <form className="panel-card editor-form" onSubmit={submit}>
        <label className="field">
          <span>标题</span>
          <input maxLength={100} value={form.title} onChange={(event) => update("title", event.target.value)} placeholder="例如：藏在巷子里的宝藏烧烤" required />
        </label>

        <div className="field">
          <span>演示当前位置（经纬度）</span>
          <select value={locationKey} onChange={(event) => setLocationKey(event.target.value)}>
            {DEMO_LOCATIONS.map((item) => (
              <option key={item.key} value={item.key}>{item.label} · {item.x}, {item.y}</option>
            ))}
          </select>
        </div>

        <div className="field">
          <span>附近店铺（按距离排序）</span>
          {nearbyLoading ? <p className="muted">正在查询附近店铺...</p> : (
            <div className="nearby-shops">
              <button type="button" className={`nearby-shop ${!form.shopId ? "active" : ""}`} onClick={() => update("shopId", "")}>
                <strong>不关联店铺</strong>
                <span>只发笔记</span>
              </button>
              {nearbyShops.map((shop) => {
                const km = shop.distance == null ? null : (Number(shop.distance) / 1000).toFixed(1);
                return (
                  <button type="button" key={shop.id} className={`nearby-shop ${String(form.shopId) === String(shop.id) ? "active" : ""}`} onClick={() => update("shopId", String(shop.id))}>
                    <strong>{shop.name}</strong>
                    <span>{shop.area || "本地生活"}{km ? ` · 约 ${km} km` : ""}</span>
                  </button>
                );
              })}
              {nearbyShops.length === 0 && <p className="muted">这个位置附近没有找到店铺，可以换一个演示位置。</p>}
            </div>
          )}
        </div>

        <div className="field">
          <span>笔记图片</span>
          <label className={`upload-zone ${uploading ? "busy" : ""}`}>
            <input type="file" accept="image/*" multiple onChange={handleFiles} disabled={uploading} hidden />
            <span className="upload-zone-icon">＋</span>
            <span className="upload-zone-copy">
              <strong>{uploading ? "正在上传..." : "上传图片"}</strong>
              <span>支持 JPG / PNG / WebP，可多选</span>
            </span>
          </label>
          {previews.length > 0 && (
            <div className="editor-images">
              {previews.map((src) => (
                <div className="editor-image" key={src}>
                  <img src={src} alt="笔记图片预览" />
                  <button type="button" onClick={() => removeImage(src)} title="移除图片">×</button>
                </div>
              ))}
            </div>
          )}
        </div>

        <label className="field">
          <span>正文</span>
          <textarea rows={12} maxLength={5000} value={form.content} onChange={(event) => update("content", event.target.value)} placeholder="环境、服务、推荐菜……" required />
        </label>
        {error && <p className="form-error" role="alert">{error}</p>}
        <div className="after-sales-actions">
          <button className="button button-orange" disabled={busy || uploading || !form.title.trim() || !form.content.trim()}>{busy ? "发布中..." : "发布笔记"}</button>
          <button type="button" className="button button-ghost" onClick={onCancel} disabled={busy}>取消</button>
        </div>
      </form>
    </main>
  );
}
