"""AI provider abstraction. Everything in PaperZero works with the deterministic LocalProvider; an external
LLM provider can be plugged in by implementing `LLMProvider.complete` (advisory use only - see docs/architecture.md).
LLM output is NEVER allowed to modify answer keys, approvals, or release decisions."""
from typing import Protocol


class LLMProvider(Protocol):
    name: str
    def complete(self, prompt: str) -> str: ...


class LocalProvider:
    name = "local-deterministic"

    def complete(self, prompt: str) -> str:   # no generative capability by design
        return ""


def get_provider() -> LLMProvider:
    return LocalProvider()
