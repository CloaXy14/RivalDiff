"""Hardened live HTTP fetcher with pre-connect IP pinning, manual redirects, and bot-wall stop."""

from __future__ import annotations

import contextlib
import re
import typing
import urllib.parse
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol

import httpcore
import httpx
from httpcore._backends.base import SOCKET_OPTION

from app.ingest.url_guard import (
    RIVALDIFF_USER_AGENT,
    DenylistConfig,
    DnsResolver,
    HostRateLimiter,
    UrlGuardError,
    ValidatedTarget,
    is_public_ip,
    resolve_and_validate_url,
)

MAX_BODY_BYTES: int = 2_097_152  # 2 MiB
MAX_REDIRECTS: int = 3
DEFAULT_TIMEOUT: httpx.Timeout = httpx.Timeout(connect=5.0, read=10.0, write=5.0, pool=5.0)
ALLOWED_CONTENT_TYPES: frozenset[str] = frozenset({"text/html", "text/plain"})
REDIRECT_STATUS_CODES: frozenset[int] = frozenset({301, 302, 303, 307, 308})
BOT_WALL_STATUS_CODES: frozenset[int] = frozenset({403, 429, 503})

_BLOCKED_STATUS_BODY_MARKERS: tuple[str, ...] = (
    "cf-chl",
    "_cf_chl_opt",
    "cf-browser-verification",
    "just a moment",
    "attention required! | cloudflare",
    "captcha",
    "g-recaptcha",
    "hcaptcha",
    "arkoselabs",
    "datadome",
    "perimeterx",
    "px-captcha",
    "verify you are human",
    "enable javascript and cookies to continue",
)

_HTTP_200_BODY_MARKERS: tuple[str, ...] = (
    "cf-chl",
    "_cf_chl_opt",
    "cf-browser-verification",
    "px-captcha",
    "enable javascript and cookies to continue",
)

_HTTP_200_TITLE_JUST_A_MOMENT_RE = re.compile(r"<title[^>]*>\s*just a moment", re.IGNORECASE)

DEFAULT_REQUEST_HEADERS: dict[str, str] = {
    "User-Agent": RIVALDIFF_USER_AGENT,
    "Accept": "text/html,text/plain;q=0.9",
    "Accept-Language": "en,fr;q=0.8",
}


class _RobotsAllowedDecision(Protocol):
    @property
    def allowed(self) -> bool: ...


class RobotsCheckerProtocol(Protocol):
    """Duck-typed protocol matching RobotsChecker.can_fetch(url)."""

    async def can_fetch(self, url: str) -> bool | _RobotsAllowedDecision: ...


@dataclass(frozen=True)
class FetchResult:
    """Validated and bounded HTTP response returned by LiveFetcher."""

    url: str
    final_url: str
    status_code: int
    content_type: str
    text: str
    raw_bytes: bytes
    headers: dict[str, str]
    redirects: list[str]


class FetchError(RuntimeError):
    """Structured non-retrying failure raised by LiveFetcher."""

    def __init__(
        self,
        code: str,
        url: str,
        message: str,
        *,
        status_code: int | None = None,
    ) -> None:
        self.code = code
        self.url = url
        self.message = message
        self.status_code = status_code
        super().__init__(message)


FetchFailure = FetchError


class PinnedNetworkBackend(httpcore.AsyncNetworkBackend):
    """httpcore backend that dials only pre-validated pinned IP addresses.

    Prevents TTL=0 DNS rebinding between resolve_and_validate_url() and TCP connect().
    """

    def __init__(
        self,
        pinned_ips: dict[tuple[str, int], tuple[str, ...]],
        *,
        inner: httpcore.AsyncNetworkBackend | None = None,
    ) -> None:
        self._pinned_ips = pinned_ips
        self._inner: httpcore.AsyncNetworkBackend = (
            inner if inner is not None else httpcore.AnyIOBackend()
        )

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: typing.Iterable[SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        key = (host.casefold(), port)
        ips = self._pinned_ips.get(key)
        if not ips:
            raise httpcore.ConnectError(f"Refused unvalidated connection to {host}:{port}.")

        for ip_str in ips:
            if not is_public_ip(ip_str):
                raise httpcore.ConnectError(
                    f"Refused connection to non-public pinned IP '{ip_str}' for {host}:{port}."
                )

        last_exc: Exception | None = None
        for ip_str in ips:
            try:
                return await self._inner.connect_tcp(
                    host=ip_str,
                    port=port,
                    timeout=timeout,
                    local_address=local_address,
                    socket_options=socket_options,
                )
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as exc:
                last_exc = exc
        assert last_exc is not None
        raise last_exc

    async def connect_unix_socket(
        self,
        path: str,
        timeout: float | None = None,
        socket_options: typing.Iterable[SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        del path, timeout, socket_options
        raise httpcore.ConnectError("Unix domain sockets are disabled.")

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)


class _PinnedResponseStream(httpx.AsyncByteStream):
    def __init__(self, httpcore_stream: typing.AsyncIterable[bytes]) -> None:
        self._httpcore_stream = httpcore_stream

    async def __aiter__(self) -> AsyncIterator[bytes]:
        try:
            async for chunk in self._httpcore_stream:
                yield chunk
        except httpcore.TimeoutException as exc:
            raise httpx.ReadTimeout(str(exc)) from exc
        except httpcore.NetworkError as exc:
            raise httpx.ReadError(str(exc)) from exc
        except httpcore.ProtocolError as exc:
            raise httpx.RemoteProtocolError(str(exc)) from exc

    async def aclose(self) -> None:
        aclose = getattr(self._httpcore_stream, "aclose", None)
        if callable(aclose):
            await aclose()


class _PinnedAsyncTransport(httpx.AsyncBaseTransport):
    """httpx AsyncBaseTransport backed by httpcore.AsyncConnectionPool with IP pinning."""

    def __init__(self, network_backend: httpcore.AsyncNetworkBackend) -> None:
        ssl_context = httpx.create_ssl_context(verify=True, trust_env=False)
        self._pool = httpcore.AsyncConnectionPool(
            ssl_context=ssl_context,
            max_connections=10,
            max_keepalive_connections=0,
            keepalive_expiry=0.0,
            http1=True,
            http2=False,
            retries=0,
            network_backend=network_backend,
        )

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if not isinstance(request.stream, httpx.AsyncByteStream):
            raise httpx.RequestError("Expected AsyncByteStream request body.", request=request)

        core_req = httpcore.Request(
            method=request.method,
            url=httpcore.URL(
                scheme=request.url.raw_scheme,
                host=request.url.raw_host,
                port=request.url.port,
                target=request.url.raw_path,
            ),
            headers=request.headers.raw,
            content=request.stream,
            extensions=request.extensions,
        )
        try:
            core_resp = await self._pool.handle_async_request(core_req)
        except httpcore.ConnectTimeout as exc:
            raise httpx.ConnectTimeout(str(exc), request=request) from exc
        except httpcore.ReadTimeout as exc:
            raise httpx.ReadTimeout(str(exc), request=request) from exc
        except httpcore.WriteTimeout as exc:
            raise httpx.WriteTimeout(str(exc), request=request) from exc
        except httpcore.PoolTimeout as exc:
            raise httpx.PoolTimeout(str(exc), request=request) from exc
        except httpcore.ConnectError as exc:
            raise httpx.ConnectError(str(exc), request=request) from exc
        except httpcore.NetworkError as exc:
            raise httpx.RequestError(str(exc), request=request) from exc
        except httpcore.ProtocolError as exc:
            raise httpx.RemoteProtocolError(str(exc), request=request) from exc

        assert isinstance(core_resp.stream, typing.AsyncIterable)
        return httpx.Response(
            status_code=core_resp.status,
            headers=core_resp.headers,
            stream=_PinnedResponseStream(core_resp.stream),
            extensions=core_resp.extensions,
        )

    async def aclose(self) -> None:
        await self._pool.aclose()


def _detect_bot_wall(
    status_code: int,
    headers: dict[str, str],
    body_text: str,
) -> bool:
    """Detect unambiguous bot-wall/challenge responses per SPEC.md §3.3."""
    cf_mitigated = headers.get("cf-mitigated", "").strip().lower()
    lowered = body_text.lower()

    if status_code in BOT_WALL_STATUS_CODES:
        if cf_mitigated == "challenge":
            return True
        return any(marker in lowered for marker in _BLOCKED_STATUS_BODY_MARKERS)

    if status_code == 200:
        if cf_mitigated == "challenge":
            return True
        if any(marker in lowered for marker in _HTTP_200_BODY_MARKERS):
            return True
        if _HTTP_200_TITLE_JUST_A_MOMENT_RE.search(body_text):
            return True

    return False


def _parse_media_type(content_type_header: str | None) -> str:
    if not content_type_header:
        return ""
    return content_type_header.split(";", 1)[0].strip().lower()


def _is_robots_allowed(decision: bool | _RobotsAllowedDecision) -> bool:
    if isinstance(decision, bool):
        return decision
    return bool(decision.allowed)


def _map_url_guard_error(exc: UrlGuardError, fallback_url: str) -> FetchError:
    if exc.code in {"SSRF_BLOCKED", "DENYLIST_BLOCKED"}:
        return FetchError("SSRF_BLOCKED", fallback_url, exc.message)
    return FetchError("SSRF_BLOCKED", fallback_url, exc.message)


class LiveFetcher:
    """Fetches public web pages with SSRF re-validation, IP pinning, and bot-wall stop."""

    def __init__(
        self,
        *,
        http_client: httpx.AsyncClient | None = None,
        dns_resolver: DnsResolver | None = None,
        denylist: DenylistConfig | None = None,
        rate_limiter: HostRateLimiter | None = None,
        robots_checker: RobotsCheckerProtocol | None = None,
        max_bytes: int = MAX_BODY_BYTES,
        max_redirects: int = MAX_REDIRECTS,
        clock: Callable[[], float] | None = None,
        sleep_fn: Callable[[float], Awaitable[None]] | None = None,
        inner_network_backend: httpcore.AsyncNetworkBackend | None = None,
    ) -> None:
        self._http_client = http_client
        self._dns_resolver = dns_resolver
        self._denylist = denylist
        self._rate_limiter = (
            rate_limiter
            if rate_limiter is not None
            else HostRateLimiter(min_interval_s=1.0, clock=clock, sleep_fn=sleep_fn)
        )
        self._robots_checker = robots_checker
        self._max_bytes = max_bytes
        self._max_redirects = max_redirects
        self._inner_network_backend = inner_network_backend
        self._fetched_canonical_urls: set[str] = set()

    @property
    def rate_limiter(self) -> HostRateLimiter:
        """Per-host rate limiter shared with this fetcher."""
        return self._rate_limiter

    @property
    def fetched_urls(self) -> frozenset[str]:
        """Canonical URLs already requested via GET during this run."""
        return frozenset(self._fetched_canonical_urls)

    async def __aenter__(self) -> LiveFetcher:
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        """Close resources if any (no-op for injected external clients)."""
        return None

    async def _check_robots(self, canonical_url: str) -> None:
        if self._robots_checker is None:
            return
        decision = await self._robots_checker.can_fetch(canonical_url)
        if not _is_robots_allowed(decision):
            raise FetchError(
                "ROBOTS_DISALLOWED",
                canonical_url,
                "This site's robots.txt does not allow automated access to this page. "
                "You can paste the page text instead.",
            )

    def _validate_target(self, url: str) -> ValidatedTarget:
        try:
            return resolve_and_validate_url(
                url,
                resolver=self._dns_resolver,
                denylist=self._denylist,
            )
        except UrlGuardError as exc:
            raise _map_url_guard_error(exc, url) from exc

    async def fetch(self, url: str) -> FetchResult:
        """Fetch a URL once with SSRF pinning, manual redirects, and strict byte/type/bot caps."""
        initial_target = self._validate_target(url)
        if initial_target.canonical_url in self._fetched_canonical_urls:
            raise FetchError(
                "DUPLICATE_FETCH",
                initial_target.canonical_url,
                f"Duplicate GET blocked for '{initial_target.canonical_url}' (1 GET per URL/run).",
            )

        await self._check_robots(initial_target.canonical_url)

        self._fetched_canonical_urls.add(initial_target.canonical_url)
        pinned_ips: dict[tuple[str, int], tuple[str, ...]] = {}

        if self._http_client is not None:
            return await self._fetch_with_client(
                self._http_client,
                initial_target,
                pinned_ips=pinned_ips,
            )

        backend = PinnedNetworkBackend(pinned_ips, inner=self._inner_network_backend)
        transport = _PinnedAsyncTransport(backend)
        async with httpx.AsyncClient(
            transport=transport,
            follow_redirects=False,
            cookies=None,
            timeout=DEFAULT_TIMEOUT,
            trust_env=False,
        ) as live_client:
            return await self._fetch_with_client(
                live_client,
                initial_target,
                pinned_ips=pinned_ips,
            )

    async def _fetch_with_client(
        self,
        client: httpx.AsyncClient,
        initial_target: ValidatedTarget,
        *,
        pinned_ips: dict[tuple[str, int], tuple[str, ...]],
    ) -> FetchResult:
        current_target = initial_target
        redirects: list[str] = []
        visited_in_chain: set[str] = {initial_target.canonical_url}
        hop_count = 0

        while True:
            pinned_ips[(current_target.host.casefold(), current_target.port)] = (
                current_target.resolved_ips
            )
            await self._rate_limiter.wait_for_slot(current_target.host)

            client.cookies.clear()
            request = client.build_request(
                "GET",
                current_target.canonical_url,
                headers=DEFAULT_REQUEST_HEADERS,
            )
            if "cookie" in request.headers:
                del request.headers["cookie"]

            try:
                response = await client.send(request, stream=True, follow_redirects=False)
            except (
                httpx.HTTPError,
                httpcore.TimeoutException,
                httpcore.NetworkError,
                httpcore.ProtocolError,
                OSError,
            ) as exc:
                client.cookies.clear()
                raise FetchError(
                    "FETCH_ERROR",
                    current_target.canonical_url,
                    f"Request failed for '{current_target.canonical_url}': {exc}",
                ) from exc

            try:
                client.cookies.clear()
                headers = {k.lower(): v for k, v in response.headers.items()}
                status_code = response.status_code

                if status_code in REDIRECT_STATUS_CODES:
                    location = response.headers.get("location", "").strip()
                    if not location:
                        raise FetchError(
                            "FETCH_ERROR",
                            current_target.canonical_url,
                            f"Redirect ({status_code}) missing Location header.",
                            status_code=status_code,
                        )
                    hop_count += 1
                    if hop_count > self._max_redirects:
                        raise FetchError(
                            "TOO_MANY_REDIRECTS",
                            current_target.canonical_url,
                            f"Exceeded maximum of {self._max_redirects} redirects.",
                            status_code=status_code,
                        )

                    next_raw_url = urllib.parse.urljoin(current_target.canonical_url, location)
                    next_target = self._validate_target(next_raw_url)
                    if next_target.canonical_url in visited_in_chain:
                        raise FetchError(
                            "TOO_MANY_REDIRECTS",
                            next_target.canonical_url,
                            f"Redirect loop detected at '{next_target.canonical_url}'.",
                            status_code=status_code,
                        )
                    await self._check_robots(next_target.canonical_url)
                    visited_in_chain.add(next_target.canonical_url)
                    redirects.append(next_target.canonical_url)
                    current_target = next_target
                    continue

                if status_code in BOT_WALL_STATUS_CODES and (
                    headers.get("cf-mitigated", "").strip().lower() == "challenge"
                ):
                    raise FetchError(
                        "BOT_WALL",
                        current_target.canonical_url,
                        "This site blocks automated access. Paste the page text instead.",
                        status_code=status_code,
                    )

                raw_content_length = headers.get("content-length")
                if raw_content_length is not None:
                    with contextlib.suppress(ValueError):
                        if int(raw_content_length.strip()) > self._max_bytes:
                            raise FetchError(
                                "BODY_TOO_LARGE",
                                current_target.canonical_url,
                                f"Response Content-Length exceeds {self._max_bytes} bytes limit.",
                                status_code=status_code,
                            )

                media_type = _parse_media_type(headers.get("content-type"))
                if (
                    status_code not in BOT_WALL_STATUS_CODES
                    and media_type not in ALLOWED_CONTENT_TYPES
                ):
                    raise FetchError(
                        "UNSUPPORTED_CONTENT_TYPE",
                        current_target.canonical_url,
                        f"Unsupported Content-Type '{media_type or 'missing'}'; "
                        "only text/html and text/plain are allowed.",
                        status_code=status_code,
                    )
                if status_code in BOT_WALL_STATUS_CODES and media_type not in (
                    ALLOWED_CONTENT_TYPES | {""}
                ):
                    raise FetchError(
                        "UNSUPPORTED_CONTENT_TYPE",
                        current_target.canonical_url,
                        f"Unsupported Content-Type '{media_type}'; "
                        "only text/html and text/plain are allowed.",
                        status_code=status_code,
                    )

                raw_bytes = await self._read_capped_body(
                    response,
                    url=current_target.canonical_url,
                    status_code=status_code,
                )
                encoding = response.encoding or "utf-8"
                try:
                    text = raw_bytes.decode(encoding, errors="replace")
                except LookupError:
                    text = raw_bytes.decode("utf-8", errors="replace")

                if _detect_bot_wall(status_code, headers, text):
                    raise FetchError(
                        "BOT_WALL",
                        current_target.canonical_url,
                        "This site blocks automated access. Paste the page text instead.",
                        status_code=status_code,
                    )

                if status_code in BOT_WALL_STATUS_CODES and media_type not in ALLOWED_CONTENT_TYPES:
                    raise FetchError(
                        "UNSUPPORTED_CONTENT_TYPE",
                        current_target.canonical_url,
                        f"Unsupported Content-Type '{media_type or 'missing'}'; "
                        "only text/html and text/plain are allowed.",
                        status_code=status_code,
                    )

                if not (200 <= status_code < 300):
                    raise FetchError(
                        "FETCH_ERROR",
                        current_target.canonical_url,
                        f"HTTP {status_code} returned for '{current_target.canonical_url}'.",
                        status_code=status_code,
                    )

                return FetchResult(
                    url=initial_target.canonical_url,
                    final_url=current_target.canonical_url,
                    status_code=status_code,
                    content_type=media_type,
                    text=text,
                    raw_bytes=raw_bytes,
                    headers=headers,
                    redirects=redirects,
                )
            except (
                httpx.HTTPError,
                httpcore.TimeoutException,
                httpcore.NetworkError,
                httpcore.ProtocolError,
                OSError,
            ) as exc:
                raise FetchError(
                    "FETCH_ERROR",
                    current_target.canonical_url,
                    f"Stream error while reading '{current_target.canonical_url}': {exc}",
                ) from exc
            finally:
                await response.aclose()
                client.cookies.clear()

    async def _read_capped_body(
        self,
        response: httpx.Response,
        *,
        url: str,
        status_code: int,
    ) -> bytes:
        chunks: list[bytes] = []
        total_bytes = 0
        async for chunk in response.aiter_bytes():
            total_bytes += len(chunk)
            if total_bytes > self._max_bytes:
                raise FetchError(
                    "BODY_TOO_LARGE",
                    url,
                    f"Response body exceeded {self._max_bytes} bytes limit.",
                    status_code=status_code,
                )
            chunks.append(chunk)
        return b"".join(chunks)
