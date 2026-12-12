"""Pytest configuration and shared fixtures."""
import sys
import os
import tempfile
import pytest
from pathlib import Path

# Ensure backend is in the Python path
BACKEND_DIR = Path(__file__).parent.parent
sys.path.insert(0, str(BACKEND_DIR))

# Set fake API key for testing (tests don't make real API calls)
os.environ["DASHSCOPE_API_KEY"] = "sk-test-fake-key-for-testing"

# Override config paths to use temp directories


@pytest.fixture
def temp_data_dir():
    """Create a temporary data directory for testing."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)
