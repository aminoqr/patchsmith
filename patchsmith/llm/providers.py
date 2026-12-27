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


def choose_models(
    providers: ProvidersFile,
    base_url: Optional[str] = None,
    model: Optional[str] = None,
    preferred: Sequence[str] = (),
    env: Optional[Mapping[str, str]] = None,
) -> List[Tuple[ProviderConfig, str]]:
    """The models to use for a run, best first: the later ones are fallbacks.

    A model or provider named by the caller is the only one used, so a benchmark
    never mixes models by accident. Otherwise: every model listed by a provider
    with a key, `preferred` ones first and the rest in file order.
    """
    environment = os.environ if env is None else env
    first = resolve_provider(providers, base_url, environment)
    with_key = [p for p in providers.providers if p.has_key(environment)] or [first]
    listed = [(p, name) for p in ([first] if base_url else with_key) for name in p.models]
    if model:
        return [pair for pair in listed if pair[1] == model][:1] or [(first, model)]
    if not listed:
        raise ConfigError(f"provider '{first.name}' lists no models; pass --model-name")
    wanted = [pair for name in preferred for pair in listed if pair[1] == name]
    ordered = wanted + [pair for pair in listed if pair not in wanted]
    return ordered[:1] if base_url else ordered


def _normalise(url: str) -> str:
    parts = urlsplit(url.rstrip("/"))
    return f"{parts.scheme.lower()}://{parts.netloc.lower()}{parts.path}"
