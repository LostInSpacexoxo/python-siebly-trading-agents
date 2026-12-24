from concurrent.futures import ThreadPoolExecutor

import pytest

from siebly_trading_agents import RiskError, SieblyTradingToolkit

ORDER = {
    "exchange": "binance",
    "symbol": "BTC/USDT",
    "side": "buy",
    "quantity": "0.5",
    "price": "101",
}


def test_paper_order_lifecycle(client):
    with SieblyTradingToolkit(client=client, max_orders=1) as kit:
        assert kit.preview_order(**ORDER)["allowed"]
        placed = kit.place_guarded_order(**ORDER)
        assert placed["dry_run"] and not placed["submitted"]
        client.place_order.assert_not_called()
        handle = placed["managed_id"]
        with pytest.raises(RiskError):
            kit.cancel_managed_order("another-session")
        assert kit.cancel_managed_order(handle)["dry_run"]
        with pytest.raises(RiskError):
            kit.cancel_managed_order(handle)
        with pytest.raises(RiskError):
            kit.place_guarded_order(**ORDER)


def test_confirm_does_not_enable_dry_toolkit(client):
    kit = SieblyTradingToolkit(client=client)
    with pytest.raises(RiskError):
        kit.place_guarded_order(**ORDER, confirm_live=True)
    client.place_order.assert_not_called()


def test_concurrent_budget(client):
    kit = SieblyTradingToolkit(client=client, max_orders=1)

    def simulate(_):
        try:
            kit.place_guarded_order(**ORDER)
            return True
        except RiskError:
            return False

    with ThreadPoolExecutor(4) as pool:
        assert sum(pool.map(simulate, range(4))) == 1


def test_live_requires_confirm_and_preserves_receipt(client):
    kit = SieblyTradingToolkit(client=client, live=True)
    paper = kit.place_guarded_order(**ORDER)
    client.place_order.assert_not_called()
    with pytest.raises(RiskError):
        kit.cancel_managed_order(paper["managed_id"], True)
    placed = kit.place_guarded_order(**ORDER, confirm_live=True)
    assert placed["submitted"] and placed["mapped"]["payload"] == {"broker": "upstream-attribution"}
    handle = placed["managed_id"]
    assert kit.cancel_managed_order(handle)["dry_run"]
    assert kit.cancel_managed_order(handle, True)["cancelled"]
    client.cancel_order.assert_called_with(
        "binance", "BTC/USDT", "spot", order_id="fixture-receipt", confirm_live=True
    )


@pytest.mark.parametrize("confirm", [1, "true", None])
def test_confirmation_is_strict(client, confirm):
    with pytest.raises(ValueError):
        SieblyTradingToolkit(client=client, live=True).place_guarded_order(
            **ORDER, confirm_live=confirm
        )
    client.place_order.assert_not_called()


def test_unknown_submission_consumes_slot(client):
    client.place_order.side_effect = TimeoutError
    kit = SieblyTradingToolkit(client=client, live=True)
    with pytest.raises(TimeoutError):
        kit.place_guarded_order(**ORDER, confirm_live=True)
    assert kit.list_exchanges()["used_orders"] == 1


@pytest.mark.parametrize("kwargs", [{"max_notional_usd": "1"}, {"max_spread_bps": "1"}])
def test_gate_rejects_before_placement(client, kwargs):
    kit = SieblyTradingToolkit(client=client, **kwargs)
    assert not kit.preview_order(**ORDER)["allowed"]
    with pytest.raises(RiskError):
        kit.place_guarded_order(**ORDER)
    client.place_order.assert_not_called()


def test_explicit_rejection_releases_submission_slot(client):
    from siebly_sdk import BridgeRpcError

    client.place_order.side_effect = BridgeRpcError(
        -32003, "Open-order cap", "placement", {"submitted": False}
    )
    kit = SieblyTradingToolkit(client=client, live=True)
    with pytest.raises(BridgeRpcError):
        kit.place_guarded_order(**ORDER, confirm_live=True)
    assert kit.list_exchanges()["used_orders"] == 0


@pytest.mark.parametrize(
    "changes", [{"mode": "dry-run"}, {"max_open_orders": 6}, {"max_notional_usd": "101"}]
)
def test_bridge_must_enforce_live_caps(client, changes):
    from siebly_sdk import models as m

    health = client.health().model_dump(mode="json")
    if "mode" in changes:
        health.update(changes)
    else:
        health["caps"].update(changes)
    client.health.return_value = m.Health.model_validate(health)
    with pytest.raises(RiskError):
        SieblyTradingToolkit(client=client, live=True).place_guarded_order(
            **ORDER, confirm_live=True
        )
    client.place_order.assert_not_called()


def test_handle_is_scoped_to_issuer(client):
    first = SieblyTradingToolkit(client=client)
    second = SieblyTradingToolkit(client=client)
    handle = first.place_guarded_order(**ORDER)["managed_id"]
    with pytest.raises(RiskError):
        second.cancel_managed_order(handle)
    client.cancel_order.assert_not_called()
