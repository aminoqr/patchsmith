"""LLM provider layer: one abstraction, many OpenAI-compatible providers."""
from patchsmith.llm.base import (
    AllKeysExhausted,
    ChatMessage,
    LLMClient,
    LLMError,
    LLMResponse,
)
from patchsmith.llm.fake import FakeLLM
from patchsmith.llm.fallback import FallbackClient
from patchsmith.llm.keys import KeyPool, KeyState, mask
from patchsmith.llm.openai_compat import OpenAICompatibleClient, RetryPolicy
from patchsmith.llm.providers import ProviderConfig, ProvidersFile, choose_models, load_providers, resolve_provider

__all__ = [
    "AllKeysExhausted",
    "ChatMessage",
    "FakeLLM",
    "FallbackClient",
    "KeyPool",
    "KeyState",
    "LLMClient",
    "LLMError",
    "LLMResponse",
    "OpenAICompatibleClient",
    "ProviderConfig",
    "ProvidersFile",
    "RetryPolicy",
    "choose_models",
    "load_providers",
    "mask",
    "resolve_provider",
]
