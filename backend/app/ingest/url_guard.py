"""SSRF protection, URL canonicalization, denylist enforcement, and per-host rate limiting."""

from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
import time
import urllib.parse
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

RIVALDIFF_USER_AGENT = "RivalDiffBot/1.0 (+https://github.com/rivaldiff/rivaldiff#crawling-policy)"

DEFAULT_DENYLIST_PATH = Path(__file__).resolve().parents[1] / "config" / "denylist.yaml"

ALLOWED_SCHEMES: frozenset[str] = frozenset({"http", "https"})
ALLOWED_PORTS: frozenset[int] = frozenset({80, 443})
DEFAULT_PORTS: dict[str, int] = {"http": 80, "https": 443}

DENYLIST_BLOCK_MESSAGE = "RivalDiff only analyzes company product/pricing/changelog pages."

_BUILTIN_DENYLIST_DATA: dict[str, Any] = {
    "blocked_domains": [
        "linkedin.com",
        "facebook.com",
        "instagram.com",
        "x.com",
        "twitter.com",
        "tiktok.com",
        "threads.net",
        "reddit.com",
        "youtube.com",
        "pagesjaunes.fr",
    ],
    "blocked_domain_path_prefixes": {
        "crunchbase.com": ["/person"],
        "societe.com": ["/dirigeants"],
        "pappers.fr": ["/dirigeant"],
    },
    "blocked_domain_path_regexes": {
        "github.com": [
            r"^/(?!features(?:/|$)|pricing(?:/|$)|enterprise(?:/|$)|solutions(?:/|$)"
            r"|security(?:/|$)|about(?:/|$)|customers(?:/|$)|sponsors(?:/|$)|orgs(?:/|$))"
            r"[^/]+/?$",
        ],
    },
    "blocked_path_prefixes": [
        "/team",
        "/about/team",
        "/people",
        "/careers",
        "/jobs",
        "/author/",
        "/blog/author",
        "/profile",
        "/users/",
        "/u/",
        "/members",
    ],
}

_BLOCKED_IPV4_NETWORKS: tuple[ipaddress.IPv4Network, ...] = (
    ipaddress.IPv4Network("0.0.0.0/8"),
    ipaddress.IPv4Network("10.0.0.0/8"),
    ipaddress.IPv4Network("100.64.0.0/10"),  # CGNAT (RFC 6598)
    ipaddress.IPv4Network("127.0.0.0/8"),  # Loopback
    ipaddress.IPv4Network("169.254.0.0/16"),  # Link-local / Cloud metadata
    ipaddress.IPv4Network("172.16.0.0/12"),
    ipaddress.IPv4Network("192.0.0.0/24"),
    ipaddress.IPv4Network("192.0.2.0/24"),
    ipaddress.IPv4Network("192.168.0.0/16"),
    ipaddress.IPv4Network("198.18.0.0/15"),
    ipaddress.IPv4Network("198.51.100.0/24"),
    ipaddress.IPv4Network("203.0.113.0/24"),
    ipaddress.IPv4Network("224.0.0.0/4"),  # Multicast
    ipaddress.IPv4Network("240.0.0.0/4"),  # Reserved
)

_BLOCKED_IPV6_NETWORKS: tuple[ipaddress.IPv6Network, ...] = (
    ipaddress.IPv6Network("::/128"),  # Unspecified
    ipaddress.IPv6Network("::1/128"),  # Loopback
    ipaddress.IPv6Network("64:ff9b::/96"),  # NAT64 well-known prefix
    ipaddress.IPv6Network("64:ff9b:1::/48"),  # NAT64 local-use
    ipaddress.IPv6Network("100::/64"),  # Discard-only
    ipaddress.IPv6Network("2001:db8::/32"),  # Documentation
    ipaddress.IPv6Network("fc00::/7"),  # Unique local
    ipaddress.IPv6Network("fe80::/10"),  # Link-local
    ipaddress.IPv6Network("ff00::/8"),  # Multicast
)

_LOCAL_HOSTNAMES: frozenset[str] = frozenset({"localhost", "localdomain", "localhost.localdomain"})
_LOCAL_SUFFIXES: tuple[str, ...] = (".localhost", ".local", ".internal", ".localhost.localdomain")
_NUMERIC_IPV4_LABEL_RE = re.compile(r"^(?:0x[0-9a-f]+|0[0-7]*|[0-9]+)$", re.IGNORECASE)
_CONTROL_OR_SPACE_RE = re.compile(r"[\x00-\x1f\x7f\s]")

DnsResolver = Callable[[str, int], list[str]]


class UrlGuardError(ValueError):
    """Raised when a URL fails syntax, SSRF, DNS, or denylist validation."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


@dataclass(frozen=True)
class DenylistConfig:
    """Compiled domain and path denylist policy."""

    blocked_domains: tuple[str, ...] = ()
    blocked_domain_path_prefixes: dict[str, tuple[str, ...]] = field(default_factory=dict)
    blocked_domain_path_regexes: dict[str, tuple[re.Pattern[str], ...]] = field(
        default_factory=dict
    )
    blocked_path_prefixes: tuple[str, ...] = ()


@dataclass(frozen=True)
class ValidatedTarget:
    """Validated URL target with resolved public IP addresses."""

    canonical_url: str
    scheme: str
    host: str
    port: int
    resolved_ips: tuple[str, ...]


def _compile_denylist(raw: dict[str, Any]) -> DenylistConfig:
    domains = tuple(
        str(d).strip().lower().lstrip(".") for d in raw.get("blocked_domains", []) if str(d).strip()
    )

    domain_path_prefixes: dict[str, tuple[str, ...]] = {}
    raw_dpp = raw.get("blocked_domain_path_prefixes") or {}
    if isinstance(raw_dpp, dict):
        for domain, prefixes in raw_dpp.items():
            clean_domain = str(domain).strip().lower().lstrip(".")
            if clean_domain and isinstance(prefixes, list):
                domain_path_prefixes[clean_domain] = tuple(
                    str(p).strip().lower() for p in prefixes if str(p).strip()
                )

    domain_path_regexes: dict[str, tuple[re.Pattern[str], ...]] = {}
    raw_dpr = raw.get("blocked_domain_path_regexes") or {}
    if isinstance(raw_dpr, dict):
        for domain, patterns in raw_dpr.items():
            clean_domain = str(domain).strip().lower().lstrip(".")
            if clean_domain and isinstance(patterns, list):
                domain_path_regexes[clean_domain] = tuple(
                    re.compile(str(pat), re.IGNORECASE) for pat in patterns if str(pat).strip()
                )

    path_prefixes = tuple(
        str(p).strip().lower() for p in raw.get("blocked_path_prefixes", []) if str(p).strip()
    )

    return DenylistConfig(
        blocked_domains=domains,
        blocked_domain_path_prefixes=domain_path_prefixes,
        blocked_domain_path_regexes=domain_path_regexes,
        blocked_path_prefixes=path_prefixes,
    )


@lru_cache(maxsize=8)
def _load_denylist_cached(resolved_path: str, mtime_ns: int) -> DenylistConfig:
    del mtime_ns  # Cache-busting key only.
    raw = yaml.safe_load(Path(resolved_path).read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        return _compile_denylist({})
    return _compile_denylist(raw)


_DEFAULT_BUILTIN_DENYLIST = _compile_denylist(_BUILTIN_DENYLIST_DATA)


def load_denylist(path: Path | None = None) -> DenylistConfig:
    """Load denylist config from YAML when present, falling back to built-in defaults."""
    if path is not None:
        target = path.resolve()
        stat = target.stat()
        return _load_denylist_cached(str(target), stat.st_mtime_ns)

    default_target = DEFAULT_DENYLIST_PATH.resolve()
    if default_target.is_file():
        stat = default_target.stat()
        return _load_denylist_cached(str(default_target), stat.st_mtime_ns)
    return _DEFAULT_BUILTIN_DENYLIST


def _is_ipv6_literal(host: str) -> bool:
    if ":" not in host:
        return False
    try:
        ipaddress.IPv6Address(host)
    except ValueError:
        return False
    return True


def _normalize_hostname(raw_host: str) -> str:
    """Normalize a hostname via IDNA (or validate an IPv6 literal) and strip trailing dots."""
    host = raw_host.strip()
    if not host:
        raise UrlGuardError("INVALID_URL", "URL hostname is empty.")
    if _is_ipv6_literal(host):
        return str(ipaddress.IPv6Address(host))

    stripped = host.rstrip(".")
    if not stripped:
        raise UrlGuardError("INVALID_URL", "URL hostname is empty.")
    try:
        ascii_host = stripped.encode("idna").decode("ascii").lower()
    except UnicodeError as exc:
        raise UrlGuardError("INVALID_URL", f"Invalid hostname encoding: {raw_host}") from exc
    if not ascii_host or _CONTROL_OR_SPACE_RE.search(ascii_host):
        raise UrlGuardError("INVALID_URL", "URL hostname contains invalid characters.")
    return ascii_host


def _split_and_check_basic(
    url: str,
    *,
    require_allowed_scheme: bool = False,
) -> tuple[urllib.parse.SplitResult, str, str, int]:
    if not isinstance(url, str):
        raise UrlGuardError("INVALID_URL", "URL must be a string.")
    stripped = url.strip()
    if not stripped:
        raise UrlGuardError("INVALID_URL", "URL is empty.")
    if _CONTROL_OR_SPACE_RE.search(stripped):
        raise UrlGuardError("INVALID_URL", "URL contains whitespace or control characters.")

    parsed = urllib.parse.urlsplit(stripped)
    scheme = parsed.scheme.lower()
    if not scheme:
        raise UrlGuardError("INVALID_URL", "URL is missing a scheme.")
    if require_allowed_scheme and scheme not in ALLOWED_SCHEMES:
        raise UrlGuardError("SSRF_BLOCKED", f"URL scheme '{scheme}' is not allowed.")
    if not parsed.netloc:
        raise UrlGuardError("INVALID_URL", "URL is missing a host.")
    if "\\" in parsed.netloc:
        raise UrlGuardError("SSRF_BLOCKED", "URL netloc contains forbidden backslash.")

    try:
        port = parsed.port
    except ValueError as exc:
        raise UrlGuardError("INVALID_URL", f"Invalid port in URL: {exc}") from exc

    raw_host = parsed.hostname
    if raw_host is None or not raw_host.strip():
        raise UrlGuardError("INVALID_URL", "URL is missing a valid hostname.")

    effective_port = port if port is not None else DEFAULT_PORTS.get(scheme, -1)
    return parsed, scheme, raw_host, effective_port


def canonicalize_url(url: str) -> str:
    """Canonicalize an HTTP(S) URL for deduplication, baseline hashing, and fetch tracking."""
    parsed, scheme, raw_host, port = _split_and_check_basic(url)
    host = _normalize_hostname(raw_host)

    host_part = f"[{host}]" if ":" in host else host
    default_port = DEFAULT_PORTS.get(scheme)
    port_part = "" if default_port is not None and port == default_port or port < 0 else f":{port}"

    userinfo_part = ""
    if parsed.username is not None:
        userinfo_part = urllib.parse.quote(parsed.username, safe="")
        if parsed.password is not None:
            userinfo_part += f":{urllib.parse.quote(parsed.password, safe='')}"
        userinfo_part += "@"
    elif "@" in parsed.netloc:
        userinfo_part = parsed.netloc.rsplit("@", 1)[0] + "@"

    netloc = f"{userinfo_part}{host_part}{port_part}"
    path = parsed.path if parsed.path else "/"
    return urllib.parse.urlunsplit((scheme, netloc, path, parsed.query, ""))


def is_public_ip(ip_str: str) -> bool:
    """Return True iff ip_str is a globally routable public IP address."""
    if not ip_str or "%" in ip_str:
        return False
    try:
        ip = ipaddress.ip_address(ip_str.strip())
    except ValueError:
        return False

    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return is_public_ip(str(ip.ipv4_mapped))
        if ip.sixtofour is not None and not is_public_ip(str(ip.sixtofour)):
            return False
        if ip.teredo is not None:
            server_ip, client_ip = ip.teredo
            if not is_public_ip(str(server_ip)) or not is_public_ip(str(client_ip)):
                return False
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
            or not ip.is_global
        ):
            return False
        return not any(ip in net for net in _BLOCKED_IPV6_NETWORKS)

    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or not ip.is_global
    ):
        return False
    return not any(ip in net for net in _BLOCKED_IPV4_NETWORKS)


def _is_obfuscated_ipv4(host: str) -> bool:
    """Detect decimal/hex/octal/shorthand IPv4 hostnames that bypass naive IPv4 parsing."""
    labels = host.split(".")
    if not (1 <= len(labels) <= 4):
        return False
    if not all(_NUMERIC_IPV4_LABEL_RE.match(label) for label in labels):
        return False
    try:
        ipaddress.IPv4Address(host)
    except ValueError:
        return True
    return False


def _domain_matches(host: str, domain: str) -> bool:
    return host == domain or host.endswith(f".{domain}")


def _path_prefix_matches(path: str, prefix: str) -> bool:
    """Match denylisted paths on segment boundaries (so /team never blocks /teams)."""
    norm_path = path.lower()
    norm_prefix = prefix.lower()
    if norm_prefix.endswith("/"):
        bare = norm_prefix.rstrip("/")
        return norm_path == bare or norm_path.startswith(norm_prefix)
    return norm_path == norm_prefix or norm_path.startswith(f"{norm_prefix}/")


def _normalize_path_for_denylist(raw_path: str) -> str:
    """Decode percent-escapes, collapse slashes, and resolve RFC 3986 dot-segments."""
    decoded = urllib.parse.unquote(raw_path or "/")
    collapsed = re.sub(r"/{2,}", "/", decoded) or "/"
    if not collapsed.startswith("/"):
        collapsed = f"/{collapsed}"
    trailing_slash = (
        collapsed.endswith("/") or collapsed.endswith("/.") or collapsed.endswith("/..")
    )

    segments: list[str] = []
    for segment in collapsed.split("/"):
        if segment in ("", "."):
            continue
        if segment == "..":
            if segments:
                segments.pop()
        else:
            segments.append(segment)

    if not segments:
        return "/"
    normalized = "/" + "/".join(segments)
    return f"{normalized}/" if trailing_slash else normalized


def _check_denylist(host: str, raw_path: str, denylist: DenylistConfig) -> None:
    for domain in denylist.blocked_domains:
        if _domain_matches(host, domain):
            raise UrlGuardError("DENYLIST_BLOCKED", DENYLIST_BLOCK_MESSAGE)

    normalized_path = _normalize_path_for_denylist(raw_path)

    for domain, prefixes in denylist.blocked_domain_path_prefixes.items():
        if _domain_matches(host, domain):
            for prefix in prefixes:
                if _path_prefix_matches(normalized_path, prefix):
                    raise UrlGuardError("DENYLIST_BLOCKED", DENYLIST_BLOCK_MESSAGE)

    for domain, patterns in denylist.blocked_domain_path_regexes.items():
        if _domain_matches(host, domain):
            for pattern in patterns:
                if pattern.search(normalized_path):
                    raise UrlGuardError("DENYLIST_BLOCKED", DENYLIST_BLOCK_MESSAGE)

    for prefix in denylist.blocked_path_prefixes:
        if _path_prefix_matches(normalized_path, prefix):
            raise UrlGuardError("DENYLIST_BLOCKED", DENYLIST_BLOCK_MESSAGE)


def validate_url_static(
    url: str,
    *,
    denylist: DenylistConfig | None = None,
) -> tuple[str, str, int]:
    """Synchronously validate URL syntax, scheme, port, host, literal IP, and denylist.

    Returns (canonical_url, normalized_host, port).
    """
    parsed, scheme, raw_host, port = _split_and_check_basic(url, require_allowed_scheme=True)

    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise UrlGuardError("SSRF_BLOCKED", "URLs containing userinfo (user@host) are not allowed.")
    if port not in ALLOWED_PORTS:
        raise UrlGuardError(
            "SSRF_BLOCKED",
            f"Port {port} is not allowed; only 80 and 443 are valid.",
        )

    host = _normalize_hostname(raw_host)

    if host in _LOCAL_HOSTNAMES or any(host.endswith(suffix) for suffix in _LOCAL_SUFFIXES):
        raise UrlGuardError("SSRF_BLOCKED", f"Local or internal host '{host}' is not allowed.")

    if _is_obfuscated_ipv4(host):
        raise UrlGuardError("SSRF_BLOCKED", f"Obfuscated IPv4 hostname '{host}' is not allowed.")

    if _is_ipv6_literal(host):
        if not is_public_ip(host):
            raise UrlGuardError("SSRF_BLOCKED", f"Non-public IP address '{host}' is not allowed.")
    else:
        try:
            ipaddress.IPv4Address(host)
        except ValueError:
            if "." not in host:
                raise UrlGuardError(
                    "SSRF_BLOCKED",
                    f"Single-label hostname '{host}' is not allowed.",
                ) from None
        else:
            if not is_public_ip(host):
                raise UrlGuardError(
                    "SSRF_BLOCKED",
                    f"Non-public IP address '{host}' is not allowed.",
                )

    active_denylist = denylist if denylist is not None else load_denylist()
    _check_denylist(host, parsed.path, active_denylist)

    canonical = canonicalize_url(url)
    return canonical, host, port


def default_dns_resolver(host: str, port: int) -> list[str]:
    """Resolve both IPv4 and IPv6 TCP addresses via socket.getaddrinfo."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise UrlGuardError("INVALID_URL", f"DNS resolution failed for '{host}': {exc}") from exc

    ips: list[str] = []
    seen: set[str] = set()
    for _family, _type, _proto, _canonname, sockaddr in infos:
        ip_str = str(sockaddr[0])
        if ip_str not in seen:
            seen.add(ip_str)
            ips.append(ip_str)
    return ips


def _is_ip_literal(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def resolve_and_validate_url(
    url: str,
    *,
    resolver: DnsResolver | None = None,
    denylist: DenylistConfig | None = None,
) -> ValidatedTarget:
    """Run static URL checks, resolve DNS, and enforce that every resolved IP is public."""
    canonical, host, port = validate_url_static(url, denylist=denylist)
    scheme = urllib.parse.urlsplit(canonical).scheme

    if resolver is None and _is_ip_literal(host):
        resolved_ips = [host]
    else:
        resolve_fn = resolver if resolver is not None else default_dns_resolver
        resolved_ips = resolve_fn(host, port)

    if not resolved_ips:
        raise UrlGuardError("SSRF_BLOCKED", f"DNS returned no IP addresses for '{host}'.")

    for ip_str in resolved_ips:
        if not is_public_ip(ip_str):
            raise UrlGuardError(
                "SSRF_BLOCKED",
                f"Hostname '{host}' resolved to non-public IP '{ip_str}'.",
            )

    return ValidatedTarget(
        canonical_url=canonical,
        scheme=scheme,
        host=host,
        port=port,
        resolved_ips=tuple(resolved_ips),
    )


class HostRateLimiter:
    """Async per-host rate limiter enforcing >= min_interval_s spacing between requests."""

    def __init__(
        self,
        min_interval_s: float = 1.0,
        *,
        clock: Callable[[], float] | None = None,
        sleep_fn: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        if min_interval_s < 0:
            raise ValueError("min_interval_s must be non-negative.")
        self._min_interval_s = min_interval_s
        self._clock: Callable[[], float] = clock if clock is not None else time.monotonic
        self._sleep_fn: Callable[[float], Awaitable[None]] = (
            sleep_fn if sleep_fn is not None else asyncio.sleep
        )
        self._locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._last_request_at: dict[str, float] = {}

    @property
    def min_interval_s(self) -> float:
        """Minimum interval in seconds enforced between requests to the same host."""
        return self._min_interval_s

    async def wait_for_slot(self, host: str) -> None:
        """Wait until at least min_interval_s has elapsed since the previous request to host."""
        host_key = host.strip().lower()
        lock = self._locks[host_key]
        async with lock:
            last = self._last_request_at.get(host_key)
            if last is not None and self._min_interval_s > 0:
                elapsed = self._clock() - last
                remaining = self._min_interval_s - elapsed
                if remaining > 0:
                    await self._sleep_fn(remaining)
            self._last_request_at[host_key] = self._clock()
