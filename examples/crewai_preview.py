"""Run a one-task crew using a deterministic local tool selection."""

import os

os.environ["CREWAI_DISABLE_TELEMETRY"] = "true"
os.environ["CREWAI_TRACING_ENABLED"] = "false"

from crewai import Agent, BaseLLM, Crew, Task

from siebly_trading_agents import SieblyTradingToolkit
from siebly_trading_agents.crewai import build_tools


class PreviewModel(BaseLLM):
    """Select a fixed preview. CrewAI returns the actual tool response as the task result."""

    def call(self, messages, **kwargs):
        return (
            "Thought: I need the limit order preview.\nAction: preview_order\n"
            'Action Input: {"exchange":"binance","symbol":"BTC/USDT","side":"buy",'
            '"price":"60000","quantity":"0.0002"}'
        )


if __name__ == "__main__":
    with SieblyTradingToolkit() as session:
        preview = next(t for t in build_tools(session) if t.name == "preview_order")
        preview.result_as_answer = True
        analyst = Agent(
            role="Order reviewer",
            goal="Preview the proposed limit order",
            backstory="You check instrument rules and risk caps before execution.",
            tools=[preview],
            llm=PreviewModel(model="local-preview"),
            max_iter=2,
        )
        task = Task(
            description="Preview the example BTC buy limit.",
            expected_output="Bridge preview",
            agent=analyst,
        )
        print(Crew(agents=[analyst], tasks=[task], cache=False, tracing=False).kickoff().raw)
