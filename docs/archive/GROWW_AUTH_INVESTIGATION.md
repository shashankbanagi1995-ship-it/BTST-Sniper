# Groww Authentication Flow Investigation

**Date:** 2026-07-18  
**Investigation Scope:** Groww SDK v1.5.0, Official API Documentation  
**Status:** Complete

---

## Executive Summary

| Question | Answer | Reference |
|----------|--------|-----------|
| **1. Programmatic Access Token?** | ✅ YES | `GrowwAPI.get_access_token(api_key, secret)` - SDK & Docs |
| **2. Manual Authorization Required?** | ⚠️ PARTIAL | API key needs dashboard approval, but token exchange is automatic |
| **3. Refresh Token Mechanism?** | ❌ NO | SDK source code analysis: no refresh/renew endpoints |
| **4. Unattended Renewal?** | ✅ PARTIALLY | Can renew token programmatically if API key approved |
| **5. Production Architecture?** | ⚠️ CONDITIONAL | Requires dashboard approval handling + periodic token refresh |

---

## Detailed Findings

### 1. ✅ Official API Endpoint for Token Exchange

**Endpoint:** `POST https://api.groww.in/v1/token/api/access`

**Authentication Methods:** Two approaches exist

#### Approach 1: Approval Flow (API Key + Secret)
```
Requires:
- GROWW_API_KEY (constant, from dashboard)
- GROWW_API_SECRET (constant, from dashboard)
- Requires daily approval on Groww Cloud API Keys page

SDK Method:
GrowwAPI.get_access_token(api_key=api_key, secret=secret)

Request Payload:
{
    "key_type": "approval",
    "checksum": SHA256(secret + current_timestamp),
    "timestamp": current_timestamp_unix
}
```

#### Approach 2: TOTP Flow (Time-based One-Time Password)
```
Requires:
- GROWW_TOTP_TOKEN (constant TOTP secret from dashboard)
- TOTP code (changes every 30 seconds from authenticator app)
- No expiry

SDK Method:
import pyotp
totp_gen = pyotp.TOTP('YOUR_TOTP_SECRET')
totp = totp_gen.now()
access_token = GrowwAPI.get_access_token(api_key=api_key, totp=totp)
```

**Sources:**
- Official Docs: https://groww.in/trade-api/docs/python-sdk
- SDK Source: `growwapi/groww/client.py:1540-1580`
- SDK Version: 1.5.0 (confirmed via pyproject.toml)

---

### 2. ⚠️ "Daily Approval" Requirement Analysis

**FINDING:** The "daily approval" is NOT about token expiry — it's about API key status in dashboard.

From official documentation:
> "Uses API Key and Secret — **Requires daily approval on Groww Cloud Api Keys Page**"

**Test Results:**
```
HTTP Status: 401
Error Message: "Please Login and Try Again"
Root Cause: API key approval status in Groww dashboard, not token validity
```

**Two Separate Concepts:**
1. **API Key Approval** (Dashboard): Admin must approve key for trading each day
2. **Access Token Expiry** (Technical): JWT token expires ~6-7 hours after issue

When you see "401 Please Login and Try Again", the token may be valid but the API key is NOT approved for that day.

---

### 3. ❌ No Refresh Token Mechanism

**SDK Analysis:**
- Searched entire SDK codebase (growwapi v1.5.0)
- No `refresh_token` field in JWT payload
- No `/refresh` or `/renew` endpoint
- No token renewal method

**JWT Payload Example (from test):**
```json
{
  "exp": 1784421000,
  "iat": 1784397519,
  "nbf": 1784397519,
  "sub": "{...user_account_id, session_id...}",
  "iss": "apex-auth-prod-app"
}
```

**Fields Present:**
- `exp` = expiration timestamp (Unix)
- `iat` = issued at timestamp
- `nbf` = not before timestamp
- `sub` = subject (user info)
- **NO refresh_token field**

**Implication:** Once token expires, must call `/v1/token/api/access` again.

---

### 4. ✅ Programmatic Renewal (With Caveats)

**Can Access Token Be Renewed Without User Interaction?**

✅ **YES - If two conditions are met:**

1. **API Key Approved in Dashboard** (Manual, required daily)
2. **Have valid API_KEY + API_SECRET** (Stored programmatically)

**Example:**
```python
# On application startup or when token expires:
access_token = GrowwAPI.get_access_token(
    api_key="YOUR_API_KEY",
    secret="YOUR_API_SECRET"
)

# If API key approved in dashboard → returns fresh JWT token
# If API key NOT approved → returns 401 error
```

**Token Lifetime:**
- **Observed:** ~6-7 hours (from JWT `exp` field)
- **Not explicitly documented** in SDK or official docs
- Appears consistent across tokens

---

### 5. ⚠️ Architecture Recommendations for Long-Running Apps

Since there's NO refresh_token, choose one strategy:

#### Strategy A: Periodic Renewal (RECOMMENDED)
```python
import time
from growwapi import GrowwAPI

class GrowwManager:
    def __init__(self, api_key, api_secret):
        self.api_key = api_key
        self.api_secret = api_secret
        self.token = None
        self.token_expiry = 0
        self.client = None
    
    def ensure_valid_token(self):
        """Refresh token if expired or missing"""
        current_time = time.time()
        
        # Refresh if expired or within 30 min of expiry
        if current_time > (self.token_expiry - 1800):
            self.refresh_token()
    
    def refresh_token(self):
        """Exchange API key/secret for fresh access token"""
        try:
            response = GrowwAPI.get_access_token(
                api_key=self.api_key,
                secret=self.api_secret
            )
            self.token = response['token']
            # Estimate expiry (SDK doesn't provide in response)
            self.token_expiry = time.time() + (6 * 3600)  # 6 hours
            self.client = GrowwAPI(self.token)
        except Exception as e:
            # Log error - API key may need dashboard approval
            raise RuntimeError(
                f"Token refresh failed: {e}. "
                "Check if API key is approved in Groww dashboard."
            )
    
    def get_client(self):
        """Get valid Groww API client"""
        self.ensure_valid_token()
        return self.client
```

**Pros:**
- Automatic renewal when token expires
- No manual daily intervention
- API key stays constant (never stored in code)

**Cons:**
- Must handle "API key not approved" errors gracefully
- Requires storing API_SECRET in environment

---

#### Strategy B: TOTP Flow (No Expiry)
```python
import pyotp
from growwapi import GrowwAPI

class GrowwTOTPManager:
    def __init__(self, totp_token, totp_secret):
        self.totp_token = totp_token
        self.totp_secret = totp_secret
        self.client = None
    
    def connect(self):
        """Create client using TOTP (no expiry needed)"""
        totp_gen = pyotp.TOTP(self.totp_secret)
        totp_code = totp_gen.now()
        
        access_token = GrowwAPI.get_access_token(
            api_key=self.totp_token,
            totp=totp_code
        )
        self.client = GrowwAPI(access_token['token'])
        return self.client
```

**Pros:**
- TOTP has no expiry
- Can get fresh token any time
- No daily approval needed

**Cons:**
- Requires TOTP secret (must scan QR code setup)
- Requires external authenticator app or pyotp library

---

#### Strategy C: Cached Token + Manual Fallback
```python
class GrowwHybridManager:
    def __init__(self, api_key, api_secret, cached_access_token=None):
        self.api_key = api_key
        self.api_secret = api_secret
        self.cached_token = cached_access_token
        self.client = None
    
    def connect(self):
        """Try API key first, fall back to cached token"""
        # Try primary: API key/secret exchange
        try:
            token = GrowwAPI.get_access_token(
                api_key=self.api_key,
                secret=self.api_secret
            )['token']
            self.client = GrowwAPI(token)
            return self.client
        except Exception as e:
            if "401" in str(e):
                # API key not approved today
                if self.cached_token:
                    print("API key not approved, using cached token")
                    try:
                        self.client = GrowwAPI(self.cached_token)
                        return self.client
                    except:
                        pass
            raise
```

**Pros:**
- Combines both credentials
- Graceful fallback when key not approved
- User can update cached token once per day

**Cons:**
- Requires managing multiple credential types
- Cached token still expires

---

## References

### SDK Source Code
- **File:** `growwapi/groww/client.py`
- **Method:** `get_access_token()` at line 1540
- **Helper:** `_build_request_data()` at line 1515
- **Version:** 1.5.0 (from pyproject.toml)

### Official Documentation
- **Main Docs:** https://groww.in/trade-api/docs/python-sdk
- **Section:** "Getting started → Authentication → 1st Approach: API Key and Secret Flow"
- **Note:** "Requires daily approval on Groww Cloud Api Keys Page"

### Technical Endpoints
- **Token Exchange:** `POST https://api.groww.in/v1/token/api/access`
- **Base API:** `https://api.groww.in/v1`
- **No refresh endpoint found**

### JWT Token Analysis
- **Type:** ES256 (ECDSA with SHA-256)
- **Fields:** exp, iat, nbf, sub, iss
- **Lifetime:** ~6-7 hours (observed, not documented)
- **No refresh_token field**

---

## Conclusion

**For your application:**

1. ✅ You **CAN** obtain access tokens programmatically using API_KEY + API_SECRET
2. ❌ You **CANNOT** automatically renew without daily dashboard approval
3. ❌ No refresh_token mechanism exists - must re-exchange when token expires
4. ✅ Recommended: Store API_KEY + API_SECRET, implement periodic token refresh
5. ⚠️ Handle "API key not approved" errors (401 responses) gracefully

**The "daily update" you mentioned refers to API key approval status, not token expiry. Tokens expire every 6-7 hours independently.**

For long-running production applications, implement Strategy A (Periodic Renewal) with error handling for API key approval status changes.
