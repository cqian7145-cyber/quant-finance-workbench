from __future__ import annotations

import hashlib
import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import httpx


class SecEdgarClient:
    """SEC EDGAR REST client enforcing Fair Access (<= 8 req/s), descriptive User-Agent, and Bronze caching."""

    BASE_URL = "https://data.sec.gov"
    _lock = threading.Lock()
    _last_request_ts: float = 0.0
    MIN_INTERVAL_SEC: float = 0.13  # Max ~7.7 req/sec (< SEC 10 req/sec ceiling)

    def __init__(self, user_agent: str, bronze_dir: Path, timeout: float = 25.0) -> None:
        if not user_agent or "@" not in user_agent:
            user_agent = "AQUILA-Research-Workstation research@aquila-local.dev"
        self.user_agent = user_agent
        self.bronze_dir = bronze_dir
        self.bronze_dir.mkdir(parents=True, exist_ok=True)
        self.timeout = timeout

    @staticmethod
    def normalize_cik(cik: str | int) -> str:
        digits = "".join(ch for ch in str(cik) if ch.isdigit())
        if not digits:
            raise ValueError(f"Invalid SEC CIK: {cik}")
        return digits.zfill(10)

    def _throttle(self) -> None:
        with self._lock:
            now = time.monotonic()
            elapsed = now - self.__class__._last_request_ts
            if elapsed < self.MIN_INTERVAL_SEC:
                time.sleep(self.MIN_INTERVAL_SEC - elapsed)
            self.__class__._last_request_ts = time.monotonic()

    def _fetch_json(self, url: str, cache_key: str, max_age_hours: float = 12.0) -> tuple[dict[str, Any], Path, str]:
        cache_path = self.bronze_dir / f"{cache_key}.json"
        if cache_path.exists():
            age_hours = (time.time() - cache_path.stat().st_mtime) / 3600.0
            if age_hours <= max_age_hours:
                raw_bytes = cache_path.read_bytes()
                digest = hashlib.sha256(raw_bytes).hexdigest()
                return json.loads(raw_bytes.decode("utf-8")), cache_path, digest

        headers = {
            "User-Agent": self.user_agent,
            "Accept": "application/json",
            "Accept-Encoding": "gzip, deflate",
        }

        last_exc: Exception | None = None
        for attempt in range(3):
            self._throttle()
            try:
                with httpx.Client(timeout=self.timeout, headers=headers, follow_redirects=True) as client:
                    resp = client.get(url)
                    if resp.status_code in (429, 500, 502, 503, 504):
                        time.sleep(0.5 * (2**attempt))
                        continue
                    resp.raise_for_status()
                    raw_bytes = resp.content
                    payload = json.loads(raw_bytes.decode("utf-8"))
                    envelope = {
                        "_aquila_bronze_meta": {
                            "source_url": url,
                            "retrieved_at": datetime.now(timezone.utc).isoformat(),
                            "sha256": hashlib.sha256(raw_bytes).hexdigest(),
                        },
                        "data": payload,
                    }
                    cache_bytes = json.dumps(envelope, ensure_ascii=False).encode("utf-8")
                    cache_path.write_bytes(cache_bytes)
                    return payload, cache_path, envelope["_aquila_bronze_meta"]["sha256"]
            except Exception as exc:
                last_exc = exc
                time.sleep(0.4 * (2**attempt))

        raise RuntimeError(f"SEC EDGAR fetch failed for {url}: {last_exc}")

    def get_submissions(self, cik: str | int, max_age_hours: float = 12.0) -> tuple[dict[str, Any], Path, str, str]:
        cik10 = self.normalize_cik(cik)
        url = f"{self.BASE_URL}/submissions/CIK{cik10}.json"
        payload, bronze_path, digest = self._fetch_json(url, f"submissions_CIK{cik10}", max_age_hours=max_age_hours)
        if "data" in payload and "_aquila_bronze_meta" in payload:
            payload = payload["data"]
        return payload, bronze_path, digest, url

    def get_company_facts(self, cik: str | int, max_age_hours: float = 12.0) -> tuple[dict[str, Any], Path, str, str]:
        cik10 = self.normalize_cik(cik)
        url = f"{self.BASE_URL}/api/xbrl/companyfacts/CIK{cik10}.json"
        payload, bronze_path, digest = self._fetch_json(url, f"companyfacts_CIK{cik10}", max_age_hours=max_age_hours)
        if "data" in payload and "_aquila_bronze_meta" in payload:
            payload = payload["data"]
        return payload, bronze_path, digest, url

    def get_filing_html(self, filing_url: str, accession_no: str, max_bytes: int = 3_500_000) -> tuple[str, Path]:
        """Downloads and caches primary 10-K/10-Q HTML document in Bronze storage under SEC Fair Access throttling."""
        safe_acc = "".join(ch for ch in accession_no if ch.isalnum() or ch == "-")
        cache_path = self.bronze_dir / f"filing_doc_{safe_acc}.html"
        if cache_path.exists() and cache_path.stat().st_size > 200:
            return cache_path.read_text(encoding="utf-8", errors="replace"), cache_path

        headers = {
            "User-Agent": self.user_agent,
            "Accept": "text/html,application/xhtml+xml,*/*",
            "Accept-Encoding": "gzip, deflate",
        }
        self._throttle()
        with httpx.Client(timeout=self.timeout, headers=headers, follow_redirects=True) as client:
            resp = client.get(filing_url)
            resp.raise_for_status()
            raw_bytes = resp.content[:max_bytes]
            cache_path.write_bytes(raw_bytes)
            return raw_bytes.decode("utf-8", errors="replace"), cache_path
