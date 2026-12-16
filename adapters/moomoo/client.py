from __future__ import annotations

from typing import Any
from adapters.moomoo.permissions import probe_moomoo_opend


class MoomooReadOnlyClient:
    """Strictly read-only Moomoo OpenD adapter. Order placement / cancellation methods do not exist."""

    def __init__(self, host: str = "127.0.0.1", port: int = 11111) -> None:
        self.host = host
        self.port = port

    def check_status(self) -> dict[str, Any]:
        return probe_moomoo_opend(self.host, self.port)
