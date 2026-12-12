import hashlib
import hmac
import os
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATABASE_PATH = Path(
    os.getenv("AUTH_DATABASE_PATH", str(PROJECT_ROOT / "data" / "app.db"))
)


def _connection() -> sqlite3.Connection:
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def init_database() -> None:
    with _connection() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id)
            );

            CREATE TABLE IF NOT EXISTS revoked_tokens (
                jti TEXT PRIMARY KEY,
                expires_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS admin_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                kind TEXT NOT NULL,
                action TEXT NOT NULL,
                outcome TEXT NOT NULL,
                actor_id TEXT NOT NULL DEFAULT '',
                target_id TEXT NOT NULL DEFAULT '',
                session_id TEXT NOT NULL DEFAULT '',
                trace_id TEXT NOT NULL DEFAULT '',
                duration_ms REAL,
                detail TEXT NOT NULL DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS idx_admin_events_trace ON admin_events(trace_id, id);
            CREATE INDEX IF NOT EXISTS idx_admin_events_created ON admin_events(created_at, id);
            CREATE INDEX IF NOT EXISTS idx_admin_events_kind ON admin_events(kind, id);
            """
        )
        columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(users)")
        }
        if "role" not in columns:
            try:
                connection.execute(
                    "ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'user'"
                )
            except sqlite3.OperationalError as exc:
                if "duplicate column name" not in str(exc).lower():
                    raise
        # 统一登录：Agent 账号关联 dianjian 用户（dianjian:<javaUserId>）。
        if "external_id" not in columns:
            try:
                connection.execute(
                    "ALTER TABLE users ADD COLUMN external_id TEXT"
                )
            except sqlite3.OperationalError as exc:
                if "duplicate column name" not in str(exc).lower():
                    raise
        # 账号管理：手机号用于管理员列表展示与「按手机号预置账号」。
        if "phone" not in columns:
            try:
                connection.execute("ALTER TABLE users ADD COLUMN phone TEXT")
            except sqlite3.OperationalError as exc:
                if "duplicate column name" not in str(exc).lower():
                    raise
        # 删除统一登录账号时保留业务/审计数据，改为停用；get_current_user 会拒绝停用账号。
        if "disabled" not in columns:
            try:
                connection.execute(
                    "ALTER TABLE users ADD COLUMN disabled INTEGER NOT NULL DEFAULT 0"
                )
            except sqlite3.OperationalError as exc:
                if "duplicate column name" not in str(exc).lower():
                    raise
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_external_id "
            "ON users(external_id) WHERE external_id IS NOT NULL"
        )
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_phone "
            "ON users(phone) WHERE phone IS NOT NULL AND phone != ''"
        )


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 120_000)
    return f"{salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        salt_hex, digest_hex = encoded.split("$", 1)
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode(),
            bytes.fromhex(salt_hex),
            120_000,
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


def create_user(username: str, password: str) -> dict:
    user_id = secrets.token_hex(16)
    created_at = datetime.now(timezone.utc).isoformat()
    with _connection() as connection:
        role = "user"
        connection.execute(
            "INSERT INTO users (id, username, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, username, hash_password(password), role, created_at),
        )
    return {
        "id": user_id,
        "username": username,
        "role": role,
        "phone": None,
        "external_id": None,
        "disabled": 0,
        "created_at": created_at,
    }


def get_user_by_username(username: str) -> sqlite3.Row | None:
    with _connection() as connection:
        return connection.execute(
            "SELECT id, username, password_hash, role, phone, external_id, disabled, created_at "
            "FROM users WHERE username = ?",
            (username,),
        ).fetchone()


def get_user_by_external_id(external_id: str) -> sqlite3.Row | None:
    """按外部账号 ID（如 dianjian:123）查本地账号，不返回密码哈希。"""
    with _connection() as connection:
        return connection.execute(
            "SELECT id, username, role, phone, external_id, disabled, created_at "
            "FROM users WHERE external_id = ?",
            (external_id,),
        ).fetchone()


def get_user_by_phone(phone: str, include_bound: bool = True) -> sqlite3.Row | None:
    """按手机号查账号；默认包含已绑定统一登录的账号。"""
    if not phone:
        return None
    with _connection() as connection:
        if include_bound:
            row = connection.execute(
                "SELECT id, username, role, phone, external_id, disabled, created_at "
                "FROM users WHERE phone = ?",
                (phone,),
            ).fetchone()
        else:
            row = connection.execute(
                "SELECT id, username, role, phone, external_id, disabled, created_at "
                "FROM users WHERE phone = ? AND external_id IS NULL",
                (phone,),
            ).fetchone()
        return row


def upsert_external_user(external_id: str, username: str, phone: str = "") -> dict:
    """统一登录：按 external_id 复用或创建本地账号。

    管理员可以按手机号预置角色（external_id 为空）；该手机号首次统一登录时
    绑定 external_id 并保留预置角色，不会重复创建账号。
    外部账号不能走本地密码登录；password_hash 存随机值，避免空密码
    被误判为合法凭证。
    """
    phone = (phone or "").strip()
    existing = get_user_by_external_id(external_id)
    if existing is not None:
        if phone and existing["phone"] != phone:
            conflict = get_user_by_phone(phone)
            if conflict is None or conflict["id"] == existing["id"]:
                with _connection() as connection:
                    connection.execute(
                        "UPDATE users SET phone = ? WHERE id = ?",
                        (phone, existing["id"]),
                    )
                existing = get_user_by_external_id(external_id)
        return _public_user(existing)

    # 按手机号预置的账号：首次统一登录时绑定 Java 身份，保留预置角色。
    if phone:
        provisioned = get_user_by_phone(phone, include_bound=False)
        if provisioned is not None:
            if provisioned["disabled"]:
                return _public_user(provisioned)
            try:
                with _connection() as connection:
                    connection.execute(
                        "UPDATE users SET external_id = ?, phone = ? WHERE id = ?",
                        (external_id, phone, provisioned["id"]),
                    )
            except sqlite3.IntegrityError:
                existing = get_user_by_external_id(external_id)
                if existing is not None:
                    return _public_user(existing)
                raise
            return _public_user(get_user_by_external_id(external_id))

    base = (username or "").strip() or "dianjian_user"
    suffix = external_id.rsplit(":", 1)[-1]
    candidates = [
        base,
        f"{base}_{suffix}",
        f"{base}_{secrets.token_hex(3)}",
    ]
    for candidate in candidates:
        try:
            user_id = secrets.token_hex(16)
            created_at = datetime.now(timezone.utc).isoformat()
            with _connection() as connection:
                connection.execute(
                    "INSERT INTO users "
                    "(id, username, password_hash, role, phone, disabled, created_at, external_id) "
                    "VALUES (?, ?, ?, 'user', ?, 0, ?, ?)",
                    (
                        user_id,
                        candidate,
                        hash_password(secrets.token_hex(32)),
                        phone or None,
                        created_at,
                        external_id,
                    ),
                )
            return {
                "id": user_id,
                "username": candidate,
                "role": "user",
                "phone": phone or None,
                "external_id": external_id,
                "disabled": 0,
                "source": "unified",
                "created_at": created_at,
            }
        except sqlite3.IntegrityError:
            # 并发登录：另一方已插入同一 external_id；用户名冲突则换下一个候选。
            existing = get_user_by_external_id(external_id)
            if existing is not None:
                return _public_user(existing)
            continue
    raise RuntimeError("无法为统一登录创建本地账号")


def get_user_by_id(user_id: str) -> sqlite3.Row | None:
    with _connection() as connection:
        return connection.execute(
            "SELECT id, username, role, phone, external_id, disabled, created_at "
            "FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()


def set_user_role(
    username: str, role: str, actor_id: str = "bootstrap"
) -> sqlite3.Row | None:
    """在同一事务里完成角色变更并记录审计。"""
    if role not in {"user", "agent", "admin"}:
        raise ValueError("invalid_role")
    with _connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        existing = connection.execute(
            "SELECT id, username, role, phone, external_id, disabled, created_at "
            "FROM users WHERE username = ?",
            (username,),
        ).fetchone()
        if existing is None:
            return None
        if existing["role"] == "admin" and not existing["disabled"] and role != "admin":
            count = connection.execute(
                "SELECT COUNT(*) FROM users WHERE role = 'admin' AND disabled = 0"
            ).fetchone()[0]
            if count <= 1:
                raise ValueError("last_admin")
        if existing["role"] == role:
            return existing
        connection.execute(
            "UPDATE users SET role = ? WHERE username = ?",
            (role, username),
        )
        connection.execute(
            "INSERT INTO admin_events (created_at, kind, action, outcome, actor_id, target_id, detail) VALUES (?, 'role', 'role_changed', 'success', ?, ?, ?)",
            (
                datetime.now(timezone.utc).isoformat(),
                actor_id,
                existing["id"],
                f"{existing['role']}->{role}",
            ),
        )
        return connection.execute(
            "SELECT id, username, role, phone, external_id, disabled, created_at "
            "FROM users WHERE username = ?",
            (username,),
        ).fetchone()


def create_provisioned_user(
    phone: str,
    role: str = "user",
    username: str = "",
    actor_id: str = "bootstrap",
) -> dict:
    """管理员按手机号预置账号；首次统一登录时绑定 Java 身份并保留角色。"""
    phone = (phone or "").strip()
    if role not in {"user", "agent", "admin"}:
        raise ValueError("invalid_role")
    if not phone:
        raise ValueError("invalid_phone")

    with _connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        if connection.execute(
            "SELECT 1 FROM users WHERE phone = ?", (phone,)
        ).fetchone():
            raise ValueError("phone_exists")
        base = (username or "").strip() or f"staff_{phone[-4:]}"
        candidates = [base, f"{base}_{phone[-4:]}", f"{base}_{secrets.token_hex(3)}"]
        for candidate in candidates:
            try:
                user_id = secrets.token_hex(16)
                created_at = datetime.now(timezone.utc).isoformat()
                connection.execute(
                    "INSERT INTO users "
                    "(id, username, password_hash, role, phone, disabled, created_at, external_id) "
                    "VALUES (?, ?, ?, ?, ?, 0, ?, NULL)",
                    (
                        user_id,
                        candidate,
                        hash_password(secrets.token_hex(32)),
                        role,
                        phone,
                        created_at,
                    ),
                )
                connection.execute(
                    "INSERT INTO admin_events "
                    "(created_at, kind, action, outcome, actor_id, target_id, detail) "
                    "VALUES (?, 'account', 'user_created', 'success', ?, ?, ?)",
                    (
                        created_at,
                        actor_id,
                        user_id,
                        f"role={role};phone={phone}",
                    ),
                )
                row = connection.execute(
                    "SELECT id, username, role, phone, external_id, disabled, created_at "
                    "FROM users WHERE id = ?",
                    (user_id,),
                ).fetchone()
                return _public_user(row)
            except sqlite3.IntegrityError:
                if connection.execute(
                    "SELECT 1 FROM users WHERE phone = ?", (phone,)
                ).fetchone():
                    raise ValueError("phone_exists")
                continue
        raise ValueError("username_exists")


def update_user_account(
    user_id: str,
    username: str | None = None,
    phone: str | None = None,
    role: str | None = None,
    disabled: bool | None = None,
    actor_id: str = "bootstrap",
) -> dict | None:
    """修改账号资料/角色/启停状态；最后一名管理员不能被降级或停用。"""
    if role is not None and role not in {"user", "agent", "admin"}:
        raise ValueError("invalid_role")
    if username is not None and not username.strip():
        raise ValueError("invalid_username")

    with _connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        existing = connection.execute(
            "SELECT id, username, role, phone, external_id, disabled, created_at "
            "FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        if existing is None:
            return None

        active_admins = connection.execute(
            "SELECT COUNT(*) FROM users WHERE role = 'admin' AND disabled = 0"
        ).fetchone()[0]
        demoting_last_admin = (
            existing["role"] == "admin"
            and not existing["disabled"]
            and active_admins <= 1
            and (
                (role is not None and role != "admin")
                or disabled is True
            )
        )
        if demoting_last_admin:
            raise ValueError("last_admin")

        updates: list[str] = []
        values: list[object] = []
        changes: list[str] = []
        if username is not None:
            new_username = username.strip()
            if new_username != existing["username"]:
                if connection.execute(
                    "SELECT 1 FROM users WHERE username = ? AND id != ?",
                    (new_username, user_id),
                ).fetchone():
                    raise ValueError("username_exists")
                updates.append("username = ?")
                values.append(new_username)
                changes.append("username")
        if phone is not None:
            new_phone = phone.strip() or None
            if new_phone != existing["phone"]:
                if new_phone and connection.execute(
                    "SELECT 1 FROM users WHERE phone = ? AND id != ?",
                    (new_phone, user_id),
                ).fetchone():
                    raise ValueError("phone_exists")
                updates.append("phone = ?")
                values.append(new_phone)
                changes.append("phone")
        if role is not None and role != existing["role"]:
            updates.append("role = ?")
            values.append(role)
            changes.append("role")
        if disabled is not None and int(bool(disabled)) != existing["disabled"]:
            updates.append("disabled = ?")
            values.append(int(bool(disabled)))
            changes.append("disabled")

        if not updates:
            return _public_user(existing)

        values.append(user_id)
        connection.execute(
            f"UPDATE users SET {', '.join(updates)} WHERE id = ?", values
        )
        connection.execute(
            "INSERT INTO admin_events "
            "(created_at, kind, action, outcome, actor_id, target_id, detail) "
            "VALUES (?, 'account', 'user_updated', 'success', ?, ?, ?)",
            (
                datetime.now(timezone.utc).isoformat(),
                actor_id,
                user_id,
                ",".join(changes),
            ),
        )
        row = connection.execute(
            "SELECT id, username, role, phone, external_id, disabled, created_at "
            "FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        return _public_user(row)


def delete_user_account(user_id: str, actor_id: str = "bootstrap") -> dict | None:
    """删除账号：统一登录或有会话历史的账号改为停用（保留业务/审计），其余物理删除。"""
    with _connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        existing = connection.execute(
            "SELECT id, username, role, phone, external_id, disabled, created_at "
            "FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        if existing is None:
            return None
        if existing["role"] == "admin" and not existing["disabled"]:
            active_admins = connection.execute(
                "SELECT COUNT(*) FROM users WHERE role = 'admin' AND disabled = 0"
            ).fetchone()[0]
            if active_admins <= 1:
                raise ValueError("last_admin")

        has_sessions = connection.execute(
            "SELECT 1 FROM sessions WHERE user_id = ? LIMIT 1", (user_id,)
        ).fetchone()
        if existing["external_id"] or has_sessions:
            connection.execute(
                "UPDATE users SET disabled = 1 WHERE id = ?", (user_id,)
            )
            action = "user_disabled"
            soft = True
        else:
            connection.execute("DELETE FROM users WHERE id = ?", (user_id,))
            action = "user_deleted"
            soft = False
        connection.execute(
            "INSERT INTO admin_events "
            "(created_at, kind, action, outcome, actor_id, target_id, detail) "
            "VALUES (?, 'account', ?, 'success', ?, ?, ?)",
            (
                datetime.now(timezone.utc).isoformat(),
                action,
                actor_id,
                user_id,
                f"soft={soft};username={existing['username']}",
            ),
        )
        return {"soft": soft, "user": _public_user(existing)}


def _public_user(row: sqlite3.Row | dict) -> dict:
    """账号对外字段；source 区分统一登录、预置和本地账号。"""
    data = dict(row)
    data["source"] = (
        "unified" if data.get("external_id") else ("provisioned" if data.get("phone") else "local")
    )
    return data


def list_users(limit: int = 100, offset: int = 0, role: str = "") -> list[dict]:
    """管理员账号列表；role 为空时返回全部，否则按角色过滤（user/agent/admin）。"""
    with _connection() as connection:
        rows = connection.execute(
            "SELECT id, username, role, phone, external_id, disabled, created_at "
            "FROM users WHERE (? = '' OR role = ?) "
            "ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
            (role, role, limit, offset),
        ).fetchall()
    return [_public_user(row) for row in rows]


def count_users_by_role() -> dict[str, int]:
    """账号统计：用户 / 客服 / 管理员分别有多少个。"""
    with _connection() as connection:
        rows = connection.execute(
            "SELECT role, COUNT(*) AS n FROM users GROUP BY role"
        ).fetchall()
    counts = {"user": 0, "agent": 0, "admin": 0}
    counts.update({row["role"]: row["n"] for row in rows})
    return counts


def get_usernames_by_ids(user_ids: list[str]) -> dict[str, str]:
    """批量取用户名映射（工作台展示用；售后库与账户库分文件，不能 SQL JOIN）。"""
    ids = [uid for uid in set(user_ids) if uid]
    if not ids:
        return {}
    placeholders = ",".join("?" for _ in ids)
    with _connection() as connection:
        rows = connection.execute(
            f"SELECT id, username FROM users WHERE id IN ({placeholders})",
            ids,
        ).fetchall()
    return {row["id"]: row["username"] for row in rows}


def save_session_owner(session_id: str, user_id: str) -> None:
    with _connection() as connection:
        connection.execute(
            "INSERT OR IGNORE INTO sessions (session_id, user_id, created_at) VALUES (?, ?, ?)",
            (session_id, user_id, datetime.now(timezone.utc).isoformat()),
        )


def user_owns_session(session_id: str, user_id: str) -> bool:
    with _connection() as connection:
        row = connection.execute(
            "SELECT 1 FROM sessions WHERE session_id = ? AND user_id = ?",
            (session_id, user_id),
        ).fetchone()
    return row is not None


def revoke_token(jti: str, expires_at: str) -> None:
    with _connection() as connection:
        connection.execute(
            "INSERT OR REPLACE INTO revoked_tokens (jti, expires_at) VALUES (?, ?)",
            (jti, expires_at),
        )


def is_token_revoked(jti: str) -> bool:
    with _connection() as connection:
        connection.execute(
            "DELETE FROM revoked_tokens WHERE expires_at < ?",
            (datetime.now(timezone.utc).isoformat(),),
        )
        row = connection.execute(
            "SELECT 1 FROM revoked_tokens WHERE jti = ?",
            (jti,),
        ).fetchone()
    return row is not None


def session_exists(session_id: str) -> bool:
    with _connection() as connection:
        row = connection.execute(
            "SELECT 1 FROM sessions WHERE session_id = ?",
            (session_id,),
        ).fetchone()
    return row is not None


def list_user_sessions(user_id: str) -> list[dict]:
    """返回指定用户拥有的会话，按创建时间倒序排列。"""
    with _connection() as connection:
        rows = connection.execute(
            """
            SELECT session_id, created_at
            FROM sessions
            WHERE user_id = ?
            ORDER BY created_at DESC
            """,
            (user_id,),
        ).fetchall()
    return [dict(row) for row in rows]
