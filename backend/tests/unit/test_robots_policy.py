"""Unit tests for RFC 9309 robots.txt policy checker."""

from __future__ import annotations

import httpx
import pytest
import respx

from app.ingest.robots import RobotsChecker
from app.ingest.url_guard import RIVALDIFF_USER_AGENT, HostRateLimiter


def _public_dns(_host: str, _port: int) -> list[str]:
    return ["93.184.216.34"]


async def _noop_sleep(_seconds: float) -> None:
    return None


@pytest.mark.asyncio
@respx.mock
async def test_robots_200_parses_rules_uses_user_agent_and_caches_per_run() -> None:
    https_route = respx.get("https://acme.example/robots.txt").mock(
        return_value=httpx.Response(
            200,
            text=(
                "User-agent: RivalDiffBot\n"
                "Disallow: /private/\n"
                "Allow: /pricing\n"
                "\n"
                "User-agent: *\n"
                "Disallow: /admin\n"
            ),
        )
    )
    http_route = respx.get("http://acme.example/robots.txt").mock(
        return_value=httpx.Response(
            200,
            text="User-agent: *\nAllow: /\n",
        )
    )
    limiter = HostRateLimiter(min_interval_s=0.0, sleep_fn=_noop_sleep)

    async with httpx.AsyncClient() as client:
        checker = RobotsChecker(
            rate_limiter=limiter,
            http_client=client,
            dns_resolver=_public_dns,
        )
        d1 = await checker.can_fetch("https://acme.example/pricing")
        d2 = await checker.can_fetch("https://acme.example/private/roadmap")
        d3 = await checker.can_fetch("http://acme.example/pricing")

    assert d1.allowed is True
    assert d1.status_code == 200
    assert d1.cached is False
    assert d1.robots_url == "https://acme.example/robots.txt"

    assert d2.allowed is False
    assert d2.status_code == 200
    assert d2.cached is True

    # Different scheme (http:80 vs https:443) must NOT share cache entry
    assert d3.allowed is True
    assert d3.cached is False
    assert https_route.call_count == 1
    assert http_route.call_count == 1

    first_req = https_route.calls[0].request
    assert first_req.headers["user-agent"] == RIVALDIFF_USER_AGENT
    assert "cookie" not in first_req.headers


@pytest.mark.asyncio
@respx.mock
async def test_robots_4xx_allows_and_5xx_or_network_error_disallows() -> None:
    respx.get("https://notfound.example/robots.txt").mock(return_value=httpx.Response(404))
    respx.get("https://gone.example/robots.txt").mock(return_value=httpx.Response(410))
    respx.get("https://broken.example/robots.txt").mock(return_value=httpx.Response(503))
    respx.get("https://timeout.example/robots.txt").mock(side_effect=httpx.ReadTimeout("timed out"))

    limiter = HostRateLimiter(min_interval_s=0.0, sleep_fn=_noop_sleep)
    async with httpx.AsyncClient() as client:
        checker = RobotsChecker(
            rate_limiter=limiter,
            http_client=client,
            dns_resolver=_public_dns,
        )
        r404 = await checker.can_fetch("https://notfound.example/pricing")
        r410 = await checker.can_fetch("https://gone.example/pricing")
        r503 = await checker.can_fetch("https://broken.example/pricing")
        r_err = await checker.can_fetch("https://timeout.example/pricing")

    assert r404.allowed is True
    assert r404.status_code == 404
    assert r410.allowed is True
    assert r410.status_code == 410

    assert r503.allowed is False
    assert r503.status_code == 503
    assert r_err.allowed is False
    assert r_err.status_code is None


@pytest.mark.asyncio
@respx.mock
async def test_robots_redirect_up_to_5_hops_and_rejects_loop_or_ssrf_hop() -> None:
    # 5 valid redirects -> 6th response is 200 -> allowed
    respx.get("https://redir.example/robots.txt").mock(
        return_value=httpx.Response(302, headers={"Location": "/r1.txt"})
    )
    respx.get("https://redir.example/r1.txt").mock(
        return_value=httpx.Response(302, headers={"Location": "/r2.txt"})
    )
    respx.get("https://redir.example/r2.txt").mock(
        return_value=httpx.Response(302, headers={"Location": "/r3.txt"})
    )
    respx.get("https://redir.example/r3.txt").mock(
        return_value=httpx.Response(302, headers={"Location": "/r4.txt"})
    )
    respx.get("https://redir.example/r4.txt").mock(
        return_value=httpx.Response(302, headers={"Location": "/r5.txt"})
    )
    respx.get("https://redir.example/r5.txt").mock(
        return_value=httpx.Response(200, text="User-agent: *\nAllow: /\n")
    )

    # 6th redirect (> 5 hops) -> disallowed
    respx.get("https://loop.example/robots.txt").mock(
        return_value=httpx.Response(302, headers={"Location": "/loop1.txt"})
    )
    for idx in range(1, 6):
        respx.get(f"https://loop.example/loop{idx}.txt").mock(
            return_value=httpx.Response(302, headers={"Location": f"/loop{idx + 1}.txt"})
        )

    # Redirect to private IP / localhost -> SSRF blocked -> disallowed
    respx.get("https://ssrf-redir.example/robots.txt").mock(
        return_value=httpx.Response(302, headers={"Location": "http://169.254.169.254/latest"})
    )

    limiter = HostRateLimiter(min_interval_s=0.0, sleep_fn=_noop_sleep)
    async with httpx.AsyncClient() as client:
        checker = RobotsChecker(
            rate_limiter=limiter,
            http_client=client,
            dns_resolver=_public_dns,
        )
        ok = await checker.can_fetch("https://redir.example/pricing")
        too_many = await checker.can_fetch("https://loop.example/pricing")
        ssrf = await checker.can_fetch("https://ssrf-redir.example/pricing")

    assert ok.allowed is True
    assert ok.status_code == 200
    assert too_many.allowed is False
    assert ssrf.allowed is False
    assert ssrf.status_code is None


@pytest.mark.asyncio
@respx.mock
async def test_robots_shares_host_rate_limiter_and_caps_512kb_body() -> None:
    sleeps: list[float] = []
    now = 100.0

    def fake_clock() -> float:
        return now

    async def fake_sleep(seconds: float) -> None:
        nonlocal now
        sleeps.append(seconds)
        now += seconds

    oversized_body = ("Allow: /pricing\n" + ("# pad\n" * 120_000)).encode("utf-8")
    assert len(oversized_body) > 512 * 1024

    respx.get("https://spaced.example/robots.txt").mock(
        return_value=httpx.Response(200, content=oversized_body)
    )

    limiter = HostRateLimiter(min_interval_s=1.0, clock=fake_clock, sleep_fn=fake_sleep)
    async with httpx.AsyncClient() as client:
        checker = RobotsChecker(
            rate_limiter=limiter,
            http_client=client,
            dns_resolver=_public_dns,
        )
        decision = await checker.can_fetch("https://spaced.example/pricing")
        # Subsequent host request using the same shared limiter must sleep 1.0s
        await limiter.wait_for_slot("spaced.example")

    assert decision.allowed is True
    assert sleeps == [1.0]


@pytest.mark.asyncio
@respx.mock
async def test_robots_redirect_with_set_cookie_sends_zero_cookies_and_leaves_empty_jar() -> None:
    hop1 = respx.get("https://cookies.example/robots.txt").mock(
        return_value=httpx.Response(
            302,
            headers={
                "Location": "/robots-2.txt",
                "Set-Cookie": "session=secret123; Path=/; HttpOnly",
            },
        )
    )
    hop2 = respx.get("https://cookies.example/robots-2.txt").mock(
        return_value=httpx.Response(
            200,
            text="User-agent: *\nAllow: /\n",
            headers={"Set-Cookie": "tracking=xyz789; Path=/"},
        )
    )

    limiter = HostRateLimiter(min_interval_s=0.0, sleep_fn=_noop_sleep)
    async with httpx.AsyncClient() as client:
        checker = RobotsChecker(
            rate_limiter=limiter,
            http_client=client,
            dns_resolver=_public_dns,
        )
        decision = await checker.can_fetch("https://cookies.example/pricing")
        assert len(client.cookies) == 0

    assert decision.allowed is True
    assert hop1.call_count == 1
    assert hop2.call_count == 1
    assert "cookie" not in {k.lower() for k in hop1.calls[0].request.headers}
    assert "cookie" not in {k.lower() for k in hop2.calls[0].request.headers}
