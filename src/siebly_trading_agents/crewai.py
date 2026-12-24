"""CrewAI tools bound to a single toolkit session."""

import os

os.environ.setdefault("CREWAI_DISABLE_TELEMETRY", "true")
os.environ.setdefault("CREWAI_TRACING_ENABLED", "false")

try:
    from crewai.tools import BaseTool
    from crewai.tools.base_tool import Tool
except ImportError as exc:
    raise ImportError("Install siebly-trading-agents[crewai] to use the CrewAI adapter") from exc

from .catalog import tool_specs
from .toolkit import SieblyTradingToolkit


def _never_cache(*args: object) -> bool:
    return False


def build_tools(toolkit: SieblyTradingToolkit) -> list[BaseTool]:
    """Build fresh, uncached tools so every invocation checks current market and risk state."""
    return [
        Tool(
            name=s.name,
            description=s.description,
            args_schema=s.schema,
            func=s.function,
            cache_function=_never_cache,
        )
        for s in tool_specs(toolkit)
    ]
