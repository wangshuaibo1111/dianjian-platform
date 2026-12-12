"""Tests for authentication service."""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch


class TestPasswordHashing:
    """Test password hashing and verification."""

    def test_hash_and_verify(self):
        """Hashed password should be verifiable."""
        from app.services.auth_service import hash_password, verify_password
        hashed = hash_password("test123456")
        assert hashed != "test123456"
        assert verify_password("test123456", hashed) is True

    def test_verify_wrong_password(self):
        """Wrong password should fail verification."""
        from app.services.auth_service import hash_password, verify_password
        hashed = hash_password("correct_password")
        assert verify_password("wrong_password", hashed) is False

    def test_verify_empty_password(self):
        """Empty password handling."""
        from app.services.auth_service import hash_password, verify_password
        hashed = hash_password("")
        assert verify_password("", hashed) is True
        assert verify_password("x", hashed) is False

    def test_bcrypt_format(self):
        """Hashed password should be in bcrypt format."""
        from app.services.auth_service import hash_password
        hashed = hash_password("mypassword")
        assert hashed.startswith("$2b$") or hashed.startswith("$2a$")

    def test_same_password_different_hash(self):
        """Same password should generate different hashes (salt)."""
        from app.services.auth_service import hash_password
        h1 = hash_password("password123")
        h2 = hash_password("password123")
        assert h1 != h2  # Different salts

    def test_unicode_password(self):
        """Unicode passwords should work."""
        from app.services.auth_service import hash_password, verify_password
        hashed = hash_password("密码123!@#")
        assert verify_password("密码123!@#", hashed) is True

    def test_long_password(self):
        """Long passwords should work."""
        from app.services.auth_service import hash_password, verify_password
        long_pw = "a" * 50
        hashed = hash_password(long_pw)
        assert verify_password(long_pw, hashed) is True


class TestJWT:
    """Test JWT token creation and decoding."""

    def test_create_access_token(self):
        """Access token should contain user info."""
        from app.services.auth_service import create_access_token, decode_token
        token = create_access_token(1, "testuser", "user")
        decoded = decode_token(token)
        assert decoded["sub"] == "1"
        assert decoded["username"] == "testuser"
        assert decoded["role"] == "user"
        assert decoded["type"] == "access"

    def test_create_admin_access_token(self):
        """Admin token should have admin role."""
        from app.services.auth_service import create_access_token, decode_token
        token = create_access_token(99, "admin_user", "admin")
        decoded = decode_token(token)
        assert decoded["role"] == "admin"
        assert decoded["sub"] == "99"

    def test_create_refresh_token(self):
        """Refresh token should have refresh type."""
        from app.services.auth_service import create_refresh_token, decode_token
        token = create_refresh_token(42)
        decoded = decode_token(token)
        assert decoded["sub"] == "42"
        assert decoded["type"] == "refresh"

    def test_token_expiry(self):
        """Token should have an expiration time."""
        from app.services.auth_service import create_access_token, decode_token
        from datetime import datetime, timezone
        token = create_access_token(1, "u", "user")
        decoded = decode_token(token)
        assert "exp" in decoded
        exp_time = datetime.fromtimestamp(decoded["exp"], tz=timezone.utc)
        now = datetime.now(timezone.utc)
        # Should expire in the future, within 31 minutes
        diff = (exp_time - now).total_seconds()
        assert 0 < diff < 31 * 60

    def test_invalid_token_raises(self):
        """Decoding an invalid token should raise an error."""
        from app.services.auth_service import decode_token
        from jose import JWTError
        with pytest.raises(JWTError):
            decode_token("not.a.valid.token")


class TestRegisterUser:
    """Test user registration."""

    @pytest.mark.asyncio
    async def test_register_new_user(self):
        """Registering a new user should succeed."""
        from app.services.auth_service import register_user
        from app.models.user import UserRole

        db = AsyncMock()
        db.scalars = AsyncMock()
        # Mock: no existing user found
        mock_result = MagicMock()
        mock_result.first.return_value = None
        db.scalars.return_value = mock_result

        user = await register_user(db, "newuser", "new@test.com", "password123")
        assert user.username == "newuser"
        assert user.email == "new@test.com"
        assert user.role == UserRole.user

    @pytest.mark.asyncio
    async def test_register_duplicate_username(self):
        """Registering with existing username should raise error."""
        from app.services.auth_service import register_user

        db = AsyncMock()
        mock_result = MagicMock()
        mock_result.first.return_value = MagicMock()  # User exists
        db.scalars.return_value = mock_result

        with pytest.raises(ValueError, match="用户名或邮箱已存在"):
            await register_user(db, "existing", "e@test.com", "pw123456")


class TestAuthenticateUser:
    """Test user authentication."""

    @pytest.mark.asyncio
    async def test_valid_login(self):
        """Valid credentials should return user."""
        from app.services.auth_service import authenticate_user, hash_password
        from app.models.user import User, UserRole

        hashed = hash_password("correct_pw")
        fake_user = User(
            id=1, username="test", email="t@t.com",
            hashed_password=hashed, role=UserRole.user, is_active=True
        )

        db = AsyncMock()
        mock_result = MagicMock()
        mock_result.first.return_value = fake_user
        db.scalars.return_value = mock_result

        user = await authenticate_user(db, "test", "correct_pw")
        assert user is not None
        assert user.username == "test"

    @pytest.mark.asyncio
    async def test_wrong_password(self):
        """Wrong password should return None."""
        from app.services.auth_service import authenticate_user, hash_password
        from app.models.user import User, UserRole

        hashed = hash_password("correct_pw")
        fake_user = User(
            id=1, username="test", email="t@t.com",
            hashed_password=hashed, role=UserRole.user, is_active=True
        )

        db = AsyncMock()
        mock_result = MagicMock()
        mock_result.first.return_value = fake_user
        db.scalars.return_value = mock_result

        user = await authenticate_user(db, "test", "wrong_pw")
        assert user is None

    @pytest.mark.asyncio
    async def test_inactive_user(self):
        """Inactive user should not be able to login."""
        from app.services.auth_service import authenticate_user, hash_password
        from app.models.user import User, UserRole

        hashed = hash_password("pw123456")
        fake_user = User(
            id=1, username="inactive", email="i@t.com",
            hashed_password=hashed, role=UserRole.user, is_active=False
        )

        db = AsyncMock()
        mock_result = MagicMock()
        mock_result.first.return_value = fake_user
        db.scalars.return_value = mock_result

        user = await authenticate_user(db, "inactive", "pw123456")
        assert user is None


class TestChangePassword:
    """Test password change."""

    @pytest.mark.asyncio
    async def test_change_password_success(self):
        """Changing password with correct old password should work."""
        from app.services.auth_service import change_password, hash_password, verify_password
        from app.models.user import User, UserRole

        hashed = hash_password("old_pw")
        user = User(
            id=1, username="u", email="u@t.com",
            hashed_password=hashed, role=UserRole.user, is_active=True
        )

        db = AsyncMock()
        await change_password(db, user, "old_pw", "new_pw")
        assert verify_password("new_pw", user.hashed_password) is True

    @pytest.mark.asyncio
    async def test_change_password_wrong_old(self):
        """Wrong old password should raise error."""
        from app.services.auth_service import change_password, hash_password
        from app.models.user import User, UserRole

        hashed = hash_password("old_pw")
        user = User(
            id=1, username="u", email="u@t.com",
            hashed_password=hashed, role=UserRole.user, is_active=True
        )

        db = AsyncMock()
        with pytest.raises(ValueError, match="原密码不正确"):
            await change_password(db, user, "wrong_old", "new_pw")
