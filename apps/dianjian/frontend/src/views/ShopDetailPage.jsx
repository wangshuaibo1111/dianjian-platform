import { useEffect, useState } from "react";
import { getShop, getVouchers, seckill, getHotBlogs } from "../api.js";
import { Cover, BlogCard, EmptyState } from "../components/Shared.jsx";

function fmt(value) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString("zh-CN", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
}

export default function ShopDetailPage({ id, onOpenBlog, onBack }) {
  const [shop, setShop] = useState(null);
  const [vouchers, setVouchers] = useState([]);
  const [blogs, setBlogs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [toast, setToast] = useState(null);
  const [busyVoucher, setBusyVoucher] = useState("");

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError("");
    Promise.all([getShop(id), getVouchers(id), getHotBlogs(1)])
      .then(([shopData, voucherData, blogData]) => {
        if (cancelled) return;
        setShop(shopData);
        setVouchers(voucherData || []);
        setBlogs((blogData || []).filter((blog) => String(blog.shopId) === String(id)).slice(0, 3));
      })
      .catch((err) => !cancelled && setError(err.message))
      .finally(() => !cancelled && setLoading(false));
    return () => { cancelled = true; };
  }, [id]);

  useEffect(() => {
    if (!toast) return undefined;
    const timer = setTimeout(() => setToast(null), 4000);
    return () => clearTimeout(timer);
  }, [toast]);

  function isSeckill(voucher) {
    return Number(voucher.type) === 1 || voucher.stock !== null && voucher.stock !== undefined;
  }

  async function handleSeckill(voucher) {
    if (busyVoucher) return;
    if (!isSeckill(voucher)) {
      setToast({ type: "info", text: "这是普通券，到店出示核销即可，无需抢购。" });
      return;
    }
    setBusyVoucher(String(voucher.id));
    setError("");
    setToast(null);
    try {
      const orderId = await seckill(voucher.id);
      setToast({ type: "success", text: `抢购成功，订单 ${orderId} 已进入处理队列，请稍后到「我的订单」查看。` });
    } catch (err) {
      setToast({ type: "error", text: err.message || "抢购失败，请稍后重试。" });
    } finally {
      setBusyVoucher("");
    }
  }

  if (loading) return <main className="page page-sub"><div className="loading-state">正在加载店铺...</div></main>;
  if (!shop) return <main className="page page-sub"><EmptyState icon="⌕" title="店铺不存在" description={error || "这家店可能已经下线。"} action={<button className="button button-ghost" onClick={onBack}>返回发现</button>} /></main>;

  return (
    <main className="page page-sub">
      {toast && <div className={`toast toast-${toast.type}`} role="status">{toast.text}</div>}
      <button className="text-link back-link" onClick={onBack}>← 返回发现</button>
      <section className="shop-detail-hero">
        <Cover value={shop.images} label={shop.name} className="shop-detail-cover" />
        <div className="shop-detail-info">
          <span className="eyebrow">SHOP DETAIL</span>
          <h1>{shop.name}</h1>
          <p className="muted">{shop.area || "本地生活"} · {shop.address || "地址待补充"}</p>
          <div className="shop-detail-stats">
            <span><strong>{Number(shop.score || 0).toFixed(1)}</strong> 评分</span>
            <span><strong>¥{shop.avgPrice ?? "—"}</strong> 人均</span>
            <span><strong>{shop.sold ?? 0}</strong> 已售</span>
            <span><strong>{shop.comments ?? 0}</strong> 评价</span>
          </div>
          <p className="shop-hours">营业时间：{shop.openHours || "以门店为准"}</p>
        </div>
      </section>

      {error && <p className="error" role="alert">{error}</p>}

      <section className="detail-columns">
        <div>
          <div className="section-head"><div><span className="eyebrow">VOUCHERS</span><h2>优惠券与秒杀</h2></div></div>
          {vouchers.length === 0 ? <EmptyState icon="券" title="暂无优惠券" description="这家店还没有上架优惠券。" /> : (
            <div className="voucher-list">
              {vouchers.map((voucher) => (
                <article className="voucher-card" key={voucher.id}>
                  <div className="voucher-price"><strong>¥{((voucher.payValue ?? 0) / 100).toFixed(2)}</strong><span>抵 ¥{((voucher.actualValue ?? 0) / 100).toFixed(0)}</span></div>
                  <div className="voucher-info">
                    <h3>{voucher.title}</h3>
                    <p>{voucher.subTitle || voucher.rules || "到店核销"}</p>
                    <span className="muted">有效期至 {fmt(voucher.endTime)}</span>
                  </div>
                  <div className="voucher-action">
                    <span className="muted">{isSeckill(voucher) ? `库存 ${voucher.stock ?? "—"}` : "到店核销"}</span>
                    {isSeckill(voucher) ? (
                      <button className="button button-orange" disabled={Boolean(busyVoucher)} onClick={() => handleSeckill(voucher)}>
                        {busyVoucher === String(voucher.id) ? "抢购中..." : "立即抢购"}
                      </button>
                    ) : (
                      <span className="voucher-normal">无需抢购</span>
                    )}
                  </div>
                </article>
              ))}
            </div>
          )}

          <div className="section-head spaced"><div><span className="eyebrow">NOTES</span><h2>这家店的探店笔记</h2></div></div>
          {blogs.length ? <div className="blog-grid">{blogs.map((blog) => <BlogCard key={blog.id} blog={blog} onOpen={onOpenBlog} />)}</div> : <EmptyState icon="✎" title="暂无探店笔记" description="成为第一个分享的人。" />}
        </div>
        <aside className="detail-side">
          <div className="panel-card">
            <h3>到店信息</h3>
            <p className="muted">地址</p><p>{shop.address || "地址待补充"}</p>
            <p className="muted">商圈</p><p>{shop.area || "本地生活"}</p>
            <p className="muted">营业时间</p><p>{shop.openHours || "以门店为准"}</p>
          </div>
          <div className="panel-card side-note">
            <span className="feature-icon orange">盾</span>
            <h3>售后有保障</h3>
            <p>购买后可在「我的订单」查看订单，并进入售后 Agent 申请退款或转人工。</p>
          </div>
        </aside>
      </section>
    </main>
  );
}
