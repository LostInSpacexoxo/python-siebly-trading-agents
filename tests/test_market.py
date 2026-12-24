from decimal import Decimal

import pytest
from mock_bridge import VENUES
from siebly_sdk import models as m

from siebly_trading_agents import HYPERLIQUID_NOTICE, RiskError, SieblyTradingToolkit


@pytest.mark.parametrize("venue", VENUES)
def test_normalized_tools(client, venue):
    kit = SieblyTradingToolkit(client=client)
    assert kit.list_exchanges()["exchanges"] == VENUES
    quote = kit.get_best_quote("BTC/USDT", [venue])["results"][0]
    assert quote["exchange"] == venue
    assert quote["value"]["mid"] == str(100.5 + VENUES.index(venue))
    assert (
        kit.check_funding_rates("BTC/USDT", [venue])["results"][0]["value"]["funding_rate"]
        == "0.0001"
    )
    assert kit.estimate_slippage("BTC/USDT", "buy", [venue], notional="10")["best_venue"] == venue
    assert kit.get_account_overview(venue) == {"balances": [], "positions": []}
    args = (venue, "BTC/USDT", "buy", "100", "0.1")
    assert kit.round_order(*args)["risk"]["notional_usd"] == "10.0"
    preview = kit.preview_order(*args)
    assert preview["allowed"] and preview["mapped"]["payload"]["broker"] == "upstream-attribution"
    if venue == "hyperliquid":
        assert HYPERLIQUID_NOTICE in preview["warnings"]
        assert all(w in HYPERLIQUID_NOTICE for w in ("SIEBLY", "main-wallet", "0.1%"))


def test_comparison_preserves_partial_errors(client):
    kit = SieblyTradingToolkit(client=client)
    result = kit.compare_quotes("BTC")
    assert result["asks"][0]["exchange"] == "gateio"
    assert result["bids"][0]["exchange"] == "bitget"
    assert {q["symbol"] for q in result["asks"]} == {"BTC/USDT", "BTC/USDC", "BTC/USD"}
    rows = client.quote("BTC/USD", "spot", ["kraken", "coinbase"])
    rows.results[0] = m.VenueError(exchange="kraken", error="Venue unavailable")
    rows.results[1].value.ask = None
    client.quote.return_value = rows
    result = kit.compare_quotes("BTC/USD", ["kraken", "coinbase"])
    assert result["asks"] == [] and len(result["bids"]) == 1
    assert result["results"][0]["error"] == "Venue unavailable"


@pytest.mark.parametrize(
    "changes",
    [
        {"spread_bps": None},
        {"slippage_vs_best_bps": None},
        {"fully_filled": False},
        {"slippage_vs_best_bps": Decimal("60")},
        {"spread_bps": Decimal("-1")},
    ],
)
def test_bad_depth_blocks_orders(client, changes):
    estimate = client.estimate_slippage("BTC/USDT", "buy", quantity="1", exchanges=["binance"])
    estimate.results[0].value = estimate.results[0].value.model_copy(update=changes)
    client.estimate_slippage.return_value = estimate
    kit = SieblyTradingToolkit(client=client, live=True)
    with pytest.raises(RiskError):
        kit.place_guarded_order("binance", "BTC/USDT", "buy", "99", "1", confirm_live=True)
    client.place_order.assert_not_called()


def test_size_and_symbol_validation(client):
    kit = SieblyTradingToolkit(client=client)
    for size in ({}, {"quantity": "1", "notional": "1"}, {"quantity": "NaN"}):
        with pytest.raises(ValueError):
            kit.estimate_slippage("BTC/USDT", "buy", **size)
    with pytest.raises(ValueError):
        kit.estimate_slippage("ETH/BTC", "buy", notional="1")
