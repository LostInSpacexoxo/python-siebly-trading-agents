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
