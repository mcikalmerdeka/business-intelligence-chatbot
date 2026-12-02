"""Model registry and effort-aware LangChain model construction."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from langchain_anthropic import ChatAnthropic
from langchain_core.language_models import BaseChatModel
from langchain_openai import ChatOpenAI

from .config import LLM_MAX_TOKENS, get_api_key


class MissingAPIKeyError(Exception):
    """Raised when the selected provider's API key is not configured."""


@dataclass(frozen=True)
class ModelSpec:
    """Everything the app needs to know about one cloud model."""

    label: str
    provider: Literal["openai", "anthropic"]
    model_id: str
    api_key_env: str
    effort_levels: tuple[str, ...] = ("none", "low", "medium", "high")
    default_effort: str = "low"


MODELS: dict[str, ModelSpec] = {
    "GPT-6 Luna": ModelSpec(
        label="GPT-6 Luna",
        provider="openai",
        model_id="gpt-6-luna",
        api_key_env="OPENAI_API_KEY",
    ),
    "Claude Haiku 5.5": ModelSpec(
        label="Claude Haiku 5.5",
        provider="anthropic",
        model_id="claude-haiku-5-5",
        api_key_env="ANTHROPIC_API_KEY",
    ),
}


def build_language_model(model_label: str, effort_label: str) -> BaseChatModel:
    """Build the selected cloud model with the chosen reasoning effort.

    GPT-6 Luna maps effort to ``reasoning_effort``. Claude Haiku 5.5 uses
    adaptive thinking steered by ``effort``; the UI's ``None`` disables
    thinking and uses the lowest supported effort. Neither model receives
    sampling parameters such as ``temperature``.
    """
    spec = MODELS.get(model_label)
    if spec is None:
        raise ValueError(f"Unknown model: {model_label}")

    effort = effort_label.lower()
    if effort not in spec.effort_levels:
        raise ValueError(
            f"Unsupported effort '{effort_label}' for {spec.label}. "
            f"Choose one of: {', '.join(spec.effort_levels)}."
        )

    api_key = get_api_key(spec.api_key_env)
    if not api_key:
        raise MissingAPIKeyError(
            f"{spec.api_key_env} is not configured. Add it to your .env file "
            "or Streamlit secrets."
        )

    if spec.provider == "openai":
        return ChatOpenAI(
            model=spec.model_id,
            api_key=api_key,
            max_tokens=LLM_MAX_TOKENS,
            reasoning_effort=effort,
        )

    thinking = {"type": "disabled"} if effort == "none" else None
    return ChatAnthropic(
        model=spec.model_id,
        api_key=api_key,
        max_tokens=LLM_MAX_TOKENS,
        effort="low" if effort == "none" else effort,
        thinking=thinking,
    )
