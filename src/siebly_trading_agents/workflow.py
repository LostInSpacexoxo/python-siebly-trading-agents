"""Steps of a keyless, read-only limit order workflow."""

from decimal import Decimal
from typing import TypedDict

from pydantic import BaseModel, ConfigDict
from siebly_sdk import models as m

from .toolkit import Result, RiskError, SieblyTradingToolkit


class WorkflowRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    exchange: m.Exchange
    symbol: m.Symbol
    quantity: m.Amount
    side: m.Side = "buy"
    market: m.Market = "spot"


class StepOutput(TypedDict, total=False):
    quote: Result
    price: str
    slippage: Result
    rounding: Result
    reasons: list[str]
    preview: Result


class WorkflowInput(TypedDict):
    request: WorkflowRequest


class WorkflowState(StepOutput, WorkflowInput):
    pass


class PreviewWorkflow:
    def __init__(self, toolkit: SieblyTradingToolkit):
        self.toolkit = toolkit

    def quote(self, state: WorkflowInput) -> WorkflowState:
        r = WorkflowRequest.model_validate(state["request"])
        rows = self.toolkit.get_best_quote(r.symbol, [r.exchange], r.market)["results"]
        value = rows[0].get("value", {}) if rows else {}
        price = value.get("ask" if r.side == "buy" else "bid")
        if price is None:
            raise RiskError("No executable quote for the selected venue and side")
        return {"request": r, "quote": value, "price": price}

    def slippage(self, state: WorkflowState) -> StepOutput:
        r = state["request"]
        return {
            "slippage": self.toolkit.estimate_slippage(
                r.symbol, r.side, [r.exchange], r.market, quantity=r.quantity
            )
        }

    def rounding(self, state: WorkflowState) -> StepOutput:
        return {
            "rounding": self.toolkit.round_order(
                **state["request"].model_dump(), price=Decimal(state["price"])
            )
        }

    def risk_gate(self, state: WorkflowState) -> StepOutput:
        rounded = m.RoundedOrder.model_validate(
            {k: state["rounding"][k] for k in m.RoundedOrder.model_fields}
        )
        estimate = m.Slippage.model_validate(state["slippage"])
        return {"reasons": self.toolkit.assess_risk(rounded, estimate)}

    def preview(self, state: WorkflowState) -> StepOutput:
        # Refresh the gate at preview time. Neither route through the graph can submit.
        preview = self.toolkit.preview_order(
            **state["request"].model_dump(), price=Decimal(state["price"])
        )
        return {"preview": preview, "reasons": preview["reasons"]}

    def run(self, request: WorkflowRequest) -> WorkflowState:
        state: WorkflowState = {"request": request}
        for step in (self.quote, self.slippage, self.rounding, self.risk_gate):
            state.update(step(state))
        if not state["reasons"]:
            state.update(self.preview(state))
        return state
