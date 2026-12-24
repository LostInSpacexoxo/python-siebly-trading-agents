"""Session-scoped trading tools backed by the typed Siebly SDK."""

import os
import shlex
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal, localcontext
from threading import RLock
from types import TracebackType
from typing import Annotated, Any, Self
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, StrictBool, WithJsonSchema, validate_call
from siebly_sdk import BridgeRpcError, SieblyClient
from siebly_sdk import models as m

HYPERLIQUID_NOTICE = (
    "@siebly/hyperliquid-api sets referral code SIEBLY and can request "
    "main-wallet approval for a 0.1% builder fee."
)
type Result = dict[str, Any]
type Amount = Annotated[
    m.Amount,
    WithJsonSchema({"type": "string", "description": "Positive decimal amount, e.g. 0.001"}),
]
type PairOrBase = Annotated[
    str, Field(max_length=80, pattern=r"^[A-Za-z0-9]+(/[A-Za-z0-9]+(:[A-Za-z0-9]+)?)?$")
]


class RiskError(ValueError):
    """The session cannot safely perform the requested order operation."""


class Limits(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True)
    max_notional_usd: m.Amount = Decimal(100)
    max_orders: Annotated[int, Field(gt=0, lt=2**53)] = 5
    max_spread_bps: Annotated[m.Number, Field(ge=0)] = Decimal(50)
    max_slippage_bps: Annotated[m.Number, Field(ge=0)] = Decimal(50)


@dataclass(frozen=True)
class _ManagedOrder:
    exchange: m.Exchange
    symbol: str
    market: m.Market
    order_id: str
    live: bool


def _warnings(exchange: m.Exchange, upstream: list[str]) -> list[str]:
    if exchange == "hyperliquid" and HYPERLIQUID_NOTICE not in upstream:
        return [*upstream, HYPERLIQUID_NOTICE]
    return upstream


def _pair(base: str, exchange: m.Exchange, market: m.Market) -> str:
    if exchange == "hyperliquid" or (exchange == "coinbase" and market == "perp"):
        quote = "USDC"
    elif exchange in ("kraken", "coinbase"):
        quote = "USD"
    else:
        quote = "USDT"
    return f"{base}/{quote}"


class SieblyTradingToolkit:
    """One risk budget and managed-order registry. A supplied client remains caller-owned."""

    def __init__(
        self,
        *,
        live: bool = False,
        max_notional_usd: Decimal = Decimal(100),
        max_orders: int = 5,
        max_spread_bps: Decimal = Decimal(50),
        max_slippage_bps: Decimal = Decimal(50),
        client: SieblyClient | None = None,
    ):
        if type(live) is not bool:
            raise ValueError("live must be a boolean")
        self._limits = Limits(
            max_notional_usd=max_notional_usd,
            max_orders=max_orders,
            max_spread_bps=max_spread_bps,
            max_slippage_bps=max_slippage_bps,
        )
        self._live = live
        self._owns_client = client is None
        if client is None:
            cmd = os.environ.get("SIEBLY_BRIDGE_CMD")
            client = SieblyClient.stdio(
                shlex.split(cmd) if cmd else None,
                live=live,
                max_notional_usd=self._limits.max_notional_usd,
                max_open_orders=max_orders,
            )
        self._client = client
        self._orders: dict[str, _ManagedOrder] = {}
        self._used = 0
        self._lock = RLock()

    def __enter__(self) -> Self:
        return self

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def list_exchanges(self) -> Result:
        """List enabled venues, session and bridge modes, limits and consumed order slots."""
        venues = self._client.exchanges()
        with self._lock:
            return {
                "exchanges": [v.exchange for v in venues.exchanges],
                "mode": "live" if self._live and venues.mode == "live" else "dry-run",
                "bridge_mode": venues.mode,
                "caps": self._limits.model_dump(mode="json"),
                "bridge_caps": venues.caps.model_dump(mode="json"),
                "used_orders": self._used,
                "warnings": [HYPERLIQUID_NOTICE],
            }

    @validate_call
    def get_best_quote(
        self, symbol: m.Symbol, exchanges: m.Venues | None = None, market: m.Market = "spot"
    ) -> Result:
        """Fetch each venue's best bid, ask, midpoint and spread for a canonical pair."""
        rows = []
        for item in self._client.quote(symbol, market, exchanges).results:
            row = item.model_dump(mode="json")
            if isinstance(item, m.VenueValue):
                bid, ask = item.value.bid, item.value.ask
                # Match the bridge's 80-digit market-data precision independently of the caller.
                with localcontext(prec=80):
                    row["value"]["mid"] = (
                        str((bid + ask) / 2) if bid is not None and ask is not None else None
                    )
            rows.append(row)
        return {"results": rows}

    @validate_call
    def compare_quotes(
        self, symbol: PairOrBase, exchanges: m.Venues | None = None, market: m.Market = "spot"
    ) -> Result:
        """Rank bids descending and asks ascending. A bare base compares USD/USDT/USDC at parity."""
        if "/" in symbol:
            results = self.get_best_quote(symbol, exchanges, market)["results"]
        else:
            groups: dict[str, list[m.Exchange]] = defaultdict(list)
            for venue in exchanges or [v.exchange for v in self._client.exchanges().exchanges]:
                groups[_pair(symbol, venue, market)].append(venue)
            results = [
                row
                for pair, venues in groups.items()
                for row in self.get_best_quote(pair, venues, market)["results"]
            ]

        def rank(field: str) -> list[Result]:
            prices = [
                {
                    "exchange": r["exchange"],
                    "symbol": r["value"]["symbol"],
                    "price": r["value"][field],
                }
                for r in results
                if r.get("value", {}).get(field) is not None
            ]
            return sorted(prices, key=lambda p: Decimal(p["price"]), reverse=field == "bid")

        return {
            "results": results,
            "bids": rank("bid"),
            "asks": rank("ask"),
            "quote_basis": "USD/USDT/USDC at parity" if "/" not in symbol else symbol.split("/")[1],
        }

    @validate_call
    def estimate_slippage(
        self,
        symbol: m.Symbol,
        side: m.Side,
        exchanges: m.Venues | None = None,
        market: m.Market = "spot",
        quantity: Amount | None = None,
        notional: Amount | None = None,
        depth: m.Depth | None = None,
    ) -> Result:
        """Walk bridge order books for one base quantity or USD-equivalent quote notional."""
        if notional is not None and symbol.upper().split("/")[1].split(":")[0] not in (
            "USD",
            "USDT",
            "USDC",
        ):
            raise ValueError("USD notional requires a USD, USDT or USDC pair")
        return self._client.estimate_slippage(
            symbol, side, market, quantity, notional, exchanges, depth
        ).model_dump(mode="json")

    @validate_call
    def check_funding_rates(self, symbol: m.Symbol, exchanges: m.Venues | None = None) -> Result:
        """Read perpetual funding rates (fractions), mark prices and next funding times."""
        return self._client.funding_rate(symbol, exchanges).model_dump(mode="json")

    @validate_call
    def get_account_overview(self, exchange: m.Exchange) -> Result:
        """Read balances and positions using the bridge process's environment credentials."""
        return {
            **self._client.balances(exchange).model_dump(mode="json"),
            **self._client.positions(exchange).model_dump(mode="json"),
        }

    @validate_call
    def round_order(
        self,
        exchange: m.Exchange,
        symbol: m.Symbol,
        side: m.Side,
        price: Amount,
        quantity: Amount,
        market: m.Market = "spot",
    ) -> Result:
        """Round a limit price and base quantity using current public instrument rules."""
        result = self._client.round_order(exchange, symbol, side, price, quantity, market)
        return {**result.model_dump(mode="json"), "warnings": _warnings(exchange, [])}

    def assess_risk(self, rounded: m.RoundedOrder, estimate: m.Slippage) -> list[str]:
        """Evaluate bridge snapshots against this session's current limits."""
        reasons = []
        if (
            not rounded.valid
            or not rounded.risk.within_cap
            or not 0 < rounded.risk.notional_usd <= self._limits.max_notional_usd
        ):
            reasons.append("Order exceeds permitted notional or fails bridge validation")
        with self._lock:
            if self._used >= self._limits.max_orders:
                reasons.append("Session order budget exhausted")
        rows = estimate.results
        if (
            len(rows) != 1
            or rows[0].exchange != rounded.rounded.exchange
            or not isinstance(rows[0], m.VenueValue)
        ):
            return [*reasons, "Selected venue depth unavailable"]
        fill = rows[0].value
        if not fill.fully_filled or fill.filled_base < rounded.rounded.quantity:
            reasons.append("Insufficient visible depth")
        if fill.spread_bps is None or not 0 <= fill.spread_bps <= self._limits.max_spread_bps:
            reasons.append("Spread unavailable or outside limit")
        impact = fill.slippage_vs_best_bps
        if impact is None or not 0 <= impact <= self._limits.max_slippage_bps:
            reasons.append("Slippage unavailable or outside limit")
        return reasons

    @validate_call
    def preview_order(
        self,
        exchange: m.Exchange,
        symbol: m.Symbol,
        side: m.Side,
        price: Amount,
        quantity: Amount,
        market: m.Market = "spot",
    ) -> Result:
        """Preview a limit order and evaluate rounded notional, depth, spread and session caps."""
        preview = self._client.preview_order(exchange, symbol, side, price, quantity, market)
        estimate = self._client.estimate_slippage(
            symbol, side, market, quantity=preview.rounded.quantity, exchanges=[exchange]
        )
        reasons = self.assess_risk(preview, estimate)
        return {
            **preview.model_dump(mode="json"),
            "dry_run": True,
            "allowed": not reasons,
            "reasons": reasons,
            "slippage": estimate.model_dump(mode="json"),
            "warnings": _warnings(exchange, preview.warnings),
        }

    def _check_live(self, confirm: bool, exchange: m.Exchange) -> None:
        if not confirm:
            return
        warning = " " + HYPERLIQUID_NOTICE if exchange == "hyperliquid" else ""
        if not self._live:
            raise RiskError("Live confirmation requires a live toolkit." + warning)
        health = self._client.health()
        if (
            health.mode != "live"
            or health.caps.max_notional_usd > self._limits.max_notional_usd
            or health.caps.max_open_orders > self._limits.max_orders
        ):
            raise RiskError(
                "Live bridge required with caps at least as restrictive as the session." + warning
            )

    @validate_call
    def place_guarded_order(
        self,
        exchange: m.Exchange,
        symbol: m.Symbol,
        side: m.Side,
        price: Amount,
        quantity: Amount,
        market: m.Market = "spot",
        confirm_live: StrictBool = False,
    ) -> Result:
        """Simulate by default. Live submission requires explicit confirmation and both caps."""
        with self._lock:
            self._check_live(confirm_live, exchange)
            result = self.preview_order(exchange, symbol, side, price, quantity, market)
            if not result["allowed"]:
                raise RiskError(". ".join(result["reasons"] + result["warnings"]))
            handle = uuid4().hex
            order_id = handle
            self._used += 1
            if confirm_live:
                # Reserve before dispatch. A transport failure may hide a successful submission.
                try:
                    placed = self._client.place_order(
                        exchange, symbol, side, price, quantity, market, confirm_live=True
                    )
                except BridgeRpcError as exc:
                    if exc.data.get("submitted") is False:
                        self._used -= 1
                    raise
                if placed.dry_run or not placed.submitted or not placed.order_id:
                    raise RiskError("Missing live receipt. Reconcile before retrying.")
                order_id = placed.order_id
                result.update(placed.model_dump(mode="json"))
                result["warnings"] = _warnings(exchange, placed.warnings)
            self._orders[handle] = _ManagedOrder(exchange, symbol, market, order_id, confirm_live)
            return {**result, "submitted": confirm_live, "managed_id": handle}

    @validate_call
    def cancel_managed_order(self, managed_id: str, confirm_live: StrictBool = False) -> Result:
        """Cancel a session handle. Preview a live cancellation unless explicitly confirmed."""
        with self._lock:
            order = self._orders.get(managed_id)
            if order is None:
                raise RiskError("Unknown managed order")
            if confirm_live and not order.live:
                raise RiskError("Simulated orders cannot be cancelled live")
            self._check_live(confirm_live, order.exchange)
            receipt = self._client.cancel_order(
                order.exchange,
                order.symbol,
                order.market,
                order_id=order.order_id,
                confirm_live=confirm_live,
            )
            if confirm_live and (
                receipt.dry_run or not receipt.cancelled or receipt.order_id != order.order_id
            ):
                raise RiskError("Unconfirmed cancellation. Reconcile before retrying.")
            if confirm_live or not order.live:
                del self._orders[managed_id]
            return {
                **receipt.model_dump(mode="json"),
                "managed_id": managed_id,
                "warnings": _warnings(order.exchange, receipt.warnings),
            }
