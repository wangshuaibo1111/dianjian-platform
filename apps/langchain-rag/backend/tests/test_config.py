"""Tests for application configuration."""
import pytest


class TestSettings:
    """Test application settings / config."""

    def test_default_admin_username(self):
        """Admin username should default to 'admin'."""
        from app.config import settings
        assert settings.admin_username == "admin"

    def test_default_admin_password(self):
        """Admin password should default to '123456'."""
        from app.config import settings
        assert settings.admin_password == "123456"

    def test_jwt_algorithm(self):
        """JWT algorithm should be HS256."""
        from app.config import settings
        assert settings.jwt_algorithm == "HS256"

    def test_access_token_expire(self):
        """Access token should expire in 30 minutes."""
        from app.config import settings
        assert settings.access_token_expire_minutes == 30

    def test_refresh_token_expire(self):
        """Refresh token should expire in 7 days."""
        from app.config import settings
        assert settings.refresh_token_expire_days == 7

    def test_chunk_size(self):
        """Default chunk size should be 100 (hard benchmark v2)."""
        from app.config import settings
        assert settings.chunk_size == 100

    def test_chunk_overlap(self):
        """Default chunk overlap should be 20."""
        from app.config import settings
        assert settings.chunk_overlap == 20

    def test_retrieval_top_k(self):
        """Default candidate pool should be 20 (hard benchmark v2)."""
        from app.config import settings
        assert settings.retrieval_top_k == 20

    def test_final_top_k(self):
        """Final top-k for generation should be 5."""
        from app.config import settings
        assert settings.final_top_k == 5

    def test_rerank_defaults(self):
        """Rerank should be enabled with the pilot-winning model."""
        from app.config import settings
        assert settings.rerank_enabled is True
        assert settings.rerank_model == "qwen3.7-text-rerank"
        assert settings.rerank_top_n == 20

    def test_parent_child_defaults(self):
        """Parent-child chunking: children retrieve, parents feed the LLM."""
        from app.config import settings
        assert settings.parent_chunk_size == 400
        assert settings.parent_chunk_overlap == 40
        assert settings.parent_context_top_k == 5

    def test_similarity_threshold(self):
        """Similarity threshold should be reasonable (0-1 range)."""
        from app.config import settings
        assert 0 < settings.similarity_threshold < 1

    def test_text_and_vision_models_set(self):
        """Text and vision models should be qwen models."""
        from app.config import settings
        assert "qwen" in settings.text_model
        assert "qwen" in settings.vision_model

    def test_strict_rag_defaults(self):
        """Strict RAG should be enabled with a valid refusal threshold."""
        from app.config import settings
        assert settings.strict_rag is True
        assert 0 < settings.refusal_threshold < 1

    def test_embedding_model_set(self):
        """Embedding model should be set."""
        from app.config import settings
        assert "embedding" in settings.embedding_model

    def test_data_dir_exists(self):
        """Data directory path should be a Path object."""
        from app.config import settings
        from pathlib import Path
        assert isinstance(settings.data_dir, Path)

    def test_database_url_is_sqlite(self):
        """Database URL should use SQLite."""
        from app.config import settings
        assert "sqlite" in settings.database_url
        assert "aiosqlite" in settings.database_url


class TestUserRole:
    """Test user role enum."""

    def test_roles_exist(self):
        """Should have admin and user roles."""
        from app.models.user import UserRole
        roles = [r.value for r in UserRole]
        assert "admin" in roles
        assert "user" in roles

    def test_role_equality(self):
        """Role comparison should work."""
        from app.models.user import UserRole
        assert UserRole.admin.value == "admin"
        assert UserRole.user.value == "user"


class TestDocumentStatus:
    """Test document status enum."""

    def test_statuses_exist(self):
        """All expected statuses should be defined."""
        from app.models.document import DocumentStatus
        statuses = [s.value for s in DocumentStatus]
        assert "pending" in statuses
        assert "parsing" in statuses
        assert "embedding" in statuses
        assert "ready" in statuses
        assert "failed" in statuses
