from __future__ import annotations

import socket
from pathlib import Path
from typing import Any


def probe_moomoo_opend(host: str = "127.0.0.1", port: int = 11111) -> dict[str, Any]:
    client_dir = Path("C:/Program Files/moomoo")
    opend_listening = False
    try:
        with socket.create_connection((host, port), timeout=0.6):
            opend_listening = True
    except OSError:
        opend_listening = False

    if opend_listening:
        status = "INSTALLED_NOT_VERIFIED"
        notes = (
            f"OpenD TCP socket reachable at {host}:{port}. "
            "US market quote permissions and historical K-line quota must be verified per account; "
            "live order placement is permanently disabled in AQUILA."
        )
    elif client_dir.exists():
        status = "INSTALLED_NOT_VERIFIED"
        notes = (
            f"Moomoo desktop client found at '{client_dir}', but OpenD gateway ({host}:{port}) is offline. "
            "Read-only adapter remains standby."
        )
    else:
        status = "NOT_INSTALLED"
        notes = "Moomoo desktop client and OpenD gateway not detected."

    return {
        "status": status,
        "desktop_installed": client_dir.exists(),
        "opend_host": host,
        "opend_port": port,
        "opend_listening": opend_listening,
        "trading_enabled": False,
        "allowed_capabilities": ["quote_snapshot", "historical_kline", "trading_calendar", "security_reference"],
        "notes": notes,
    }
