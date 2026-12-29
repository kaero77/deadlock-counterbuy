"""HTTP client for the public Deadlock API (deadlock-api.com).

Verified endpoints used:
- GET {ASSETS_API_BASE}/heroes
- GET {ASSETS_API_BASE}/items
- GET {CORE_API_BASE}/matches/{match_id}/metadata
- GET {CORE_API_BASE}/matches/active
- GET {CORE_API_BASE}/matches/recently-fetched
- GET {CORE_API_BASE}/analytics/hero-stats

Handles HTTP 503 load-shedding with Retry-After, timeouts, and clear offline
error messages without inventing fallback data.
"""

from __future__ import annotations

import asyncio
import io
import json
import re
from dataclasses import dataclass
from typing import Any

import httpx

from .config import (
    ASSETS_API_BASE,
    CORE_API_BASE,
    DEADLOCK_API_KEY,
    HTTP_MAX_RETRIES,
    HTTP_TIMEOUT_SECONDS,
    USER_AGENT,
)


class CatalogRows:
    """Replay a JSON array one row at a time on the catalog worker thread."""

    def __init__(self, payload: bytes):
        self.payload = payload

    def __iter__(self):
        # Bound decoded text too. One non-ASCII character otherwise widens
        # the entire document in Python. Rows may span multiple chunks.
        source = io.TextIOWrapper(io.BytesIO(self.payload), encoding="utf-8-sig", newline="")
        decoder = json.JSONDecoder()
        skip = re.compile(r"[ \r\n\t]*").match
        text, pos = "", 0

        def peek():
            nonlocal text, pos
            while True:
                pos = skip(text, pos).end()
                if pos < len(text):
                    return text[pos]
                text, pos = source.read(65536), 0
                if not text:
                    return ""

        with source:
            if peek() != "[":
                raise ValueError("Expected an item array")
            pos += 1
            if peek() != "]":
                while True:
                    if peek() != "{":
                        raise ValueError("Expected an item object")
                    while True:
                        try:
                            row, pos = decoder.raw_decode(text, pos)
                            break
                        except json.JSONDecodeError:
                            extra = source.read(max(65536, len(text)-pos))
                            if not extra:
                                raise
                            text, pos = text[pos:] + extra, 0
                    yield row
                    if peek() != ",":
                        break
                    pos += 1
            if peek() != "]":
                raise ValueError("Invalid item array")
            pos += 1
            if peek():
                raise ValueError("Trailing data in item array")


class DeadlockAPIError(Exception):
    """Structured error raised for unreachable, rate-limited, or invalid API responses."""

    def __init__(
        self,
        message: str,
        status_code: int = 503,
        retry_after: int | None = None,
        endpoint: str = "",
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.retry_after = retry_after
        self.endpoint = endpoint


@dataclass
class APIHealthResult:
    reachable: bool
    status_code: int | None
    latency_ms: int | None
    message: str
    endpoint: str


class DeadlockAPIClient:
    """Async client wrapper for deadlock-api.com and assets.deadlock-api.com."""

    def __init__(
        self,
        assets_base: str = ASSETS_API_BASE,
        core_base: str = CORE_API_BASE,
        api_key: str = DEADLOCK_API_KEY,
        timeout: float = HTTP_TIMEOUT_SECONDS,
        max_retries: int = HTTP_MAX_RETRIES,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.assets_base = assets_base.rstrip("/")
        self.core_base = core_base.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self.max_retries = max_retries
        self.transport = transport

    def _headers(self) -> dict[str, str]:
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        }
        if self.api_key:
            headers["X-API-Key"] = self.api_key
        return headers

    async def _get_json(self, url: str, *, catalog=False) -> Any:
        last_error: DeadlockAPIError | None = None
        async with httpx.AsyncClient(
            timeout=self.timeout,
            headers=self._headers(),
            transport=self.transport,
            follow_redirects=True,
        ) as client:
            for attempt in range(self.max_retries + 1):
                try:
                    response = await client.get(url)
                except httpx.TimeoutException:
                    last_error = DeadlockAPIError(
                        "Timed out while contacting deadlock-api.com. Try again shortly.",
                        status_code=504,
                        endpoint=url,
                    )
                    if attempt < self.max_retries:
                        await asyncio.sleep(0.5 * (attempt + 1))
                        continue
                    raise last_error
                except httpx.RequestError as exc:
                    raise DeadlockAPIError(
                        f"Could not reach deadlock-api.com (offline or DNS unavailable): {exc}",
                        status_code=503,
                        endpoint=url,
                    ) from exc

                if response.status_code == 200:
                    try:
                        return CatalogRows(response.content) if catalog else response.json()
                    except ValueError as exc:
                        raise DeadlockAPIError(
                            "deadlock-api.com returned invalid JSON.",
                            status_code=502,
                            endpoint=url,
                        ) from exc

                if response.status_code == 404:
                    raise DeadlockAPIError(
                        "Requested resource was not found or has not been indexed yet.",
                        status_code=404,
                        endpoint=url,
                    )

                if response.status_code in (429, 503):
                    raw_retry = response.headers.get("Retry-After", "")
                    retry_after = int(raw_retry) if raw_retry.isdigit() else 2
                    last_error = DeadlockAPIError(
                        "deadlock-api.com is temporarily busy (rate limit or load shedding). "
                        f"Please retry in {retry_after}s.",
                        status_code=response.status_code,
                        retry_after=retry_after,
                        endpoint=url,
                    )
                    if attempt < self.max_retries and retry_after <= 3:
                        await asyncio.sleep(retry_after)
                        continue
                    raise last_error

                raise DeadlockAPIError(
                    f"deadlock-api.com returned HTTP {response.status_code}.",
                    status_code=response.status_code,
                    endpoint=url,
                )

        if last_error:
            raise last_error
        raise DeadlockAPIError("Unexpected API client error.", status_code=500, endpoint=url)

    async def fetch_heroes(self) -> list[dict[str, Any]]:
        data = await self._get_json(f"{self.assets_base}/heroes")
        if not isinstance(data, list):
            raise DeadlockAPIError("Unexpected heroes payload format.", status_code=502)
        return data

    async def fetch_catalog_items(self) -> CatalogRows:
        return await self._get_json(f"{self.assets_base}/items", catalog=True)

    async def fetch_items(self) -> list[dict[str, Any]]:
        data = await self._get_json(f"{self.assets_base}/items")
        if not isinstance(data, list):
            raise DeadlockAPIError("Unexpected items payload format.", status_code=502)
        return data

    async def fetch_history(self, account_id: int):
        data = await self._get_json(f"{self.core_base}/players/{account_id}/match-history")
        return data if isinstance(data, list) else []

    async def fetch_personas(self, accounts: list[int]) -> dict[int, str]:
        """One optional public lookup per roster. Keep only the display names."""
        if not accounts:
            return {}
        try:
            async with httpx.AsyncClient(timeout=4, headers=self._headers(), transport=self.transport) as client:
                response = await client.get(f"{self.core_base}/players/steam",
                                            params={"account_ids": ",".join(map(str, accounts[:12]))})
                response.raise_for_status()
                return {p["account_id"]: p["personaname"].strip()[:100] for p in response.json()
                        if isinstance(p, dict) and p.get("account_id") in accounts
                        and isinstance(p.get("personaname"), str) and p["personaname"].strip()}
        except (httpx.HTTPError, ValueError, TypeError):
            return {}

    async def fetch_match_metadata(self, match_id: int) -> dict[str, Any]:
        if match_id <= 0:
            raise DeadlockAPIError("Match ID must be a positive integer.", status_code=400)
        data = await self._get_json(f"{self.core_base}/matches/{match_id}/metadata")
        if not isinstance(data, dict):
            raise DeadlockAPIError("Unexpected match metadata payload format.", status_code=502)
        return data

    async def custom_match_id(self, party_id: int) -> int | None:
        data = await self._get_json(f"{self.core_base}/matches/custom/{party_id}/match-id")
        value = data.get("match_id") if isinstance(data, dict) else None
        return value if type(value) is int and 0 < value <= 9007199254740991 else None

    async def fetch_active_matches(self, account_id: int | None = None) -> list[dict[str, Any]]:
        url = f"{self.core_base}/matches/active"
        if account_id is not None:
            # SteamID3/account ID filter; this endpoint itself covers only the
            # top 200 matches surfaced by Deadlock's watch tab.
            url = f"{url}?account_ids={account_id}"
        data = await self._get_json(url)
        return data if isinstance(data, list) else []

    async def fetch_recently_fetched_matches(self) -> list[Any]:
        data = await self._get_json(f"{self.core_base}/matches/recently-fetched")
        return data if isinstance(data, list) else []

    async def fetch_hero_stats(self) -> list[dict[str, Any]]:
        data = await self._get_json(f"{self.core_base}/analytics/hero-stats")
        return data if isinstance(data, list) else []

    async def check_health(self) -> APIHealthResult:
        url = f"{self.assets_base}/heroes"
        loop = asyncio.get_running_loop()
        started = loop.time()
        try:
            async with httpx.AsyncClient(
                timeout=min(self.timeout, 6.0),
                headers=self._headers(),
                transport=self.transport,
            ) as client:
                response = await client.get(url)
            latency = int((loop.time() - started) * 1000)
            if response.status_code == 200:
                return APIHealthResult(
                    reachable=True,
                    status_code=200,
                    latency_ms=latency,
                    message="Connected to deadlock-api.com assets service.",
                    endpoint=url,
                )
            return APIHealthResult(
                reachable=False,
                status_code=response.status_code,
                latency_ms=latency,
                message=f"Reached server, but received HTTP {response.status_code}.",
                endpoint=url,
            )
        except httpx.RequestError as exc:
            return APIHealthResult(
                reachable=False,
                status_code=None,
                latency_ms=None,
                message=f"Offline or unreachable from this machine ({exc.__class__.__name__}).",
                endpoint=url,
            )
