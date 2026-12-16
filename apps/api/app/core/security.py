from __future__ import annotations

import re
from typing import Any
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
