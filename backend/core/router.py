"""Routing between local converters and the future AI provider layer."""

from __future__ import annotations

from dataclasses import dataclass

from ..converters.base import ConversionOptions
from .probe import ProbeResult


@dataclass(frozen=True)
class RouteDecision:
    method: str
    reason: str


def decide_route(
    probe: ProbeResult,
    config: dict,
    options: ConversionOptions,
) -> RouteDecision:
    """Always routes locally until the AI layer lands in M3.

    M3 replaces this with: local -> OCR -> capability-aware AI fallback.
    The signature is stable so callers do not change.
    """
    if options.keep_local:
        return RouteDecision("local", "This job is locked to local conversion.")
    if config.get("mode") != "assisted":
        return RouteDecision("local", "Local mode is active.")
    return RouteDecision("local", "AI providers arrive in M3; continuing locally.")
