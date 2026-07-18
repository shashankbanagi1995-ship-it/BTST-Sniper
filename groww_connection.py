"""Groww API authentication and connection check."""

import os
import time
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple


class GrowwConnectionError(Exception):
    """An error the user can act on while connecting to Groww."""


def load_env_file(path: str = ".env") -> None:
    """Load missing environment variables from a simple .env file."""
    env_file = Path(path)
    if not env_file.exists():
        return

    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


def get_credentials() -> Tuple[str, str]:
    """Return the Groww API key and secret, or a clear configuration error."""
    load_env_file()
    api_key = os.getenv("GROWW_API_KEY", "").strip()
    api_secret = os.getenv("GROWW_API_SECRET", "").strip()
    if not api_key or not api_secret:
        raise GrowwConnectionError(
            "Groww credentials are missing. Copy .env.example to .env and set "
            "GROWW_API_KEY and GROWW_API_SECRET."
        )
    return api_key, api_secret


def retry(operation: Callable[[], Any], attempts: int = 3, delay_seconds: float = 1) -> Any:
    """Retry temporary API failures, then return a useful error."""
    last_error: Optional[Exception] = None
    for attempt in range(1, attempts + 1):
        try:
            return operation()
        except Exception as error:  # The SDK exposes several transport exception types.
            last_error = error
            if attempt < attempts:
                time.sleep(delay_seconds * attempt)

    raise GrowwConnectionError(
        "Could not reach Groww after 3 attempts. Check your internet connection, "
        "API subscription, and whether today's API key approval is active."
    ) from last_error


def connect() -> Any:
    """Authenticate with Groww and return an authenticated SDK client."""
    api_key, api_secret = get_credentials()
    try:
        from growwapi import GrowwAPI
    except ImportError as error:
        raise GrowwConnectionError(
            "Groww SDK is not installed. Run 'uv sync' and try again."
        ) from error

    try:
        access_token = retry(
            lambda: GrowwAPI.get_access_token(api_key=api_key, secret=api_secret)
        )
        return GrowwAPI(access_token)
    except GrowwConnectionError:
        raise
    except Exception as error:
        raise GrowwConnectionError(
            "Groww rejected the credentials. Generate or approve today's API key in Groww "
            "and verify GROWW_API_KEY and GROWW_API_SECRET in .env."
        ) from error


def check_connection(client: Optional[Any] = None) -> Dict[str, Any]:
    """Confirm that an authenticated client can access the F&O segment."""
    if client is None:
        client = connect()
    try:
        profile = retry(client.get_user_profile)
    except GrowwConnectionError:
        raise
    except Exception as error:
        raise GrowwConnectionError(
            "Groww authentication succeeded, but the account profile could not be read. "
            "Check your API subscription and try again."
        ) from error

    if "FNO" not in profile.get("active_segments", []):
        raise GrowwConnectionError(
            "Groww connected, but F&O is not enabled for this account. Enable the F&O "
            "segment in Groww before running the scanner."
        )
    return profile
