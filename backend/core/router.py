"""Routing between local converters and the AI provider layer."""

from __future__ import annotations

from dataclasses import dataclass

from ..converters.base import ConversionOptions
from .probe import ProbeResult


@dataclass(frozen=True)
class RouteDecision:
    method: str  # local_only | local | ai_first
    reason: str


def decide_route(
    probe: ProbeResult,
    config: dict,
    options: ConversionOptions,
) -> RouteDecision:
    """Decide the starting route before a conversion attempt.

    ``local`` here means local-first: try the local engine, then fall back to
    AI only when local conversion fails or produces no usable text. Actual
    fallback decisions happen in ``core.ai`` after the local attempt.
    """
    if options.keep_local:
        return RouteDecision("local_only", "This job is locked to local conversion.")
    if (options.mode or config.get("mode")) != "assisted":
        return RouteDecision("local_only", "Local mode is active; no network calls will be made.")
    ai = config.get("ai") or {}
    if not ai.get("enabled", False):
        return RouteDecision("local_only", "AI routing is disabled in settings.")
    if options.ai_first:
        return RouteDecision("ai_first", "This job was marked AI-first.")
    return RouteDecision("local", "Local conversion first; AI fallback only if needed.")
