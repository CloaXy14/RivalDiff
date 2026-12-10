"""RFC 9309 compliant robots.txt policy checker with SSRF validation and per-run cache."""

from __future__ import annotations

import urllib.parse
import urllib.robotparser
from dataclasses import dataclass

import httpcore
import httpx

from app.ingest.fetcher import PinnedNetworkBackend, _PinnedAsyncTransport
from app.ingest.url_guard import (
    RIVALDIFF_USER_AGENT,
    DenylistConfig,
    DnsResolver,
    HostRateLimiter,
    UrlGuardError,
    resolve_and_validate_url,
    validate_url_static,
)

DEFAULT_ROBOTS_MAX_REDIRECTS = 5
DEFAULT_ROBOTS_MAX_BYTES = 512 * 1024
_REDIRECT_STATUS_CODES: frozenset[int] = frozenset({301, 302, 303, 307, 308})


@dataclass(frozen=True, slots=True)
class RobotsDecision:
    """Outcome of a robots.txt policy check for a target URL."""

    url: str
    robots_url: str
    allowed: bool
    status_code: int | None
    cached: bool
    reason: str


@dataclass(frozen=True, slots=True)
class _CachedRobotsPolicy:
    robots_url: str
    parser: urllib.robotparser.RobotFileParser | None
    status_code: int | None
    fixed_allow: bool
    reason: str


class RobotsChecker:
    """Per-run RFC 9309 robots.txt checker with SSRF protection and host rate limiting."""

    def __init__(
        self,
        *,
        rate_limiter: HostRateLimiter | None = None,
        http_client: httpx.AsyncClient | None = None,
        dns_resolver: DnsResolver | None = None,
        denylist: DenylistConfig | None = None,
        user_agent: str = RIVALDIFF_USER_AGENT,
        max_redirects: int = DEFAULT_ROBOTS_MAX_REDIRECTS,
        max_bytes: int = DEFAULT_ROBOTS_MAX_BYTES,
        inner_network_backend: httpcore.AsyncNetworkBackend | None = None,
    ) -> None:
        self._rate_limiter = rate_limiter or HostRateLimiter(min_interval_s=1.0)
        self._http_client = http_client
        self._dns_resolver = dns_resolver
        self._denylist = denylist
        self._user_agent = user_agent
        self._max_redirects = max_redirects
        self._max_bytes = max_bytes
        self._inner_network_backend = inner_network_backend
        self._cache: dict[tuple[str, str, int], _CachedRobotsPolicy] = {}

    @property
    def rate_limiter(self) -> HostRateLimiter:
        return self._rate_limiter

    def _evaluate_cached(
        self,
        entry: _CachedRobotsPolicy,
        target_url: str,
        *,
        cached: bool,
    ) -> RobotsDecision:
        if entry.parser is not None:
            allowed = bool(entry.parser.can_fetch(self._user_agent, target_url))
            reason = "allowed by robots.txt" if allowed else "disallowed by robots.txt"
            return RobotsDecision(
                url=target_url,
                robots_url=entry.robots_url,
                allowed=allowed,
                status_code=entry.status_code,
                cached=cached,
                reason=reason,
            )
        return RobotsDecision(
            url=target_url,
            robots_url=entry.robots_url,
            allowed=entry.fixed_allow,
            status_code=entry.status_code,
            cached=cached,
            reason=entry.reason,
        )

    async def can_fetch(self, url: str) -> RobotsDecision:
        """Check whether RIVALDIFF_USER_AGENT may fetch url under RFC 9309."""
        try:
            canonical_target, host, port = validate_url_static(url, denylist=self._denylist)
        except UrlGuardError as exc:
            return RobotsDecision(
                url=url,
                robots_url="",
                allowed=False,
                status_code=None,
                cached=False,
                reason=f"URL blocked by guard: {exc.message}",
            )

        parsed_target = urllib.parse.urlsplit(canonical_target)
        scheme = parsed_target.scheme
        robots_url = f"{scheme}://{parsed_target.netloc}/robots.txt"
        cache_key = (scheme, host, port)

        cached_entry = self._cache.get(cache_key)
        if cached_entry is not None:
            return self._evaluate_cached(cached_entry, canonical_target, cached=True)

        entry = await self._fetch_policy(robots_url)
        self._cache[cache_key] = entry
        return self._evaluate_cached(entry, canonical_target, cached=False)

    async def _fetch_policy(self, robots_url: str) -> _CachedRobotsPolicy:
        pinned_ips: dict[tuple[str, int], tuple[str, ...]] = {}
        if self._http_client is not None:
            return await self._fetch_policy_with_client(
                self._http_client,
                robots_url,
                pinned_ips=pinned_ips,
            )

        backend = PinnedNetworkBackend(pinned_ips, inner=self._inner_network_backend)
        transport = _PinnedAsyncTransport(backend)
        async with httpx.AsyncClient(
            transport=transport,
            follow_redirects=False,
            cookies=None,
            timeout=httpx.Timeout(connect=5.0, read=10.0, write=5.0, pool=5.0),
            trust_env=False,
        ) as client:
            return await self._fetch_policy_with_client(
                client,
                robots_url,
                pinned_ips=pinned_ips,
            )

    async def _fetch_policy_with_client(
        self,
        client: httpx.AsyncClient,
        robots_url: str,
        *,
        pinned_ips: dict[tuple[str, int], tuple[str, ...]] | None = None,
    ) -> _CachedRobotsPolicy:
        current_url = robots_url
        hops = 0

        while True:
            try:
                target = resolve_and_validate_url(
                    current_url,
                    resolver=self._dns_resolver,
                    denylist=self._denylist,
                )
            except UrlGuardError as exc:
                return _CachedRobotsPolicy(
                    robots_url=robots_url,
                    parser=None,
                    status_code=None,
                    fixed_allow=False,
                    reason=f"SSRF/policy blocked fetching robots.txt: {exc.message}",
                )

            if pinned_ips is not None:
                pinned_ips[(target.host.casefold(), target.port)] = target.resolved_ips

            await self._rate_limiter.wait_for_slot(target.host)

            client.cookies.clear()
            request = client.build_request(
                "GET",
                target.canonical_url,
                headers={"User-Agent": self._user_agent},
            )
            if "cookie" in request.headers:
                del request.headers["cookie"]

            try:
                response = await client.send(request, stream=True, follow_redirects=False)
            except (
                httpx.HTTPError,
                httpcore.NetworkError,
                httpcore.TimeoutException,
                httpcore.ProtocolError,
                OSError,
                ValueError,
            ) as exc:
                client.cookies.clear()
                return _CachedRobotsPolicy(
                    robots_url=robots_url,
                    parser=None,
                    status_code=None,
                    fixed_allow=False,
                    reason=f"Network error fetching robots.txt ({type(exc).__name__}); disallowing",
                )

            try:
                client.cookies.clear()
                status = response.status_code
                if status in _REDIRECT_STATUS_CODES:
                    location = response.headers.get("location")
                    if not location:
                        return _CachedRobotsPolicy(
                            robots_url=robots_url,
                            parser=None,
                            status_code=status,
                            fixed_allow=False,
                            reason=f"Redirect HTTP {status} missing Location header; disallowing",
                        )
                    hops += 1
                    if hops > self._max_redirects:
                        return _CachedRobotsPolicy(
                            robots_url=robots_url,
                            parser=None,
                            status_code=status,
                            fixed_allow=False,
                            reason="Too many redirects fetching robots.txt; disallowing",
                        )
                    current_url = urllib.parse.urljoin(target.canonical_url, location)
                    continue

                if 200 <= status < 300:
                    chunks: list[bytes] = []
                    total_bytes = 0
                    async for chunk in response.aiter_bytes():
                        remaining = self._max_bytes - total_bytes
                        if remaining <= 0:
                            break
                        if len(chunk) > remaining:
                            chunks.append(chunk[:remaining])
                            total_bytes += remaining
                            break
                        chunks.append(chunk)
                        total_bytes += len(chunk)

                    text = b"".join(chunks).decode("utf-8", errors="replace")
                    parser = urllib.robotparser.RobotFileParser()
                    parser.set_url(robots_url)
                    parser.parse(text.splitlines())
                    return _CachedRobotsPolicy(
                        robots_url=robots_url,
                        parser=parser,
                        status_code=status,
                        fixed_allow=True,
                        reason="parsed robots.txt",
                    )

                if 400 <= status < 500:
                    return _CachedRobotsPolicy(
                        robots_url=robots_url,
                        parser=None,
                        status_code=status,
                        fixed_allow=True,
                        reason=f"robots.txt returned HTTP {status}; RFC 9309 allows",
                    )

                return _CachedRobotsPolicy(
                    robots_url=robots_url,
                    parser=None,
                    status_code=status,
                    fixed_allow=False,
                    reason=f"robots.txt returned HTTP {status}; RFC 9309 disallows",
                )
            except (
                httpx.HTTPError,
                httpcore.NetworkError,
                httpcore.TimeoutException,
                httpcore.ProtocolError,
                OSError,
                ValueError,
            ) as exc:
                return _CachedRobotsPolicy(
                    robots_url=robots_url,
                    parser=None,
                    status_code=None,
                    fixed_allow=False,
                    reason=f"Stream error reading robots.txt ({type(exc).__name__}); disallowing",
                )
            finally:
                await response.aclose()
                client.cookies.clear()
