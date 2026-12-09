"""Free-only LLM provider registry and runtime policy enforcement."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

import yaml
from pydantic import BaseModel, ConfigDict, Field

from app.settings import Settings
from app.settings import settings as default_settings

DEFAULT_PROVIDERS_PATH = Path(__file__).resolve().parents[1] / "config" / "llm_providers.yaml"

ByokProviderName = Literal["groq", "gemini", "openrouter"]


class PolicyViolationError(ValueError):
    """Raised when a configured LLM provider violates the free-only Equal Access policy."""


class ProviderLimits(BaseModel):
    """Conservative free-tier rate-limit metadata checked at routing time."""

    model_config = ConfigDict(extra="forbid")

    rpm: int = Field(ge=1)
    tpm: int = Field(ge=1)
    rpd: int = Field(ge=1)
    checked_at: str = "unverified_default"


class ProviderConfig(BaseModel):
    """Static definition of a single LLM provider entry from llm_providers.yaml."""

    model_config = ConfigDict(extra="forbid")

    id: str
    kind: Literal["openai_compat", "gemini"]
    base_url: str = ""
    base_url_env: str | None = None
    model: str
    tier: str
    price_per_mtok_eur: float = 0.0
    key_env: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    json_mode: str | None = None
    optional: bool = False
    self_host_only: bool = False
    limits: ProviderLimits = Field(
        default_factory=lambda: ProviderLimits(rpm=15, tpm=8000, rpd=500)
    )

    def resolved_base_url(self, app_settings: Settings | None = None) -> str:
        """Resolve static base_url or environment-backed base_url_env."""
        if self.base_url:
            return self.base_url.rstrip("/")
        if self.base_url_env:
            if app_settings is not None and self.base_url_env == "OLLAMA_BASE_URL":
                return app_settings.ollama_base_url.strip().rstrip("/")
            return os.environ.get(self.base_url_env, "").strip().rstrip("/")
        return ""


class ProviderPolicy(BaseModel):
    """Global free-tier & routing bounds from llm_providers.yaml."""

    model_config = ConfigDict(extra="forbid")

    allowed_tiers: list[str]
    denied_base_urls: list[str]
    require_openrouter_free_suffix: bool = True
    router_deadline_seconds: int = Field(default=60, ge=1)
    max_attempts_per_call: int = Field(default=8, ge=1)


class ProviderRegistry(BaseModel):
    """Validated provider registry and task fallback chains."""

    model_config = ConfigDict(extra="forbid")

    policy: ProviderPolicy
    providers: list[ProviderConfig]
    chains: dict[str, list[str]]

    def provider_map(self) -> dict[str, ProviderConfig]:
        return {p.id: p for p in self.providers}


class ByokConfig(BaseModel):
    """Request-scoped user-supplied free API key (never persisted or logged)."""

    model_config = ConfigDict(extra="forbid")

    provider: ByokProviderName
    api_key: str = Field(min_length=1)


class ResolvedProvider(BaseModel):
    """Concrete, request-scoped provider entry ready for execution by the router."""

    model_config = ConfigDict(extra="forbid")

    id: str
    family: str
    kind: Literal["openai_compat", "gemini"]
    base_url: str
    model: str
    tier: str
    price_per_mtok_eur: float
    params: dict[str, Any] = Field(default_factory=dict)
    json_mode: str | None = None
    limits: ProviderLimits
    api_key: str = ""
    requires_api_key: bool = True
    is_byok: bool = False

    def available(self) -> bool:
        """Return True when the provider has an endpoint URL and required credential."""
        if not self.base_url:
            return False
        if self.requires_api_key and not self.api_key:
            return False
        return True


def _provider_family(provider: ProviderConfig) -> str:
    if provider.key_env == "GROQ_API_KEY" or provider.id.startswith("groq_"):
        return "groq"
    if provider.key_env == "GEMINI_API_KEY" or provider.id.startswith("gemini_"):
        return "gemini"
    if provider.key_env == "OPENROUTER_API_KEY" or provider.id.startswith("openrouter"):
        return "openrouter"
    return "ollama"


def enforce_free_policy(reg: ProviderRegistry, app_settings: Settings | None = None) -> None:
    """Enforce that every configured provider is free-tier or open-weight local."""
    allowed_tiers = set(reg.policy.allowed_tiers)
    denied_hosts = [d.strip().lower() for d in reg.policy.denied_base_urls if d.strip()]

    for p in reg.providers:
        if p.tier not in allowed_tiers:
            raise PolicyViolationError(f"{p.id}: tier {p.tier!r} is not allowed")
        if p.price_per_mtok_eur != 0:
            raise PolicyViolationError(
                f"{p.id}: non-zero price {p.price_per_mtok_eur} violates free-only policy"
            )
        resolved_url = p.resolved_base_url(app_settings)
        host = (urlparse(resolved_url).hostname or "").lower()
        if any(denied in host for denied in denied_hosts):
            raise PolicyViolationError(f"{p.id}: denied host {host!r}")
        if (
            reg.policy.require_openrouter_free_suffix
            and "openrouter.ai" in host
            and not p.model.endswith(":free")
        ):
            raise PolicyViolationError(
                f"{p.id}: OpenRouter model {p.model!r} must end with ':free'"
            )

    provider_ids = {p.id for p in reg.providers}
    for chain_name, chain_ids in reg.chains.items():
        for pid in chain_ids:
            if pid not in provider_ids:
                raise PolicyViolationError(
                    f"chain {chain_name!r} references unknown provider {pid!r}"
                )


def load_registry(
    path: Path | None = None,
    app_settings: Settings | None = None,
) -> ProviderRegistry:
    """Load llm_providers.yaml and immediately validate the free-only policy."""
    target = (path or DEFAULT_PROVIDERS_PATH).resolve()
    raw = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    registry = ProviderRegistry.model_validate(raw)
    enforce_free_policy(registry, app_settings=app_settings)
    return registry


def _resolve_env_key(key_env: str | None, app_settings: Settings) -> str:
    if not key_env:
        return ""
    mapping = {
        "GROQ_API_KEY": app_settings.groq_api_key,
        "GEMINI_API_KEY": app_settings.gemini_api_key,
        "OPENROUTER_API_KEY": app_settings.openrouter_api_key,
    }
    if key_env in mapping:
        val = mapping[key_env].strip()
        if val:
            return val
    return os.environ.get(key_env, "").strip()


def resolve_chain(
    reg: ProviderRegistry,
    task_name: str,
    app_settings: Settings | None = None,
    byok: ByokConfig | None = None,
) -> list[ResolvedProvider]:
    """Build ordered request-scoped provider list, placing BYOK entries first."""
    active_settings = app_settings or default_settings
    if task_name not in reg.chains:
        raise ValueError(f"Unknown router chain: {task_name!r}")

    by_id = reg.provider_map()
    is_prod = active_settings.app_env.strip().lower() == "production"

    base_entries: list[ResolvedProvider] = []
    for pid in reg.chains[task_name]:
        cfg = by_id[pid]
        if is_prod and cfg.self_host_only:
            continue
        resolved_url = cfg.resolved_base_url(active_settings)
        family = _provider_family(cfg)
        requires_key = cfg.key_env is not None
        api_key = _resolve_env_key(cfg.key_env, active_settings)
        base_entries.append(
            ResolvedProvider(
                id=cfg.id,
                family=family,
                kind=cfg.kind,
                base_url=resolved_url,
                model=cfg.model,
                tier=cfg.tier,
                price_per_mtok_eur=cfg.price_per_mtok_eur,
                params=dict(cfg.params),
                json_mode=cfg.json_mode,
                limits=cfg.limits,
                api_key=api_key,
                requires_api_key=requires_key,
                is_byok=False,
            )
        )

    if byok is None:
        return base_entries

    byok_entries = [
        entry.model_copy(update={"api_key": byok.api_key.strip(), "is_byok": True})
        for entry in base_entries
        if entry.family == byok.provider
    ]
    return byok_entries + base_entries
