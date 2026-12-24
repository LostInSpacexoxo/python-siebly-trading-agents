import json
import shlex
import sys
from io import StringIO
from pathlib import Path

from siebly_trading_agents import HYPERLIQUID_NOTICE
from siebly_trading_agents.cli import main


def bridge_env(monkeypatch):
    monkeypatch.setenv(
        "SIEBLY_BRIDGE_CMD",
        shlex.join([sys.executable, str(Path(__file__).with_name("mock_bridge.py"))]),
    )


def test_cli_workflow(monkeypatch, capsys):
    bridge_env(monkeypatch)
    assert main(["workflow", '{"exchange":"binance","symbol":"BTC/USDT","quantity":"0.1"}']) == 0
    state = json.loads(capsys.readouterr().out)
    assert state["preview"]["allowed"] and state["preview"]["dry_run"]


def test_cli_live_notice_and_unknown_arguments(monkeypatch, capsys):
    bridge_env(monkeypatch)
    assert main(["--live", "list_exchanges"]) == 0
    assert HYPERLIQUID_NOTICE in capsys.readouterr().err
    args = {
        "exchange": "binance",
        "symbol": "BTC/USDT",
        "side": "buy",
        "price": "99",
        "quantity": "0.1",
        "api_key": None,
    }
    assert main(["place_guarded_order", json.dumps(args)]) == 2
    assert "BTC/USDT" not in capsys.readouterr().err


def test_cli_session_shares_budget(monkeypatch, capsys):
    bridge_env(monkeypatch)
    monkeypatch.setattr(
        sys,
        "stdin",
        StringIO(
            '{"tool":"place_guarded_order","arguments":{"exchange":"binance","symbol":"BTC/USDT",'
            '"side":"buy","quantity":"0.1","price":"99"}}\n{"tool":"list_exchanges"}\n'
        ),
    )
    assert main(["session"]) == 0
    order, venues = map(json.loads, capsys.readouterr().out.splitlines())
    assert order["managed_id"] and venues["used_orders"] == 1


def test_bad_request_keeps_session_alive(monkeypatch, capsys):
    bridge_env(monkeypatch)
    monkeypatch.setattr(sys, "stdin", StringIO('{"tool":"close"}\n{"tool":"list_exchanges"}\n'))
    assert main(["session"]) == 2
    rejected, listing = map(json.loads, capsys.readouterr().out.splitlines())
    assert rejected["error"] and listing["mode"] == "dry-run"
