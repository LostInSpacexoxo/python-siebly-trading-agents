"""PydanticAI tools resolved against the toolkit in each run's dependencies."""

from typing import Any

try:
    from pydantic_ai import Agent, FunctionToolset, RunContext, Tool
except ImportError as exc:
    raise ImportError(
        "Install siebly-trading-agents[pydantic-ai] to use the PydanticAI adapter"
    ) from exc

from .catalog import tool_specs
from .toolkit import SieblyTradingToolkit


def build_toolset(toolkit: SieblyTradingToolkit) -> FunctionToolset[SieblyTradingToolkit]:
    tools = [
        Tool.from_schema(s.function, s.name, s.description, s.schema.model_json_schema())
        for s in tool_specs(toolkit)
    ]
    return FunctionToolset(tools)


def register_siebly_tools(agent: Agent[SieblyTradingToolkit, Any]) -> None:
    """Register once, then pass the session as deps to each agent run."""

    @agent.toolset(per_run_step=False)
    def session_tools(
        ctx: RunContext[SieblyTradingToolkit],
    ) -> FunctionToolset[SieblyTradingToolkit]:
        return build_toolset(ctx.deps)
