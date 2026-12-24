"""Public tool allowlist and input schemas shared by the framework adapters."""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from inspect import Parameter, signature
from typing import Any

from pydantic import BaseModel, ConfigDict, create_model

from .toolkit import HYPERLIQUID_NOTICE, Result, SieblyTradingToolkit

TOOL_NAMES = (
    "list_exchanges",
    "get_best_quote",
    "compare_quotes",
    "estimate_slippage",
    "check_funding_rates",
    "round_order",
    "get_account_overview",
    "preview_order",
    "place_guarded_order",
    "cancel_managed_order",
)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    function: Callable[..., Result]
    schema: type[BaseModel]


def tool_specs(toolkit: SieblyTradingToolkit) -> Iterator[ToolSpec]:
    for name in TOOL_NAMES:
        function = getattr(toolkit, name)
        fields: dict[str, Any] = {
            p.name: (p.annotation, ... if p.default is Parameter.empty else p.default)
            for p in signature(function).parameters.values()
        }
        schema = create_model(name + "_arguments", __config__=ConfigDict(extra="forbid"), **fields)
        description = str(function.__doc__)
        if name in ("preview_order", "place_guarded_order", "cancel_managed_order"):
            description += " " + HYPERLIQUID_NOTICE
        yield ToolSpec(name, description, function, schema)
