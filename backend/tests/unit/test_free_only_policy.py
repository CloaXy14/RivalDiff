"""Tests enforcing the Equal Access AI free-only provider policy."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.llm.registry import (
    PolicyViolationError,
    ProviderConfig,
    ProviderPolicy,
    ProviderRegistry,
    enforce_free_policy,
    load_registry,
    resolve_chain,
)
from app.main import create_app
from app.settings import Settings


def _base_policy() -> ProviderPolicy:
    return ProviderPolicy(
        allowed_tiers=["free", "open_weight_local"],
        denied_base_urls=["api.openai.com", "api.anthropic.com"],
        require_openrouter_free_suffix=True,
    )


def test_default_llm_providers_yaml_passes_policy() -> None:
    reg = load_registry()
    enforce_free_policy(reg)
    assert len(reg.providers) >= 5
    assert "classify" in reg.chains
    assert "synthesize" in reg.chains


def test_create_app_loads_and_enforces_policy() -> None:
    app = create_app()
    assert app.title == "RivalDiff API"


def test_paid_tier_rejected() -> None:
    reg = ProviderRegistry(
        policy=_base_policy(),
        providers=[
            ProviderConfig(
                id="bad_paid",
                kind="openai_compat",
                base_url="https://api.groq.com/openai/v1",
                model="openai/gpt-oss-120b",
                tier="paid",
                price_per_mtok_eur=0.0,
            )
        ],
        chains={"classify": ["bad_paid"]},
    )
    with pytest.raises(PolicyViolationError, match="tier 'paid' is not allowed"):
        enforce_free_policy(reg)


def test_nonzero_price_rejected() -> None:
    reg = ProviderRegistry(
        policy=_base_policy(),
        providers=[
            ProviderConfig(
                id="bad_price",
                kind="openai_compat",
                base_url="https://api.groq.com/openai/v1",
                model="openai/gpt-oss-120b",
                tier="free",
                price_per_mtok_eur=0.15,
            )
        ],
        chains={"classify": ["bad_price"]},
    )
    with pytest.raises(PolicyViolationError, match="non-zero price"):
        enforce_free_policy(reg)


@pytest.mark.parametrize(
    "denied_url",
    ["https://api.openai.com/v1", "https://api.anthropic.com/v1"],
)
def test_denied_paid_hosts_rejected(denied_url: str) -> None:
    reg = ProviderRegistry(
        policy=_base_policy(),
        providers=[
            ProviderConfig(
                id="bad_host",
                kind="openai_compat",
                base_url=denied_url,
                model="gpt-4o-mini",
                tier="free",
                price_per_mtok_eur=0.0,
            )
        ],
        chains={"classify": ["bad_host"]},
    )
    with pytest.raises(PolicyViolationError, match="denied host"):
        enforce_free_policy(reg)


def test_openrouter_requires_free_suffix() -> None:
    reg = ProviderRegistry(
        policy=_base_policy(),
        providers=[
            ProviderConfig(
                id="bad_openrouter",
                kind="openai_compat",
                base_url="https://openrouter.ai/api/v1",
                model="anthropic/claude-3.5-sonnet",
                tier="free",
                price_per_mtok_eur=0.0,
            )
        ],
        chains={"classify": ["bad_openrouter"]},
    )
    with pytest.raises(PolicyViolationError, match="must end with ':free'"):
        enforce_free_policy(reg)


def test_production_excludes_self_host_ollama(tmp_path: Path) -> None:
    del tmp_path
    reg = load_registry()
    prod_settings = Settings(app_env="production", ollama_base_url="http://localhost:11434/v1")
    chain = resolve_chain(reg, "classify", app_settings=prod_settings)
    assert all(p.id != "ollama_local" for p in chain)

    dev_settings = Settings(app_env="development", ollama_base_url="http://localhost:11434/v1")
    dev_chain = resolve_chain(reg, "classify", app_settings=dev_settings)
    assert any(p.id == "ollama_local" and p.available() for p in dev_chain)
