"""Authentication service - register, login, JWT, password change."""
from datetime import datetime, timedelta, timezone
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.config import settings
from app.models import User, UserRole

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


# ── Password helpers ──────────────────────────────────────────────

def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


# ── JWT helpers ───────────────────────────────────────────────────

UTC = timezone.utc


def create_access_token(user_id: int, username: str, role: str) -> str:
    expire = datetime.now(UTC) + timedelta(minutes=settings.access_token_expire_minutes)
    payload = {
        "sub": str(user_id),
        "username": username,
        "role": role,
        "type": "access",
        "exp": expire,
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def create_refresh_token(user_id: int) -> str:
    expire = datetime.now(UTC) + timedelta(days=settings.refresh_token_expire_days)
    payload = {
        "sub": str(user_id),
        "type": "refresh",
        "exp": expire,
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_token(token: str) -> dict:
    """Decode a JWT token. Raises JWTError on failure."""
    return jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])


# ── Auth logic ────────────────────────────────────────────────────

async def register_user(
    db: AsyncSession, username: str, email: str, password: str
) -> User:
    """Register a new user. Raises ValueError if username/email exists."""
    # Check existing
    stmt = select(User).where((User.username == username) | (User.email == email))
    existing = await db.scalars(stmt)
    if existing.first():
        raise ValueError("用户名或邮箱已存在")

    user = User(
        username=username,
        email=email,
        hashed_password=hash_password(password),
        role=UserRole.user,
    )
    db.add(user)
    await db.flush()
    await db.refresh(user)
    return user


async def authenticate_user(db: AsyncSession, username: str, password: str) -> User | None:
    """Verify credentials and return user or None."""
    stmt = select(User).where(User.username == username)
    result = await db.scalars(stmt)
    user = result.first()
    if not user or not verify_password(password, user.hashed_password):
        return None
    if not user.is_active:
        return None
    return user


async def change_password(
    db: AsyncSession, user: User, old_password: str, new_password: str
) -> None:
    """Change user password. Raises ValueError on wrong old password."""
    if not verify_password(old_password, user.hashed_password):
        raise ValueError("原密码不正确")
    user.hashed_password = hash_password(new_password)
    await db.flush()


async def get_user_by_id(db: AsyncSession, user_id: int) -> User | None:
    stmt = select(User).where(User.id == user_id)
    result = await db.scalars(stmt)
    return result.first()


async def create_admin_if_not_exists(db: AsyncSession) -> None:
    """Ensure the default admin account exists."""
    stmt = select(User).where(User.username == settings.admin_username)
    result = await db.scalars(stmt)
    if not result.first():
        admin = User(
            username=settings.admin_username,
            email=settings.admin_email,
            hashed_password=hash_password(settings.admin_password),
            role=UserRole.admin,
        )
        db.add(admin)
        await db.flush()
