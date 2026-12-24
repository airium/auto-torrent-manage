import os
import sys
from pathlib import Path

import pytest


@pytest.fixture
def atm_command(monkeypatch):
    """Test the checkout or, when requested, a freshly extracted executable."""
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    binary = os.environ.get("ATM_TEST_EXECUTABLE")
    if binary:
        monkeypatch.delenv("PYTHONPATH", raising=False)
        return [str(Path(binary).resolve())]
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).resolve().parents[1] / "src"))
    return [sys.executable, "-m", "atm"]
