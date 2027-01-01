from unittest.mock import patch

from bnb.amm import biswap_fee_bps, v2_amount_out, v2_price_impact_bps
from bnb.config import assert_fork_rpc, is_loopback_rpc


def test_v2_amount_out_matches_constant_product():
    # 100 in, 1000/1000 reserves, 25 bps fee.
    out = v2_amount_out(100, 1000, 1000, 25)
    assert out == (100 * 9975 * 1000) // (1000 * 10000 + 100 * 9975)
    assert out < 100


def test_price_impact_increases_with_size():
    small = v2_price_impact_bps(10**18, 10**24, 10**24, 25)
    large = v2_price_impact_bps(10**23, 10**24, 10**24, 25)
    assert large > small


def test_biswap_fee_units():
    assert biswap_fee_bps(1) == 10
    assert biswap_fee_bps(2) == 20


def test_execution_refuses_non_loopback_rpc():
    assert is_loopback_rpc("http://127.0.0.1:8545")
    assert not is_loopback_rpc("https://bsc-rpc.publicnode.com")
    try:
        assert_fork_rpc("https://bsc-dataseed.bnbchain.org")
        assert False, "mainnet RPC must be rejected"
    except RuntimeError as exc:
        assert "fork/testnet only" in str(exc)


def test_bnb_page_renders(client=None):
    from app import app
    response = app.test_client().get("/bnb")
    assert response.status_code == 200
    assert b"BNB Chain" in response.data
    assert b"Approve" in response.data


def test_fork_send_rejects_private_keys():
    from app import app
    with patch("bnb.config.assert_fork_rpc", return_value="http://127.0.0.1:8545"):
        response = app.test_client().post("/api/bnb/fork-send", json={
            "from": "0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266",
            "privateKey": "0xabc",
        })
    assert response.status_code == 400
    assert "Private keys" in response.get_json()["error"]
