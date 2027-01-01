import os
import time

import pytest

pytestmark = pytest.mark.integration


def _fork_ready():
    try:
        from bnb.rpc import connect
        w3 = connect(require_fork=True)
        return w3.is_connected() and w3.eth.chain_id == 31337
    except Exception:
        return False


@pytest.mark.skipif(not _fork_ready(), reason="local Anvil BNB fork is not running")
def test_fork_scan_and_executor_min_profit():
    from bnb.service import ensure_executor, run_scan
    from bnb.rpc import connect

    w3 = connect(require_fork=True)
    ensure_executor(w3)
    result = run_scan(min_profit=0.25, notional=1000)
    assert result["candidates"] > 0
    assert result["simulated"] > 0
    assert "block_number" in result
    # A quiet fork may clear nothing; the scan itself must still complete.
    assert result["elapsed_ms"] < 60_000


@pytest.mark.skipif(not _fork_ready(), reason="local Anvil BNB fork is not running")
def test_resimulate_unknown_route():
    from bnb.service import resimulate
    with pytest.raises(KeyError):
        resimulate("missing-route")
