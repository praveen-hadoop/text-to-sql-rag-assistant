"""Chat-model factory. Provider packages are imported lazily, so the core
pipeline and tests run without any API keys."""
from __future__ import annotations

from typing import Protocol


class ChatModel(Protocol):
    def invoke(self, messages): ...


DEFAULT_MODELS = {
    "openai": "gpt-4o-mini",
    "gemini": "gemini-2.0-flash",
}


def make_chat_model(provider: str, model: str | None = None, temperature: float = 0.0) -> ChatModel:
    provider = provider.lower()
    model = model or DEFAULT_MODELS.get(provider)
    if provider == "openai":
        from langchain_openai import ChatOpenAI  # needs OPENAI_API_KEY

        return ChatOpenAI(model=model, temperature=temperature)
    if provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI  # needs GOOGLE_API_KEY

        return ChatGoogleGenerativeAI(model=model, temperature=temperature)
    raise ValueError(f"Unknown LLM_PROVIDER '{provider}'. Use 'openai' or 'gemini'.")


class _Msg:
    def __init__(self, content: str):
        self.content = content


class ScriptedModel:
    """Deterministic stand-in for tests and offline demos: returns queued replies in order."""

    def __init__(self, replies: list[str]):
        self.replies = list(replies)
        self.calls: list = []

    def invoke(self, messages):
        self.calls.append(messages)
        if not self.replies:
            raise RuntimeError("ScriptedModel ran out of replies.")
        return _Msg(self.replies.pop(0))
