"""Provider and model settings. Every provider here speaks the OpenAI chat completions API."""

import os
from dataclasses import dataclass
from typing import Optional

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

# name -> (base_url, env var holding the API key, default model). base_url None = OpenAI itself.
PROVIDERS = {
    "openai": (None, "OPENAI_API_KEY", "gpt-4.1"),
    "anthropic": ("https://api.anthropic.com/v1/", "ANTHROPIC_API_KEY", "claude-sonnet-5-5"),
    "fireworks": ("https://api.fireworks.ai/inference/v1", "FIREWORKS_API_KEY", "accounts/fireworks/models/glm-5p3"),
    "ollama": ("http://localhost:11434/v1", None, "llama3.2"),  # local, no key needed
}

DEFAULT_PROVIDER = os.getenv("AGENT_PROVIDER", "openai")
DEBUG = os.getenv("AGENT_DEBUG") == "1"  # AGENT_DEBUG=1 prints tool calls/results; /debug toggles it in the CLI


@dataclass
class Settings:
    provider: str
    model: str
    base_url: Optional[str]
    api_key_env: Optional[str]
    api_key: str

    @property
    def needs_key(self) -> bool:
        return self.api_key_env is not None and not self.api_key


def load_settings(provider: Optional[str] = None, model: Optional[str] = None) -> Settings:
    """Resolve settings from arguments, then env vars, then the provider's defaults."""
    provider = provider or DEFAULT_PROVIDER
    if provider not in PROVIDERS:
        raise ValueError(f"Unknown provider '{provider}'. Choose one of: {', '.join(PROVIDERS)}")
    base_url, api_key_env, default_model = PROVIDERS[provider]
    return Settings(
        provider=provider,
        model=model or os.getenv("AGENT_MODEL") or default_model,
        base_url=base_url,
        api_key_env=api_key_env,
        api_key=os.getenv(api_key_env, "") if api_key_env else "",
    )


def make_client(settings: Settings) -> OpenAI:
    # The SDK rejects an empty key at construction, so a placeholder lets the CLI start without one;
    # model calls then fail with an authentication error instead.
    return OpenAI(api_key=settings.api_key or "missing", base_url=settings.base_url)
