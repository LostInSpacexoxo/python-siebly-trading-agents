"""A local PydanticAI model requests one preview and prints its tool result."""

import json

from pydantic_ai import Agent
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from siebly_trading_agents import SieblyTradingToolkit
from siebly_trading_agents.pydantic_ai import register_siebly_tools


def preview_model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
    for part in messages[-1].parts:
        if isinstance(part, ToolReturnPart):
            return ModelResponse(parts=[TextPart(json.dumps(part.content))])
    return ModelResponse(
        parts=[
            ToolCallPart(
                "preview_order",
                {
                    "exchange": "binance",
                    "symbol": "BTC/USDT",
                    "side": "buy",
                    "price": "60000",
                    "quantity": "0.0002",
                },
            )
        ]
    )


if __name__ == "__main__":
    agent = Agent(FunctionModel(preview_model), deps_type=SieblyTradingToolkit)
    register_siebly_tools(agent)
    with SieblyTradingToolkit() as session:
        print(agent.run_sync("Preview the example BTC limit order.", deps=session).output)
