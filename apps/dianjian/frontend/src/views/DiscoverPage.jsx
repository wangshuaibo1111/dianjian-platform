import { useCallback, useEffect, useState } from "react";
import { getShopTypes, getShopsByType, searchShops } from "../api.js";
import { SectionHead, ShopCard, LoadingCards, EmptyState } from "../components/Shared.jsx";

export default function DiscoverPage({ onOpenShop }) {
  const [types, setTypes] = useState([]);
  const [activeType, setActiveType] = useState(null);
  const [shops, setShops] = useState([]);
  const [query, setQuery] = useState("");
  const [submittedQuery, setSubmittedQuery] = useState("");
  const [mode, setMode] = useState("type");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    getShopTypes()
      .then((data) => {
        const list = data || [];
        setTypes(list);
        if (list.length) setActiveType(list[0].id);
      })
      .catch((err) => setError(err.message));
  }, []);

  const loadType = useCallback(async () => {
    if (!activeType) return;
    setLoading(true);
    setError("");
    try {
      setShops(await getShopsByType(activeType) || []);
    } catch (err) {
      setError(err.message);
      setShops([]);
    } finally {
      setLoading(false);
    }
  }, [activeType]);

  useEffect(() => {
    if (mode === "type") loadType();
  }, [mode, loadType]);

  async function runSearch(term) {
    setLoading(true);
    setError("");
    try {
      setShops(await searchShops(term) || []);
    } catch (err) {
      setError(err.message);
      setShops([]);
    } finally {
      setLoading(false);
    }
  }

  function submitSearch(event) {
    event.preventDefault();
    const term = query.trim();
    if (!term) return;
    setMode("search");
    setSubmittedQuery(term);
    runSearch(term);
  }

  function chooseType(id) {
    setMode("type");
    setActiveType(id);
    setQuery("");
    setSubmittedQuery("");
  }

  return (
    <main className="page page-sub">
      <section className="page-hero small">
        <span className="eyebrow">DISCOVER</span>
        <h1>发现附近的好店</h1>
        <p>按类型浏览，或直接搜索店名。每家店都可以查看优惠券、秒杀活动和探店笔记。</p>
        <form className="search-form" onSubmit={submitSearch}>
          <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="搜索店铺名称，例如：老王烧烤" />
          <button className="button button-dark">搜索</button>
        </form>
      </section>

      <div className="filter-row type-filters">
        {types.map((type) => (
          <button key={type.id} className={mode === "type" && activeType === type.id ? "active" : ""} onClick={() => chooseType(type.id)}>
            {type.name}
          </button>
        ))}
      </div>

      <SectionHead
        eyebrow={mode === "search" ? "SEARCH RESULT" : "NEARBY SHOPS"}
        title={mode === "search" ? `“${submittedQuery}” 的搜索结果` : "附近好店"}
        action={mode === "search" ? <button className="text-link" onClick={() => { setMode("type"); setQuery(""); setSubmittedQuery(""); }}>返回分类</button> : null}
      />
      {error && <p className="error" role="alert">{error}</p>}
      {loading ? <LoadingCards /> : shops.length ? (
        <div className="shop-grid">{shops.map((shop) => <ShopCard key={shop.id} shop={shop} onOpen={onOpenShop} />)}</div>
      ) : (
        <EmptyState icon="⌕" title="没有找到店铺" description="换个关键词或类型试试。" />
      )}
    </main>
  );
}
