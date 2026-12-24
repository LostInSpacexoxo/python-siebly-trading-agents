"""Integration with an operator-selected local Node bridge. Discovery never uses the network."""

import os
import shlex

import pytest
from mock_bridge import VENUES
from siebly_sdk import SieblyClient

from siebly_trading_agents import HYPERLIQUID_NOTICE, SieblyTradingToolkit


@pytest.fixture
def local_bridge():
    cmd = os.environ.get("SIEBLY_BRIDGE_CMD")
    if not cmd:
        pytest.skip("Set SIEBLY_BRIDGE_CMD to a built bridge to run subprocess integration")
    with SieblyClient.stdio(
        shlex.split(cmd), inherit_env=False, env={"PATH": os.environ["PATH"]}, max_open_orders=5
    ) as client:
        yield client


def test_local_discovery(local_bridge):
    session = SieblyTradingToolkit(client=local_bridge)
    listing = session.list_exchanges()
    assert set(listing["exchanges"]) == set(VENUES)
    assert listing["mode"] == listing["bridge_mode"] == "dry-run"
    assert listing["bridge_caps"]["max_open_orders"] == 5
    assert HYPERLIQUID_NOTICE in listing["warnings"]


@pytest.mark.skipif(
    os.environ.get("SIEBLY_BRIDGE_FIXTURES") != "1", reason="Needs bridge SDK fixture preload"
)
def test_local_fixture_workflow(local_bridge):
    kit = SieblyTradingToolkit(client=local_bridge, max_spread_bps="250")
    assert kit.get_best_quote("BTC/USDT", ["binance"])["results"][0]["value"]["mid"] == "100"
    order = kit.place_guarded_order("binance", "BTC/USDT", "buy", "100.037", "0.2519")
    assert order["allowed"] and order["dry_run"] and not order["submitted"]
    assert order["rounded"]["price"] == "100" and order["rounded"]["quantity"] == "0.251"
    assert order["mapped"]["sdk_package"] == "binance"
    assert order["mapped"]["payload"]["newClientOrderId"].startswith("x-C5MUFJUJ")
    assert kit.cancel_managed_order(order["managed_id"])["dry_run"]
    assert (
        kit.check_funding_rates("BTC/USDT", ["binance"])["results"][0]["value"]["funding_rate"]
        == "0.0001"
    )


@pytest.mark.skipif(
    os.environ.get("SIEBLY_VERIFY_PUBLIC") != "1", reason="Explicit keyless network probe"
)
def test_public_bbo(local_bridge):
    kit = SieblyTradingToolkit(client=local_bridge)
    quotes = kit.compare_quotes("BTC")
    assert len(quotes["results"]) == len(VENUES)
    assert quotes["bids"] and quotes["asks"]
