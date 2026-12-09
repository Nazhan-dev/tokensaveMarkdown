"""Provider interface for the M3 BYOK layer.

Nothing here makes network calls yet. The contracts are defined now so the
router, settings UI, and tests can be written against them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class ModelInfo:
    id: str
    label: str
    provider: str
    context: int | None = None
    capabilities: frozenset[str] = frozenset({"text"})
    tier: str = "unknown"  # free | paid | local | unknown


@dataclass
class ProviderResult:
    markdown: str
    provider: str
    model: str
    usage: dict | None = None
    warnings: list[str] = field(default_factory=list)


class Provider(Protocol):
    id: str
    label: str
    capabilities: frozenset[str]

    def available(self) -> bool: ...

    def test_key(self) -> tuple[bool, str]: ...

    def models(self) -> list[ModelInfo]: ...

    def convert(
        self,
        payload: bytes,
        mime: str,
        prompt: str,
        model: str,
    ) -> ProviderResult: ...
