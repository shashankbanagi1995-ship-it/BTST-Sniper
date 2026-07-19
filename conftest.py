"""Pytest configuration for unit and integration tests."""

import os
import pytest
from pathlib import Path
from typing import Optional, Any


def pytest_configure(config):
    """Register custom markers and load environment variables."""
    # Load .env file first (before any tests are collected)
    from groww_connection import load_env_file
    load_env_file()
    
    config.addinivalue_line(
        "markers", "integration: mark test as requiring live API credentials"
    )
    config.addinivalue_line(
        "markers", "slow: mark test as slow (integration tests with API calls)"
    )


def pytest_collection_modifyitems(config, items):
    """Skip integration tests if credentials are not available."""
    # Load .env file here (at collection time, before any tests run)
    from groww_connection import load_env_file
    load_env_file()
    
    # Credentials should now be loaded, check if they're available
    has_credentials = _has_credentials()
    
    for item in items:
        if "integration" in item.keywords:
            if not has_credentials:
                item.add_marker(
                    pytest.mark.skip(reason="Integration tests skipped: Groww credentials not found")
                )
            else:
                item.add_marker(pytest.mark.slow)


def _has_credentials() -> bool:
    """Check if Groww API credentials are available."""
    # Credentials should be loaded from .env by pytest_collection_modifyitems
    # Accept either: access token, or (API key AND API secret)
    
    # Check for access token (daily update)
    access_token = os.getenv("GROWW_ACCESS_TOKEN", "").strip()
    if access_token:
        return True
    
    # Fall back to API key/secret (constant)
    api_key = os.getenv("GROWW_API_KEY", "").strip()
    api_secret = os.getenv("GROWW_API_SECRET", "").strip()
    
    return bool(api_key and api_secret)


@pytest.fixture(scope="session")
def groww_client():
    """Create and authenticate a Groww API client for integration tests.
    
    This fixture is session-scoped to reuse the same client across all tests,
    reducing authentication overhead.
    """
    from groww_connection import connect, GrowwConnectionError
    
    try:
        client = connect()
        yield client
    except GrowwConnectionError as e:
        pytest.skip(f"Could not authenticate with Groww API: {e}")


@pytest.fixture
def sample_symbols():
    """Return a small list of liquid NSE stocks for testing."""
    # These are major, liquid stocks with excellent data availability
    return [
        "RELIANCE",      # Most liquid, high volume, reliable data
        "TCS",           # Stable, consistent data
        "INFY",          # Tech sector, good volume
        "HDFC",          # Banking sector
        "LT",            # Large-cap, reliable
    ]


@pytest.fixture
def test_symbol():
    """Return a single test symbol for basic integration tests."""
    return "RELIANCE"  # Most reliable for testing


@pytest.fixture
def integration_test_config():
    """Configuration for integration tests."""
    return {
        "lookback_days": 100,  # Reasonable window for testing
        "min_candles": 50,     # Expect at least 50 candles
        "timeout_seconds": 10, # Per-symbol timeout
        "max_symbols": 3,      # Test max 3 symbols to keep runtime reasonable
    }
