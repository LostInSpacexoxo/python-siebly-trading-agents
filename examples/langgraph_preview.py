"""Run a deterministic LangGraph preview using public market data."""

import json
from decimal import Decimal

from siebly_trading_agents import SieblyTradingToolkit
from siebly_trading_agents.langgraph import build_preview_graph
from siebly_trading_agents.workflow import WorkflowRequest

if __name__ == "__main__":
    with SieblyTradingToolkit() as session:
        request = WorkflowRequest(exchange="binance", symbol="BTC/USDT", quantity=Decimal("0.0002"))
        state = build_preview_graph(session).invoke({"request": request})
        print(json.dumps(state.get("preview", {"reasons": state["reasons"]}), indent=2))
