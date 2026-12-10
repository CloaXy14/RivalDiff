"""Unit tests for SSRF protection, URL canonicalization, denylist matching, and IP pinning."""

from __future__ import annotations

import ssl
from pathlib import Path

import httpcore
import httpx
import pytest
import respx

from app.ingest.fetcher import FetchError, LiveFetcher, PinnedNetworkBackend
from app.ingest.url_guard import (
    HostRateLimiter,
    UrlGuardError,
    canonicalize_url,
    is_public_ip,
    load_denylist,
    resolve_and_validate_url,
    validate_url_static,
)


def _public_dns(host: str, port: int) -> list[str]:
    del host, port
    return ["93.184.216.34"]


class TestCanonicalizeUrl:
    def test_normalizes_scheme_host_port_path_and_fragment(self) -> None:
        assert canonicalize_url("  HTTPS://Acme.EXAMPLE.:443#pricing  ") == "https://acme.example/"
        assert (
            canonicalize_url("http://ACME.example:80/Pricing?plan=pro#top")
            == "http://acme.example/Pricing?plan=pro"
        )
        assert canonicalize_url("https://acme.example:8443/api") == "https://acme.example:8443/api"

    def test_idna_and_ipv6_canonicalization(self) -> None:
        assert canonicalize_url("https://MÜNCHEN.DE./Preise") == "https://xn--mnchen-3ya.de/Preise"
        assert (
            canonicalize_url("https://[2606:4700:4700::1111]:443")
            == "https://[2606:4700:4700::1111]/"
        )


class TestIsPublicIp:
    @pytest.mark.parametrize(
        "ip_str",
        [
            "8.8.8.8",
            "1.1.1.1",
            "93.184.216.34",
            "2606:4700:4700::1111",
            "2001:4860:4860::8888",
        ],
    )
    def test_allows_public_ips(self, ip_str: str) -> None:
        assert is_public_ip(ip_str) is True

    @pytest.mark.parametrize(
        "ip_str",
        [
            "127.0.0.1",
            "127.255.255.254",
            "10.0.0.1",
            "172.16.0.1",
            "172.31.255.254",
            "192.168.1.1",
            "169.254.169.254",  # AWS/GCP/Azure metadata
            "169.254.0.1",  # Link-local
            "100.64.0.1",  # CGNAT RFC 6598
            "100.127.255.254",  # CGNAT upper bound
            "0.0.0.0",
            "224.0.0.1",  # Multicast
            "240.0.0.1",  # Reserved
            "192.0.2.1",  # TEST-NET-1
            "::1",
            "::",
            "fc00::1",
            "fd12:3456::1",
            "fe80::1",
            "fe80::1%eth0",
            "ff02::1",
            "::ffff:127.0.0.1",  # IPv4-mapped loopback
            "::ffff:169.254.169.254",  # IPv4-mapped metadata
            "::ffff:10.0.0.1",  # IPv4-mapped private
            "::ffff:100.64.0.1",  # IPv4-mapped CGNAT
            "2002:7f00:0001::",  # 6to4 loopback
            "2002:a9fe:a9fe::",  # 6to4 metadata
            "2001:0000:7f00:0001::",  # Teredo with loopback server IPv4
            "64:ff9b::127.0.0.1",  # NAT64
            "",
            "not-an-ip",
        ],
    )
    def test_blocks_non_public_ips(self, ip_str: str) -> None:
        assert is_public_ip(ip_str) is False


class TestValidateUrlStatic:
    @pytest.mark.parametrize(
        "url",
        [
            "ftp://acme.example/pricing",
            "file:///etc/passwd",
            "gopher://acme.example:80/1",
            "javascript:alert(1)",
            "https://acme.example:8443/pricing",
            "http://acme.example:8080/pricing",
            "http://acme.example:22/",
            "https://user:pass@acme.example/pricing",
            "https://user@acme.example/pricing",
            "https://acme.example@127.0.0.1/pricing",
            "http://localhost/pricing",
            "https://api.localhost/pricing",
            "http://printer.local/pricing",
            "http://metadata.google.internal/computeMetadata/v1/",
            "http://intranet/pricing",
            "http://127.0.0.1/pricing",
            "http://169.254.169.254/latest/meta-data/",
            "http://100.64.0.1/admin",
            "http://[::1]/",
            "http://[::ffff:127.0.0.1]/",
            "http://[::ffff:169.254.169.254]/",
            "http://2130706433/",  # Decimal loopback
            "http://0x7f000001/",  # Hex loopback
            "http://0177.0.0.1/",  # Octal loopback
            "http://127.1/",  # Shorthand IPv4
            "http://0x7f.0.0.1/",  # Mixed hex IPv4
        ],
    )
    def test_blocks_ssrf_and_invalid_urls(self, url: str) -> None:
        with pytest.raises(UrlGuardError) as exc_info:
            validate_url_static(url)
        assert exc_info.value.code == "SSRF_BLOCKED"

    @pytest.mark.parametrize(
        "url",
        [
            "https://linkedin.com/company/acme",
            "https://www.linkedin.com/in/founder",
            "https://facebook.com/acme",
            "https://x.com/acme",
            "https://twitter.com/acme",
            "https://youtube.com/@acme",
            "https://crunchbase.com/person/jane-doe",
            "https://societe.com/dirigeants/acme",
            "https://pappers.fr/dirigeant/jane",
            "https://github.com/torvalds",
            "https://acme.example/team",
            "https://acme.example/team/",
            "https://acme.example/team/leadership",
            "https://acme.example/about/team",
            "https://acme.example/people",
            "https://acme.example/careers",
            "https://acme.example/jobs/backend",
            "https://acme.example/author/alice",
            "https://acme.example/author",
            "https://acme.example/blog/author/alice",
            "https://acme.example/profile",
            "https://acme.example/users/42",
            "https://acme.example/u/alice",
            "https://acme.example/members",
            "https://acme.example/%74eam",
            "https://acme.example/./team",
            "https://acme.example/pricing/../team",
            "https://acme.example/pricing/../team/alice",
            "https://acme.example/%2e%2e/team",
            "https://crunchbase.com/org/../person/alice",
            "https://github.com/features/../alice",
        ],
    )
    def test_blocks_denylist_domains_and_paths(self, url: str) -> None:
        with pytest.raises(UrlGuardError) as exc_info:
            validate_url_static(url)
        assert exc_info.value.code == "DENYLIST_BLOCKED"

    @pytest.mark.parametrize(
        "url",
        [
            "https://acme.example/pricing",
            "https://acme.example/teams",
            "https://acme.example/./teams",
            "https://acme.example/team/../teams",
            "https://acme.example/team-plan",
            "https://acme.example/membership",
            "https://acme.example/authors",
            "https://acme.example/profiling",
            "https://github.com/features",
            "https://github.com/pricing",
            "https://github.com/orgs/acme",
            "https://github.com/acme/rivaldiff",
            "https://crunchbase.com/organization/acme",
        ],
    )
    def test_allows_segment_boundary_and_company_pages(self, url: str) -> None:
        canonical, host, port = validate_url_static(url)
        assert canonical.startswith("https://")
        assert host
        assert port == 443

    def test_load_denylist_supports_custom_yaml(self, tmp_path: Path) -> None:
        yaml_path = tmp_path / "denylist.yaml"
        yaml_path.write_text(
            "blocked_domains:\n  - blocked.example\nblocked_path_prefixes:\n  - /private\n",
            encoding="utf-8",
        )
        cfg = load_denylist(yaml_path)
        with pytest.raises(UrlGuardError) as exc_info:
            validate_url_static("https://blocked.example/pricing", denylist=cfg)
        assert exc_info.value.code == "DENYLIST_BLOCKED"

        canonical, _, _ = validate_url_static("https://acme.example/private-cloud", denylist=cfg)
        assert canonical == "https://acme.example/private-cloud"


class TestResolveAndValidateUrl:
    def test_rejects_mixed_public_and_private_dns_ips(self) -> None:
        def mixed_resolver(host: str, port: int) -> list[str]:
            del host, port
            return ["93.184.216.34", "169.254.169.254"]

        with pytest.raises(UrlGuardError) as exc_info:
            resolve_and_validate_url("https://acme.example/pricing", resolver=mixed_resolver)
        assert exc_info.value.code == "SSRF_BLOCKED"

    def test_rejects_empty_dns_result(self) -> None:
        with pytest.raises(UrlGuardError) as exc_info:
            resolve_and_validate_url("https://acme.example/pricing", resolver=lambda h, p: [])
        assert exc_info.value.code == "SSRF_BLOCKED"

    def test_returns_validated_target_when_all_ips_public(self) -> None:
        target = resolve_and_validate_url(
            "https://ACME.example/pricing#plans",
            resolver=lambda h, p: ["93.184.216.34", "2606:2800:220:1:248:1893:25c8:1946"],
        )
        assert target.canonical_url == "https://acme.example/pricing"
        assert target.host == "acme.example"
        assert target.port == 443
        assert len(target.resolved_ips) == 2


class TestRedirectAndPinningProtection:
    @pytest.mark.asyncio
    async def test_redirect_to_metadata_ip_blocked_before_request(self) -> None:
        with respx.mock(assert_all_called=False) as mock:
            start_route = mock.get("https://acme.example/pricing").mock(
                return_value=httpx.Response(
                    302,
                    headers={"Location": "http://169.254.169.254/latest/meta-data/"},
                )
            )
            metadata_route = mock.get("http://169.254.169.254/latest/meta-data/").mock(
                return_value=httpx.Response(200, text="SECRET")
            )

            async with httpx.AsyncClient() as client:
                fetcher = LiveFetcher(http_client=client, dns_resolver=_public_dns)
                with pytest.raises(FetchError) as exc_info:
                    await fetcher.fetch("https://acme.example/pricing")

            assert exc_info.value.code == "SSRF_BLOCKED"
            assert start_route.call_count == 1
            assert metadata_route.call_count == 0

    @pytest.mark.asyncio
    async def test_redirect_to_rebound_private_dns_blocked_before_request(self) -> None:
        def resolver(host: str, port: int) -> list[str]:
            del port
            if host == "rebind.example":
                return ["127.0.0.1"]
            return ["93.184.216.34"]

        with respx.mock(assert_all_called=False) as mock:
            mock.get("https://acme.example/pricing").mock(
                return_value=httpx.Response(301, headers={"Location": "https://rebind.example/"})
            )
            rebind_route = mock.get("https://rebind.example/").mock(
                return_value=httpx.Response(200, text="internal")
            )

            async with httpx.AsyncClient() as client:
                fetcher = LiveFetcher(http_client=client, dns_resolver=resolver)
                with pytest.raises(FetchError) as exc_info:
                    await fetcher.fetch("https://acme.example/pricing")

            assert exc_info.value.code == "SSRF_BLOCKED"
            assert rebind_route.call_count == 0

    @pytest.mark.asyncio
    async def test_pre_connect_ip_pinning_connects_to_validated_ip_and_preserves_sni_and_host(
        self,
    ) -> None:
        recorded_connects: list[tuple[str, int]] = []
        recorded_sni: list[str | None] = []
        recorded_raw_requests: list[bytes] = []

        class _FakeStream(httpcore.AsyncNetworkStream):
            def __init__(self) -> None:
                self._chunks = [
                    b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n"
                    b"Content-Length: 21\r\nConnection: close\r\n\r\n<h1>Pinned OK</h1>   ",
                ]

            async def write(self, buffer: bytes, timeout: float | None = None) -> None:
                del timeout
                recorded_raw_requests.append(buffer)

            async def read(self, max_bytes: int, timeout: float | None = None) -> bytes:
                del max_bytes, timeout
                if self._chunks:
                    return self._chunks.pop(0)
                return b""

            async def aclose(self) -> None:
                return None

            async def start_tls(
                self,
                ssl_context: ssl.SSLContext,
                server_hostname: str | None = None,
                timeout: float | None = None,
            ) -> httpcore.AsyncNetworkStream:
                del ssl_context, timeout
                recorded_sni.append(server_hostname)
                return self

        class _RecordingBackend(httpcore.AsyncNetworkBackend):
            async def connect_tcp(
                self,
                host: str,
                port: int,
                timeout: float | None = None,
                local_address: str | None = None,
                socket_options: object = None,
            ) -> httpcore.AsyncNetworkStream:
                del timeout, local_address, socket_options
                recorded_connects.append((host, port))
                return _FakeStream()

            async def connect_unix_socket(
                self,
                path: str,
                timeout: float | None = None,
                socket_options: object = None,
            ) -> httpcore.AsyncNetworkStream:
                raise AssertionError("Unix sockets must never be used")

            async def sleep(self, seconds: float) -> None:
                del seconds

        dns_calls = 0

        def dns_with_rebinding_after_first_lookup(host: str, port: int) -> list[str]:
            nonlocal dns_calls
            del host, port
            dns_calls += 1
            if dns_calls == 1:
                return ["93.184.216.34"]
            return ["169.254.169.254"]  # Would rebind if connect_tcp re-resolved DNS

        fetcher = LiveFetcher(
            dns_resolver=dns_with_rebinding_after_first_lookup,
            inner_network_backend=_RecordingBackend(),
        )
        result = await fetcher.fetch("https://acme.example/pricing")

        assert result.status_code == 200
        assert "Pinned OK" in result.text
        assert recorded_connects == [("93.184.216.34", 443)]
        assert recorded_sni == ["acme.example"]
        raw_http = b"".join(recorded_raw_requests).decode("ascii", errors="replace")
        assert "Host: acme.example\r\n" in raw_http

    @pytest.mark.asyncio
    async def test_pinned_network_backend_refuses_unpinned_or_private_ips(self) -> None:
        backend = PinnedNetworkBackend({("evil.example", 443): ("127.0.0.1",)})
        with pytest.raises(httpcore.ConnectError):
            await backend.connect_tcp("unvalidated.example", 443)
        with pytest.raises(httpcore.ConnectError):
            await backend.connect_tcp("evil.example", 443)


class TestHostRateLimiter:
    @pytest.mark.asyncio
    async def test_enforces_spacing_per_host_without_blocking_other_hosts(self) -> None:
        now = 100.0
        sleeps: list[float] = []

        def fake_clock() -> float:
            return now

        async def fake_sleep(seconds: float) -> None:
            nonlocal now
            sleeps.append(seconds)
            now += seconds

        limiter = HostRateLimiter(min_interval_s=1.0, clock=fake_clock, sleep_fn=fake_sleep)
        await limiter.wait_for_slot("acme.example")
        await limiter.wait_for_slot("other.example")
        assert sleeps == []

        now += 0.25
        await limiter.wait_for_slot("acme.example")
        assert len(sleeps) == 1
        assert sleeps[0] == pytest.approx(0.75)
