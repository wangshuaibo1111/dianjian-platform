"""Version-aware retrieval scope and metadata filters.

Default behaviour is time-based: keep chunks whose effective window contains
the reference time. If the user explicitly asks about an old/draft/explicit
year version, resolve that version from the catalog and bypass the time filter.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone

from app.rag.vector_store import get_all_chunks

FAR_FUTURE_TS = 4102444800  # 2100-01-01 UTC

_HISTORICAL = re.compile(r"旧版|旧政策|历史|上一版|老版")
_DRAFT = re.compile(r"草案|未来|下一版|尚未生效|未生效|还没生效")
_CURRENT = re.compile(r"当前|现在|最新|现行|新版|新政策")
_YEAR = re.compile(r"(20\d{2})\s*(?:版|草案|政策)")


@dataclass(frozen=True)
class VersionScope:
    mode: str                      # "current" | "versions"
    versions: tuple[str, ...] = ()
    labels: tuple[str, ...] = ()

    def key(self) -> str:
        if self.mode == "versions":
            return "versions:" + ",".join(self.versions)
        return "current"


def _now_ts(now: datetime | None = None) -> int:
    if now is None:
        now = datetime.now(timezone.utc)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return int(now.timestamp())


def _catalog() -> list[dict]:
    """Unique versioned documents derived from chunk metadata."""
    entries: dict[tuple[str, str], dict] = {}
    for chunk in get_all_chunks():
        meta = chunk.get("metadata") or {}
        if not meta.get("versioned_int") or not meta.get("version"):
            continue
        key = (str(meta.get("doc_type", "general")), str(meta["version"]))
        entries[key] = {
            "doc_type": key[0],
            "version": key[1],
            "from_ts": int(meta.get("effective_from_ts") or 0),
            "to_ts": int(meta.get("effective_to_ts") or FAR_FUTURE_TS),
            "is_active": bool(meta.get("is_active_int", 1)),
        }
    return list(entries.values())


def _versions_for_year(catalog: list[dict], year: int) -> list[str]:
    # Prefer versions that START in the requested year: "2028 草案" should
    # resolve to the 2028 draft, not the 2027 draft that is still open-ended.
    exact = [
        e["version"]
        for e in catalog
        if datetime.fromtimestamp(e["from_ts"], tz=timezone.utc).year == year
    ]
    if exact:
        return exact
    start = int(datetime(year, 1, 1, tzinfo=timezone.utc).timestamp())
    end = int(datetime(year, 12, 31, 23, 59, 59, tzinfo=timezone.utc).timestamp())
    return [
        e["version"]
        for e in catalog
        if (e["from_ts"] <= end and e["to_ts"] >= start) or str(year) in e["version"]
    ]


def resolve_version_scope(question: str, now: datetime | None = None) -> VersionScope:
    """Decide which version window(s) the question asks about.

    - no version cue            -> current (time predicate)
    - 旧版 / 历史                -> most recent expired version
    - 草案 / 尚未生效            -> earliest future version
    - 当前 / 现在                -> currently active version(s)
    - 2025 版 / 2027 版          -> version(s) covering that year
    - comparison questions       -> union of the mentioned scopes
    """
    now_ts = _now_ts(now)
    q = question.strip()
    wants_historical = bool(_HISTORICAL.search(q))
    wants_draft = bool(_DRAFT.search(q))
    wants_current = bool(_CURRENT.search(q))
    years = [int(y) for y in _YEAR.findall(q)]

    if not (wants_historical or wants_draft or wants_current or years):
        return VersionScope("current", labels=("current",))

    catalog = _catalog()
    if not catalog:
        return VersionScope("current", labels=("current",))

    versions: set[str] = set()
    labels: list[str] = []

    if years:
        # An explicit year is authoritative: "2028 草案" must resolve to v4,
        # not to the earliest future draft (v3).
        for year in years:
            versions.update(_versions_for_year(catalog, year))
            labels.append(str(year))
        if wants_current:
            active = [
                e for e in catalog
                if e["is_active"] and e["from_ts"] <= now_ts <= e["to_ts"]
            ]
            versions.update(e["version"] for e in active)
            labels.append("current")
    else:
        if wants_historical:
            expired = [e for e in catalog if e["to_ts"] < now_ts]
            if expired:
                latest_to = max(e["to_ts"] for e in expired)
                versions.update(e["version"] for e in expired if e["to_ts"] == latest_to)
                labels.append("historical")
        if wants_draft:
            future = [e for e in catalog if e["from_ts"] > now_ts]
            if future:
                earliest_from = min(e["from_ts"] for e in future)
                versions.update(e["version"] for e in future if e["from_ts"] == earliest_from)
                labels.append("draft")
        if wants_current:
            active = [
                e for e in catalog
                if e["is_active"] and e["from_ts"] <= now_ts <= e["to_ts"]
            ]
            versions.update(e["version"] for e in active)
            labels.append("current")

    if not versions:
        return VersionScope("current", labels=("current",))
    return VersionScope("versions", tuple(sorted(versions)), tuple(labels))


def build_where(
    scope: VersionScope,
    now: datetime | None = None,
    visibility: str | None = None,
) -> dict:
    """Build a Chroma metadata filter for the scope and optional visibility."""
    if scope.mode == "current":
        now_ts = _now_ts(now)
        clauses = [
            {"is_active_int": {"$eq": 1}},
            {"effective_from_ts": {"$lte": now_ts}},
            {"effective_to_ts": {"$gte": now_ts}},
        ]
        if visibility:
            clauses.append({"visibility": {"$eq": visibility}})
        return {"$and": clauses}
    where = {"$or": [
        {"version": {"$in": list(scope.versions)}},
        {"versioned_int": {"$eq": 0}},
    ]}
    if visibility:
        # 公开检索必须在元数据层排除内部文档，不能只靠回答阶段过滤。
        return {"$and": [where, {"visibility": {"$eq": visibility}}]}
    return where


def matches_metadata(
    meta: dict | None,
    scope: VersionScope,
    now: datetime | None = None,
    visibility: str | None = None,
) -> bool:
    """Python-side equivalent of build_where, used for BM25 filtering."""
    meta = meta or {}
    if visibility and meta.get("visibility") != visibility:
        return False
    if scope.mode == "current":
        now_ts = _now_ts(now)
        return (
            bool(meta.get("is_active_int", 1))
            and int(meta.get("effective_from_ts") or 0) <= now_ts
            and int(meta.get("effective_to_ts") or FAR_FUTURE_TS) >= now_ts
        )
    return (
        str(meta.get("version")) in scope.versions
        or not meta.get("versioned_int")
    )
