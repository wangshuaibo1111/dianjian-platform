"""Tests for version-aware retrieval scopes and filters."""
from datetime import datetime, timezone

import pytest

import app.rag.versioning as versioning
from app.rag.versioning import (
    FAR_FUTURE_TS,
    VersionScope,
    build_where,
    matches_metadata,
    resolve_version_scope,
)

NOW = datetime(2026, 11, 23, tzinfo=timezone.utc)
V0_FROM = int(datetime(2024, 1, 1, tzinfo=timezone.utc).timestamp())
V0_TO = int(datetime(2024, 12, 31, 23, 59, 59, tzinfo=timezone.utc).timestamp())
V1_FROM = int(datetime(2025, 1, 1, tzinfo=timezone.utc).timestamp())
V1_TO = int(datetime(2026, 6, 30, 23, 59, 59, tzinfo=timezone.utc).timestamp())
V2_FROM = int(datetime(2026, 7, 1, tzinfo=timezone.utc).timestamp())
V2_TO = int(datetime(2026, 12, 31, 23, 59, 59, tzinfo=timezone.utc).timestamp())
V3_FROM = int(datetime(2027, 1, 1, tzinfo=timezone.utc).timestamp())
V4_FROM = int(datetime(2028, 1, 1, tzinfo=timezone.utc).timestamp())


def _chunk(
    version: str,
    doc_type: str = "refund_policy",
    from_ts: int = 0,
    to_ts: int = FAR_FUTURE_TS,
    active: int = 1,
    versioned: int = 1,
) -> dict:
    return {
        "content": f"{version} content",
        "metadata": {
            "chunk_id": f"{doc_type}_{version}",
            "doc_type": doc_type,
            "version": version,
            "effective_from_ts": from_ts,
            "effective_to_ts": to_ts,
            "is_active_int": active,
            "versioned_int": versioned,
        },
    }


@pytest.fixture
def catalog(monkeypatch):
    chunks = [
        _chunk("v1", from_ts=V1_FROM, to_ts=V1_TO),
        _chunk("v2", from_ts=V2_FROM, to_ts=V2_TO),
        _chunk("v3", from_ts=V3_FROM, active=0),
        _chunk("v1", doc_type="logistics", versioned=0),
        _chunk("v0", from_ts=V0_FROM, to_ts=V0_TO),
        _chunk("v4", from_ts=V4_FROM, active=0),
    ]
    monkeypatch.setattr(versioning, "get_all_chunks", lambda: chunks)
    return chunks


class TestScopeResolution:
    def test_default_is_current(self, catalog):
        scope = resolve_version_scope("退款申请时效是多久？", NOW)
        assert scope.mode == "current"

    def test_historical_resolves_v1(self, catalog):
        scope = resolve_version_scope("旧版退款政策规定几天？", NOW)
        assert scope.mode == "versions"
        assert scope.versions == ("v1",)

    def test_draft_resolves_v3(self, catalog):
        scope = resolve_version_scope("2027 草案规定多久？", NOW)
        assert scope.mode == "versions"
        assert scope.versions == ("v3",)

    def test_year_resolves_v1(self, catalog):
        scope = resolve_version_scope("2025 版退款政策怎么规定？", NOW)
        assert scope.versions == ("v1",)

    def test_year_resolves_v3(self, catalog):
        scope = resolve_version_scope("2027 版退款政策生效了吗？", NOW)
        assert scope.versions == ("v3",)

    def test_compare_new_and_old(self, catalog):
        scope = resolve_version_scope("新政策比旧政策多给了几天退款时间？", NOW)
        assert scope.versions == ("v1", "v2")

    def test_compare_draft_and_current(self, catalog):
        scope = resolve_version_scope("草案版的退款时效比当前版本多几天？", NOW)
        assert scope.versions == ("v2", "v3")

    def test_year_2028_prefers_v4_over_open_ended_v3(self, catalog):
        scope = resolve_version_scope("2028 草案规定多久？", NOW)
        assert scope.versions == ("v4",)

    def test_year_2024_resolves_v0(self, catalog):
        scope = resolve_version_scope("2024 版退款政策是几天？", NOW)
        assert scope.versions == ("v0",)

    def test_compare_2028_draft_and_current(self, catalog):
        scope = resolve_version_scope("2028 草案比当前多几天？", NOW)
        assert scope.versions == ("v2", "v4")

    def test_empty_catalog_falls_back_to_current(self, monkeypatch):
        monkeypatch.setattr(versioning, "get_all_chunks", lambda: [])
        scope = resolve_version_scope("旧版退款政策规定几天？", NOW)
        assert scope.mode == "current"


class TestFilters:
    def test_current_where(self):
        where = build_where(VersionScope("current"), NOW)
        assert "$and" in where
        keys = {next(iter(cond)) for cond in where["$and"]}
        assert keys == {"is_active_int", "effective_from_ts", "effective_to_ts"}

    def test_versions_where(self):
        where = build_where(VersionScope("versions", ("v1",)), NOW)
        assert "$or" in where
        assert where["$or"][0]["version"]["$in"] == ["v1"]
        assert where["$or"][1]["versioned_int"]["$eq"] == 0

    def test_current_metadata(self, catalog):
        v2 = catalog[1]["metadata"]
        v1 = catalog[0]["metadata"]
        v3 = catalog[2]["metadata"]
        unversioned = catalog[3]["metadata"]
        scope = VersionScope("current")
        assert matches_metadata(v2, scope, NOW) is True
        assert matches_metadata(v1, scope, NOW) is False
        assert matches_metadata(v3, scope, NOW) is False
        assert matches_metadata(unversioned, scope, NOW) is True

    def test_versions_metadata(self, catalog):
        scope = VersionScope("versions", ("v1",))
        assert matches_metadata(catalog[0]["metadata"], scope, NOW) is True
        assert matches_metadata(catalog[1]["metadata"], scope, NOW) is False
        assert matches_metadata(catalog[3]["metadata"], scope, NOW) is True
