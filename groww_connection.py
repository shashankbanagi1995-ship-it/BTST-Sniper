"""Groww API authentication and connection check."""

import os
import time
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple


def debug_print(message: str) -> None:
    """Print debug message with [Groww] prefix."""
    print(f"[Groww] {message}")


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
    """Authenticate with Groww and return an authenticated SDK client.
    
    Strategy:
    1. Use GROWW_API_KEY + GROWW_API_SECRET (constant, always work)
    2. If needed, fall back to GROWW_ACCESS_TOKEN (daily update)
    
    The API key/secret are used to exchange for a fresh access token.
    This ensures we always get a valid token, even if the stored one expires.
    """
    try:
        from growwapi import GrowwAPI
    except ImportError as error:
        raise GrowwConnectionError(
            "Groww SDK is not installed. Run 'uv sync' and try again."
        ) from error

    # Load all credentials
    load_env_file()
    api_key = os.getenv("GROWW_API_KEY", "").strip()
    api_secret = os.getenv("GROWW_API_SECRET", "").strip()
    access_token = os.getenv("GROWW_ACCESS_TOKEN", "").strip()
    
    # Primary strategy: Use API key/secret (constant, reliable)
    # TOTP keys are JWTs (start with "eyJ"); approval keys are plain hex strings.
    if api_key and api_secret:
        try:
            if api_key.startswith("eyJ"):
                # TOTP flow: generate a fresh 6-digit code on every attempt so
                # that retries across a 30-second window boundary still succeed.
                debug_print("Exchanging TOTP key/secret for access token...")
                try:
                    import pyotp
                except ImportError as exc:
                    raise GrowwConnectionError(
                        "TOTP API key detected but pyotp is not installed. "
                        "Run: pip install pyotp"
                    ) from exc
                token = retry(
                    lambda: GrowwAPI.get_access_token(
                        api_key=api_key, totp=pyotp.TOTP(api_secret).now()
                    )
                )
            else:
                # Approval flow: HMAC-based checksum exchange.
                debug_print("Exchanging API key/secret for access token...")
                token = retry(
                    lambda: GrowwAPI.get_access_token(api_key=api_key, secret=api_secret)
                )
            debug_print("Token exchange successful")
            return GrowwAPI(token)
        except GrowwConnectionError:
            # If API key/secret fails and we have access token, try it as fallback
            if access_token:
                debug_print("API key exchange failed, trying cached access token...")
                try:
                    client = GrowwAPI(access_token)
                except Exception as e:
                    raise GrowwConnectionError(
                        "Both API key exchange and access token failed. "
                        "Verify credentials in .env are valid."
                    ) from e
                # Probe: verify the token is actually accepted by the server.
                # GrowwAPI.__init__ never makes a network call, so a client can
                # be constructed with an expired or invalidated token without error.
                # One real call is required to confirm the session is live.
                try:
                    debug_print("Verifying cached access token with server...")
                    client.get_user_profile()
                except Exception as e:
                    raise GrowwConnectionError(
                        "Cached access token is server-side invalid or expired. "
                        "Generate a fresh GROWW_ACCESS_TOKEN from the Groww API "
                        "dashboard and update it in .env."
                    ) from e
                debug_print("Cached access token verified successfully")
                return client
            raise
        except Exception as error:
            raise GrowwConnectionError(
                "Groww rejected the credentials. Verify GROWW_API_KEY and GROWW_API_SECRET "
                "are correct, and whether today's API key approval is active."
            ) from error
    
    # Fallback: Use access token only (if API key/secret not provided)
    if access_token:
        try:
            debug_print("Authenticating with cached access token...")
            return GrowwAPI(access_token)
        except Exception as error:
            raise GrowwConnectionError(
                "Access token authentication failed. Update GROWW_ACCESS_TOKEN in .env."
            ) from error
    
    # No credentials available
    raise GrowwConnectionError(
        "Groww credentials are missing. Set at least GROWW_API_KEY + GROWW_API_SECRET."
    )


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
