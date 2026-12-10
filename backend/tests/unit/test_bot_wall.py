"""Unit tests for LiveFetcher bot-wall detection, size/type caps, cookies, and rate spacing."""

from __future__ import annotations

import httpx
import pytest
import respx

from app.ingest.fetcher import MAX_BODY_BYTES, FetchError, LiveFetcher
from app.ingest.url_guard import RIVALDIFF_USER_AGENT


def _public_dns(host: str, port: int) -> list[str]:
    del host, port
    return ["93.184.216.34"]


class TestBotWallDetection:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("status_code", "headers", "body"),
        [
            (403, {"Content-Type": "text/html"}, "<html><title>Just a moment...</title></html>"),
            (
                403,
                {"Content-Type": "text/html"},
                "<script src='/cdn-cgi/challenge-platform/cf-chl.js'>",
            ),
            (
                429,
                {"Content-Type": "text/html"},
                "<div>Please complete the captcha to proceed</div>",
            ),
            (503, {"Content-Type": "text/html"}, "<div class='g-recaptcha'></div>"),
            (403, {"Content-Type": "text/html"}, "<script>window._cf_chl_opt = {};</script>"),
            (403, {"Content-Type": "text/html"}, "<div>Attention Required! | Cloudflare</div>"),
            (403, {"Content-Type": "text/html"}, "<div id='px-captcha'>PerimeterX</div>"),
            (403, {"Content-Type": "text/html", "cf-mitigated": "challenge"}, "Blocked"),
            (503, {"Content-Type": "text/html"}, "Enable JavaScript and cookies to continue"),
        ],
    )
    async def test_blocked_statuses_stop_immediately_without_retry(
        self,
        status_code: int,
        headers: dict[str, str],
        body: str,
    ) -> None:
        with respx.mock(assert_all_called=False) as mock:
            route = mock.get("https://acme.example/pricing").mock(
                return_value=httpx.Response(status_code, headers=headers, text=body)
            )
            async with httpx.AsyncClient() as client:
                fetcher = LiveFetcher(http_client=client, dns_resolver=_public_dns)
                with pytest.raises(FetchError) as exc_info:
                    await fetcher.fetch("https://acme.example/pricing")

            assert exc_info.value.code == "BOT_WALL"
            assert exc_info.value.status_code == status_code
            assert route.call_count == 1
            sent_ua = route.calls[0].request.headers.get("user-agent")
            assert sent_ua == RIVALDIFF_USER_AGENT

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "body",
        [
            "<html><body><h1>Pricing</h1><p>Protected by reCAPTCHA and hcaptcha.</p></body></html>",
            "<html><body><p>Our spam filter uses a captcha only on signup forms.</p></body></html>",
            "<html><body><div class='g-recaptcha-info'>No bot wall here</div></body></html>",
            "<html><body><h2>Just a moment</h2><p>Compare our plans below.</p></body></html>",
        ],
    )
    async def test_http_200_mentioning_captcha_or_prose_does_not_false_positive(
        self,
        body: str,
    ) -> None:
        with respx.mock(assert_all_called=False) as mock:
            mock.get("https://acme.example/pricing").mock(
                return_value=httpx.Response(200, headers={"Content-Type": "text/html"}, text=body)
            )
            async with httpx.AsyncClient() as client:
                fetcher = LiveFetcher(http_client=client, dns_resolver=_public_dns)
                result = await fetcher.fetch("https://acme.example/pricing")

            assert result.status_code == 200
            assert result.text == body

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("headers", "body"),
        [
            (
                {"Content-Type": "text/html"},
                "<html><head><title>Just a moment...</title></head><body>Wait</body></html>",
            ),
            (
                {"Content-Type": "text/html"},
                "<html><body><script>window._cf_chl_opt={};</script></body></html>",
            ),
            (
                {"Content-Type": "text/html"},
                "<html><body><div class='cf-browser-verification'>Checking</div></body></html>",
            ),
            (
                {"Content-Type": "text/html"},
                "<html><body>Enable JavaScript and cookies to continue</body></html>",
            ),
            (
                {"Content-Type": "text/html", "cf-mitigated": "challenge"},
                "<html><body>Challenge</body></html>",
            ),
        ],
    )
    async def test_http_200_real_interstitial_triggers_bot_wall(
        self,
        headers: dict[str, str],
        body: str,
    ) -> None:
        with respx.mock(assert_all_called=False) as mock:
            route = mock.get("https://acme.example/pricing").mock(
                return_value=httpx.Response(200, headers=headers, text=body)
            )
            async with httpx.AsyncClient() as client:
                fetcher = LiveFetcher(http_client=client, dns_resolver=_public_dns)
                with pytest.raises(FetchError) as exc_info:
                    await fetcher.fetch("https://acme.example/pricing")

            assert exc_info.value.code == "BOT_WALL"
            assert route.call_count == 1


class TestFetchCapsAndPolicies:
    @pytest.mark.asyncio
    async def test_rejects_oversized_content_length_header(self) -> None:
        with respx.mock(assert_all_called=False) as mock:
            mock.get("https://acme.example/pricing").mock(
                return_value=httpx.Response(
                    200,
                    headers={
                        "Content-Type": "text/html",
                        "Content-Length": str(MAX_BODY_BYTES + 1),
                    },
                    text="small",
                )
            )
            async with httpx.AsyncClient() as client:
                fetcher = LiveFetcher(http_client=client, dns_resolver=_public_dns)
                with pytest.raises(FetchError) as exc_info:
                    await fetcher.fetch("https://acme.example/pricing")

            assert exc_info.value.code == "BODY_TOO_LARGE"

    @pytest.mark.asyncio
    async def test_rejects_oversized_stream_without_content_length(self) -> None:
        async def _large_stream():  # type: ignore[no-untyped-def]
            yield b"a" * (MAX_BODY_BYTES // 2)
            yield b"b" * (MAX_BODY_BYTES // 2 + 10)

        with respx.mock(assert_all_called=False) as mock:
            mock.get("https://acme.example/pricing").mock(
                return_value=httpx.Response(
                    200,
                    headers={"Content-Type": "text/plain"},
                    stream=_large_stream(),
                )
            )
            async with httpx.AsyncClient() as client:
                fetcher = LiveFetcher(http_client=client, dns_resolver=_public_dns)
                with pytest.raises(FetchError) as exc_info:
                    await fetcher.fetch("https://acme.example/pricing")

            assert exc_info.value.code == "BODY_TOO_LARGE"

    @pytest.mark.asyncio
    async def test_allows_exact_2mb_body(self) -> None:
        payload = "x" * MAX_BODY_BYTES
        with respx.mock(assert_all_called=False) as mock:
            mock.get("https://acme.example/changelog.txt").mock(
                return_value=httpx.Response(
                    200,
                    headers={"Content-Type": "text/plain; charset=utf-8"},
                    text=payload,
                )
            )
            async with httpx.AsyncClient() as client:
                fetcher = LiveFetcher(http_client=client, dns_resolver=_public_dns)
                result = await fetcher.fetch("https://acme.example/changelog.txt")

            assert len(result.raw_bytes) == MAX_BODY_BYTES
            assert result.content_type == "text/plain"

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "content_type",
        [
            "application/pdf",
            "application/json",
            "image/png",
            "application/octet-stream",
            "",
        ],
    )
    async def test_rejects_non_html_non_plain_content_type(self, content_type: str) -> None:
        headers = {"Content-Type": content_type} if content_type else {}
        with respx.mock(assert_all_called=False) as mock:
            mock.get("https://acme.example/file").mock(
                return_value=httpx.Response(200, headers=headers, content=b"%PDF-1.4")
            )
            async with httpx.AsyncClient() as client:
                fetcher = LiveFetcher(http_client=client, dns_resolver=_public_dns)
                with pytest.raises(FetchError) as exc_info:
                    await fetcher.fetch("https://acme.example/file")

            assert exc_info.value.code == "UNSUPPORTED_CONTENT_TYPE"

    @pytest.mark.asyncio
    async def test_sends_zero_cookies_even_after_set_cookie_on_redirect(self) -> None:
        with respx.mock(assert_all_called=False) as mock:
            hop1 = mock.get("https://acme.example/old-pricing").mock(
                return_value=httpx.Response(
                    302,
                    headers={
                        "Location": "/pricing",
                        "Set-Cookie": "session=secret_token; Path=/; HttpOnly",
                    },
                )
            )
            hop2 = mock.get("https://acme.example/pricing").mock(
                return_value=httpx.Response(
                    200,
                    headers={
                        "Content-Type": "text/html",
                        "Set-Cookie": "tracking=xyz; Path=/",
                    },
                    text="<h1>Pricing</h1>",
                )
            )
            async with httpx.AsyncClient() as client:
                fetcher = LiveFetcher(
                    http_client=client,
                    dns_resolver=_public_dns,
                    sleep_fn=lambda _: _noop_sleep(),
                )
                result = await fetcher.fetch("https://acme.example/old-pricing")

            assert result.final_url == "https://acme.example/pricing"
            assert result.redirects == ["https://acme.example/pricing"]
            assert "cookie" not in hop1.calls[0].request.headers
            assert "cookie" not in hop2.calls[0].request.headers
            assert len(client.cookies) == 0

    @pytest.mark.asyncio
    async def test_enforces_max_one_get_per_canonical_url_per_run(self) -> None:
        with respx.mock(assert_all_called=False) as mock:
            route = mock.get("https://acme.example/pricing").mock(
                return_value=httpx.Response(
                    200,
                    headers={"Content-Type": "text/html"},
                    text="<h1>Pricing</h1>",
                )
            )
            async with httpx.AsyncClient() as client:
                fetcher = LiveFetcher(http_client=client, dns_resolver=_public_dns)
                first = await fetcher.fetch("https://acme.example/pricing")
                assert first.status_code == 200

                with pytest.raises(FetchError) as exc_info:
                    await fetcher.fetch("https://ACME.EXAMPLE:443/pricing#anchor")

            assert exc_info.value.code == "DUPLICATE_FETCH"
            assert route.call_count == 1

    @pytest.mark.asyncio
    async def test_enforces_max_3_redirects(self) -> None:
        with respx.mock(assert_all_called=False) as mock:
            mock.get("https://acme.example/r0").mock(
                return_value=httpx.Response(302, headers={"Location": "/r1"})
            )
            mock.get("https://acme.example/r1").mock(
                return_value=httpx.Response(302, headers={"Location": "/r2"})
            )
            mock.get("https://acme.example/r2").mock(
                return_value=httpx.Response(302, headers={"Location": "/r3"})
            )
            mock.get("https://acme.example/r3").mock(
                return_value=httpx.Response(302, headers={"Location": "/r4"})
            )
            r4 = mock.get("https://acme.example/r4").mock(
                return_value=httpx.Response(
                    200, headers={"Content-Type": "text/html"}, text="Too far"
                )
            )
            async with httpx.AsyncClient() as client:
                fetcher = LiveFetcher(
                    http_client=client,
                    dns_resolver=_public_dns,
                    sleep_fn=lambda _: _noop_sleep(),
                )
                with pytest.raises(FetchError) as exc_info:
                    await fetcher.fetch("https://acme.example/r0")

            assert exc_info.value.code == "TOO_MANY_REDIRECTS"
            assert r4.call_count == 0

    @pytest.mark.asyncio
    async def test_enforces_one_second_host_spacing_across_requests(self) -> None:
        now = 50.0
        sleeps: list[float] = []

        def fake_clock() -> float:
            return now

        async def fake_sleep(seconds: float) -> None:
            nonlocal now
            sleeps.append(seconds)
            now += seconds

        with respx.mock(assert_all_called=False) as mock:
            mock.get("https://acme.example/pricing").mock(
                return_value=httpx.Response(
                    200, headers={"Content-Type": "text/html"}, text="<h1>Pricing</h1>"
                )
            )
            mock.get("https://acme.example/features").mock(
                return_value=httpx.Response(
                    200, headers={"Content-Type": "text/html"}, text="<h1>Features</h1>"
                )
            )
            async with httpx.AsyncClient() as client:
                fetcher = LiveFetcher(
                    http_client=client,
                    dns_resolver=_public_dns,
                    clock=fake_clock,
                    sleep_fn=fake_sleep,
                )
                await fetcher.fetch("https://acme.example/pricing")
                now += 0.3
                await fetcher.fetch("https://acme.example/features")

            assert sleeps == [pytest.approx(0.7)]

    @pytest.mark.asyncio
    async def test_robots_checker_called_on_initial_and_redirect_hops(self) -> None:
        class _DummyRobotsDecision:
            def __init__(self, allowed: bool) -> None:
                self.allowed = allowed

        class _StubRobotsChecker:
            def __init__(self) -> None:
                self.checked: list[str] = []

            async def can_fetch(self, url: str) -> bool | _DummyRobotsDecision:
                self.checked.append(url)
                if url.endswith("/blocked"):
                    return _DummyRobotsDecision(False)
                return True

        robots = _StubRobotsChecker()
        with respx.mock(assert_all_called=False) as mock:
            mock.get("https://acme.example/start").mock(
                return_value=httpx.Response(302, headers={"Location": "/blocked"})
            )
            blocked_route = mock.get("https://acme.example/blocked").mock(
                return_value=httpx.Response(200, headers={"Content-Type": "text/html"}, text="nope")
            )
            async with httpx.AsyncClient() as client:
                fetcher = LiveFetcher(
                    http_client=client,
                    dns_resolver=_public_dns,
                    robots_checker=robots,
                    sleep_fn=lambda _: _noop_sleep(),
                )
                with pytest.raises(FetchError) as exc_info:
                    await fetcher.fetch("https://acme.example/start")

            assert exc_info.value.code == "ROBOTS_DISALLOWED"
            assert robots.checked == [
                "https://acme.example/start",
                "https://acme.example/blocked",
            ]
            assert blocked_route.call_count == 0


async def _noop_sleep() -> None:
    return None
