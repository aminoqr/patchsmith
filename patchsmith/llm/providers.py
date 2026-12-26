"""Which providers exist, and where their keys come from.

A provider is three facts: a name, a base URL, and the *names* of the
environment variables holding its keys. Key values never appear here, so this
file is safe to commit. Adding a fourth provider is a config change only.
"""
import os
from pathlib import Path
from typing import List, Mapping, Optional, Sequence, Tuple
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

from patchsmith.config import ConfigError, load_json_model

DEFAULT_PROVIDERS_PATH = "configs/providers.json"


class ProviderConfig(BaseModel):
    """One provider. Unknown fields are an error, so typos are caught."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1)
    base_url: str = Field(..., min_length=1)
    key_env_vars: List[str] = Field(..., min_length=1)
    models: List[str] = Field(default_factory=list, description="Known free models, for reference only")

    @field_validator("base_url")
    @classmethod
    def _strip_trailing_slash(cls, value: str) -> str:
        parts = urlsplit(value)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise ValueError("must be an http(s) URL")
        return value.rstrip("/")

    def has_key(self, env: Mapping[str, str]) -> bool:
        """Is at least one of this provider's keys set?"""
        return any((env.get(name) or "").strip() for name in self.key_env_vars)


class ProvidersFile(BaseModel):
    """The whole `configs/providers.json`."""

    model_config = ConfigDict(extra="forbid")

    providers: List[ProviderConfig] = Field(..., min_length=1)

    @field_validator("providers")
    @classmethod
    def _unique_names(cls, value: List[ProviderConfig]) -> List[ProviderConfig]:
        names = [p.name for p in value]
        duplicates = sorted({n for n in names if names.count(n) > 1})
        if duplicates:
            raise ValueError(f"duplicate provider names: {', '.join(duplicates)}")
        return value


def load_providers(path: str | Path = DEFAULT_PROVIDERS_PATH) -> ProvidersFile:
    return load_json_model(path, ProvidersFile)


def resolve_provider(
    providers: ProvidersFile, base_url: Optional[str], env: Optional[Mapping[str, str]] = None
) -> ProviderConfig:
    """Find the provider that serves `base_url`.

    The CLI receives a URL (`--provider-url`), not a provider name, so the URL
    is the key we look up. Matching ignores a trailing slash and is
    case-insensitive on scheme and host, which is where copy-pasted URLs differ.
    No URL at all means "the first provider in the file that has a key", so one
    key from any provider is enough to run the agent.
    """
    if not base_url:
        environment = os.environ if env is None else env
        with_key = [p for p in providers.providers if p.has_key(environment)]
        return (with_key or providers.providers)[0]
    wanted = _normalise(base_url)
    for provider in providers.providers:
        if _normalise(provider.base_url) == wanted:
            return provider
    known = ", ".join(p.base_url for p in providers.providers)
    raise ConfigError(f"Unknown provider URL {base_url}. Known URLs: {known}")


def choose_model(
    providers: ProvidersFile,
    base_url: Optional[str] = None,
    model: Optional[str] = None,
    preferred: Sequence[str] = (),
    env: Optional[Mapping[str, str]] = None,
) -> Tuple[ProviderConfig, str]:
    """Pick the provider and model for a run.

    What the caller asked for always wins. Whatever is left open is filled in
    from the providers that have a key: first one that lists the wanted model,
    or the earliest `preferred` model available, else the first of them.
    """
    provider = resolve_provider(providers, base_url, env)
    if base_url:
        candidates = [provider]
    else:
        environment = os.environ if env is None else env
        candidates = [p for p in providers.providers if p.has_key(environment)] or [provider]
    for name in [model] if model else preferred:
        for candidate in candidates:
            if name in candidate.models:
                return candidate, name
    name = model or (provider.models[0] if provider.models else None)
    if name is None:
        raise ConfigError(f"provider '{provider.name}' lists no models; pass --model-name")
    return provider, name


def _normalise(url: str) -> str:
    parts = urlsplit(url.rstrip("/"))
    return f"{parts.scheme.lower()}://{parts.netloc.lower()}{parts.path}"
