"""统一登录的本地账号映射测试。"""

import auth.database as auth_database


def _isolate(tmp_path, monkeypatch):
    monkeypatch.setattr(
        auth_database, "DATABASE_PATH", tmp_path / "auth.sqlite3"
    )
    auth_database.init_database()


def test_upsert_external_user_is_idempotent(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)

    first = auth_database.upsert_external_user("dianjian:123", "小明")
    second = auth_database.upsert_external_user("dianjian:123", "小明")

    assert first["id"] == second["id"]
    assert first["external_id"] == "dianjian:123"
    assert first["role"] == "user"
    assert auth_database.get_user_by_username("小明")["id"] == first["id"]


def test_upsert_external_user_handles_username_collision(
    tmp_path, monkeypatch
):
    _isolate(tmp_path, monkeypatch)

    first = auth_database.upsert_external_user("dianjian:1", "同名用户")
    second = auth_database.upsert_external_user("dianjian:2", "同名用户")

    assert first["id"] != second["id"]
    assert first["username"] != second["username"]
    assert second["external_id"] == "dianjian:2"


def test_external_user_cannot_use_empty_password(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)

    user = auth_database.upsert_external_user("dianjian:9", "外部用户")
    row = auth_database.get_user_by_username(user["username"])

    assert row is not None
    assert auth_database.verify_password("", row["password_hash"]) is False


def test_provisioned_phone_binds_on_first_unified_login(tmp_path, monkeypatch):
    """管理员按手机号预置客服角色；首次统一登录绑定 Java 身份并保留角色。"""
    _isolate(tmp_path, monkeypatch)

    created = auth_database.create_provisioned_user(
        "13700001111", role="agent", username="预置客服", actor_id="admin-1"
    )
    assert created["source"] == "provisioned"
    assert created["role"] == "agent"
    assert created["phone"] == "13700001111"

    bound = auth_database.upsert_external_user(
        "dianjian:555", "Java昵称", "13700001111"
    )
    assert bound["id"] == created["id"]
    assert bound["external_id"] == "dianjian:555"
    assert bound["role"] == "agent"
    assert bound["source"] == "unified"


def test_update_and_delete_account_helpers(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)

    user = auth_database.create_provisioned_user(
        "13700002222", role="user", username="待编辑", actor_id="admin-1"
    )
    updated = auth_database.update_user_account(
        user["id"], username="已编辑", role="agent", actor_id="admin-1"
    )
    assert updated["username"] == "已编辑"
    assert updated["role"] == "agent"

    deleted = auth_database.delete_user_account(user["id"], actor_id="admin-1")
    assert deleted["soft"] is False
    assert auth_database.get_user_by_id(user["id"]) is None


def test_last_active_admin_cannot_be_demoted_or_disabled(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)

    admin = auth_database.create_provisioned_user(
        "13700003333", role="admin", username="唯一管理员", actor_id="bootstrap"
    )
    import pytest

    with pytest.raises(ValueError, match="last_admin"):
        auth_database.update_user_account(
            admin["id"], role="user", actor_id="admin-1"
        )
    with pytest.raises(ValueError, match="last_admin"):
        auth_database.update_user_account(
            admin["id"], disabled=True, actor_id="admin-1"
        )


def test_existing_unified_account_phone_is_synced(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)

    first = auth_database.upsert_external_user("dianjian:888", "手机号同步")
    assert first["phone"] is None

    updated = auth_database.upsert_external_user(
        "dianjian:888", "手机号同步", "13700005555"
    )
    assert updated["id"] == first["id"]
    assert updated["phone"] == "13700005555"
