from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
import ipaddress
import os
import re
import secrets
from typing import Any
from urllib.parse import urlparse
from app.core.errors import AquilaError


PROHIBITED_TRADING_PATTERNS = (
    "/orders",
    "/place-order",
    "/broker/trade",
    "/broker/order",
    "/transfer-funds",
)

SQL_DANGEROUS_KEYWORDS = re.compile(
    r"\b(DROP|DELETE|TRUNCATE|ALTER|UPDATE|INSERT|GRANT|REVOKE|EXEC|EXECUTE|ATTACH|DETACH|PRAGMA)\b",
    re.IGNORECASE,
)

SCREENER_ALLOWED_FIELDS: dict[str, str] = {
    "symbol": "string",
    "asset_type": "string",
    "sector": "string",
    "exchange_code": "string",
    "latest_close": "number",
    "dollar_volume": "number",
    "return_20d": "number",
    "return_60d": "number",
    "volatility_20d": "number",
    "market_cap": "number",
    "pe_ratio": "number",
    "pb_ratio": "number",
    "roe": "number",
    "revenue_growth_yoy": "number",
    "gross_margin": "number",
    "net_margin": "number",
}

SCREENER_ALLOWED_OPERATORS = {"gt", "gte", "lt", "lte", "eq", "neq", "in", "between"}

OFFICIAL_GEMINI_HOSTS = {"generativelanguage.googleapis.com"}
TRUSTED_OPENAI_COMPAT_HOSTS = {
    "api.openai.com",
    "api.deepseek.com",
    "openrouter.ai",
    "api.groq.com",
    "api.together.xyz",
    "dashscope.aliyuncs.com",
    "127.0.0.1",
    "localhost",
}

# Ephemeral per-boot session token protecting local state-changing endpoints against browser CSRF
LOCAL_SESSION_TOKEN = secrets.token_urlsafe(32)


def validate_screener_rule(field: str, operator: str, value: Any) -> None:
    if field not in SCREENER_ALLOWED_FIELDS:
        raise AquilaError(
            code="SCREENER_FIELD_NOT_ALLOWED",
            message=f"Field '{field}' is not in the Screener security whitelist.",
            status_code=400,
            details={"allowed_fields": sorted(SCREENER_ALLOWED_FIELDS.keys())},
        )
    if operator not in SCREENER_ALLOWED_OPERATORS:
        raise AquilaError(
            code="SCREENER_OPERATOR_NOT_ALLOWED",
            message=f"Operator '{operator}' is not permitted.",
            status_code=400,
            details={"allowed_operators": sorted(SCREENER_ALLOWED_OPERATORS)},
        )
    expected_type = SCREENER_ALLOWED_FIELDS[field]
    if isinstance(value, str) and (";" in value or "--" in value or SQL_DANGEROUS_KEYWORDS.search(value)):
        raise AquilaError(
            code="SCREENER_INVALID_VALUE",
            message="Suspicious SQL expression rejected by security guard.",
            status_code=400,
        )
    if expected_type == "number":
        if operator == "between":
            if not isinstance(value, (list, tuple)) or len(value) != 2 or not all(
                isinstance(x, (int, float)) and not isinstance(x, bool) for x in value
            ):
                raise AquilaError(
                    code="SCREENER_TYPE_MISMATCH",
                    message=f"Operator 'between' on numeric field '{field}' requires [min, max] numbers.",
                    status_code=400,
                )
        elif not isinstance(value, (int, float)) or isinstance(value, bool):
            raise AquilaError(
                code="SCREENER_TYPE_MISMATCH",
                message=f"Field '{field}' requires a numeric value.",
                status_code=400,
            )


def validate_ai_api_base_safety(
    provider: str,
    requested_base: str | None,
    saved_base: str | None,
    using_saved_secret: bool,
) -> str:
    """
    Prevents SSRF and saved API-key exfiltration on `/api/v1/ai/test` and `/api/v1/ai/config`:
    - Blocks cloud metadata IPs (`169.254.169.254`, etc.) and non-http(s) schemes.
    - When testing connectivity using an already-saved vault secret (`using_saved_secret=True`),
      refuses to send that saved key to an arbitrary untrusted override `api_base`!
    """
    default_gemini = "https://generativelanguage.googleapis.com/v1beta"
    raw = (requested_base or saved_base or (default_gemini if provider == "gemini" else "")).strip()
    if not raw:
        return ""

    parsed = urlparse(raw)
    if parsed.scheme not in {"https", "http"} or not parsed.hostname:
        raise AquilaError(
            code="INVALID_AI_API_BASE",
            message="AI API Base URL must be a valid HTTP/HTTPS endpoint.",
            status_code=400,
        )

    host = parsed.hostname.lower()
    if parsed.scheme == "http" and host not in {"127.0.0.1", "localhost"}:
        raise AquilaError(
            code="INSECURE_AI_API_BASE",
            message="Plaintext HTTP is only permitted for localhost (127.0.0.1 / localhost); remote LLM endpoints must use HTTPS.",
            status_code=400,
        )

    try:
        ip = ipaddress.ip_address(host)
        if ip.is_link_local or (ip.is_private and host not in {"127.0.0.1"}):
            raise AquilaError(
                code="SSRF_BLOCKED_AI_BASE",
                message=f"Private or link-local IP '{host}' is blocked by SSRF guard.",
                status_code=403,
            )
    except ValueError:
        pass

    if using_saved_secret and requested_base and requested_base.strip():
        req_norm = requested_base.strip().rstrip("/")
        sav_norm = (saved_base or (default_gemini if provider == "gemini" else "")).strip().rstrip("/")
        allowed_hosts = OFFICIAL_GEMINI_HOSTS if provider == "gemini" else TRUSTED_OPENAI_COMPAT_HOSTS
        if req_norm != sav_norm and host not in allowed_hosts:
            raise AquilaError(
                code="AI_KEY_EXFILTRATION_GUARD",
                message=(
                    f"Refusing to send stored vault API key to untrusted custom host '{host}'. "
                    "Provide an explicit API key when testing a custom endpoint."
                ),
                status_code=403,
            )

    return raw.rstrip("/")


# ============================================================================
# Windows DPAPI Secret Encryption (CryptProtectData / CryptUnprotectData)
# ============================================================================

class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


_DPAPI_PREFIX = "dpapi:"


def protect_secret_dpapi(plaintext: str) -> str:
    """Encrypts a secret string at rest using Windows current-user DPAPI when running on Windows."""
    if not plaintext:
        return ""
    if plaintext.startswith(_DPAPI_PREFIX):
        return plaintext
    if os.name != "nt":
        return plaintext

    try:
        crypt32 = ctypes.windll.crypt32  # type: ignore[attr-defined]
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        raw = plaintext.encode("utf-8")
        buf = ctypes.create_string_buffer(raw, len(raw))
        blob_in = _DATA_BLOB(len(raw), buf)
        blob_out = _DATA_BLOB()
        # CRYPTPROTECT_UI_FORBIDDEN = 0x1
        if crypt32.CryptProtectData(
            ctypes.byref(blob_in),
            "AQUILA_API_VAULT",
            None,
            None,
            None,
            0x1,
            ctypes.byref(blob_out),
        ):
            try:
                encrypted = ctypes.string_at(blob_out.pbData, blob_out.cbData)
                return _DPAPI_PREFIX + base64.b64encode(encrypted).decode("ascii")
            finally:
                kernel32.LocalFree(blob_out.pbData)
    except Exception:
        pass
    return plaintext


def unprotect_secret_dpapi(stored: str) -> str:
    """Decrypts a `dpapi:` secret encrypted by Windows current-user DPAPI (gracefully reads legacy plaintext)."""
    if not stored:
        return ""
    if not stored.startswith(_DPAPI_PREFIX):
        return stored
    if os.name != "nt":
        return ""

    raw_b64 = stored[len(_DPAPI_PREFIX):]
    try:
        enc_bytes = base64.b64decode(raw_b64)
        crypt32 = ctypes.windll.crypt32  # type: ignore[attr-defined]
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        buf = ctypes.create_string_buffer(enc_bytes, len(enc_bytes))
        blob_in = _DATA_BLOB(len(enc_bytes), buf)
        blob_out = _DATA_BLOB()
        if crypt32.CryptUnprotectData(
            ctypes.byref(blob_in),
            None,
            None,
            None,
            None,
            0x1,
            ctypes.byref(blob_out),
        ):
            try:
                dec = ctypes.string_at(blob_out.pbData, blob_out.cbData)
                return dec.decode("utf-8")
            finally:
                kernel32.LocalFree(blob_out.pbData)
    except Exception:
        return ""
    return ""


def redact_secrets(payload: dict[str, Any]) -> dict[str, Any]:
    sensitive = {"api_key", "token", "secret", "password", "authorization", "cookie"}
    sanitized: dict[str, Any] = {}
    for k, v in payload.items():
        if any(s in k.lower() for s in sensitive):
            sanitized[k] = "***REDACTED***"
        elif isinstance(v, dict):
            sanitized[k] = redact_secrets(v)
        else:
            sanitized[k] = v
    return sanitized
