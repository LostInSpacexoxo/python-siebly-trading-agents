import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
from siebly_sdk import SieblyClient


@pytest.fixture
def client():
    command = [sys.executable, str(Path(__file__).with_name("mock_bridge.py"))]
    with SieblyClient.stdio(command, inherit_env=False) as bridge:
        yield Mock(wraps=bridge)


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    import socket

    connect = socket.socket.connect

    def local_only(sock, address):
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            raise AssertionError("Network disabled in offline Python tests")
        return connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", local_only)
    monkeypatch.setenv("CREWAI_DISABLE_TELEMETRY", "true")
    monkeypatch.setenv("CREWAI_TRACING_ENABLED", "false")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
