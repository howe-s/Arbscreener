import json
import os
import time
from pathlib import Path

from web3 import Web3

from .abi import ERC20_ABI, EXECUTOR_ABI
from .config import (
    FORK_DEMO_ACCOUNT,
    USDT,
    USDT_WHALE,
    assert_fork_rpc,
    is_loopback_rpc,
    min_profit_usd,
    rpc_url,
    stale_after_seconds,
    trade_usd,
)
from .rpc import connect
from .scanner import scan

ROOT = Path(__file__).resolve().parent.parent
ARTIFACT = ROOT / "contracts" / "out" / "BnbArbExecutor.sol" / "BnbArbExecutor.json"
DEPLOYMENT = ROOT / "bnb" / "deployment.json"

_cache = {"scan": None, "routes": {}}


def status():
    w3 = connect()
    deployment = load_deployment()
    return {
        "rpc": rpc_url(),
        "fork": is_loopback_rpc(),
        "chain_id": w3.eth.chain_id,
        "block_number": w3.eth.block_number,
        "executor": deployment.get("address") if deployment else None,
        "min_profit_usd": min_profit_usd(),
        "trade_usd": trade_usd(),
        "stale_after_seconds": stale_after_seconds(),
        "demo_account": FORK_DEMO_ACCOUNT if is_loopback_rpc() else None,
        "execution": "fork-only",
    }


def load_deployment():
    if DEPLOYMENT.exists():
        return json.loads(DEPLOYMENT.read_text())
    return None


def save_deployment(address, tx_hash):
    DEPLOYMENT.write_text(json.dumps({"address": address, "tx_hash": tx_hash}, indent=2))


def ensure_executor(w3=None):
    assert_fork_rpc()
    w3 = w3 or connect(require_fork=True)
    current = load_deployment()
    if current and w3.eth.get_code(_cs(current["address"])):
        usdt = w3.eth.contract(address=_cs(USDT), abi=ERC20_ABI)
        if usdt.functions.balanceOf(_cs(FORK_DEMO_ACCOUNT)).call() < 10_000 * 10**18:
            _fund_demo_account(w3)
        return current["address"]
    artifact = json.loads(ARTIFACT.read_text())
    acct = _cs(FORK_DEMO_ACCOUNT)
    contract = w3.eth.contract(abi=artifact["abi"], bytecode=artifact["bytecode"]["object"])
    tx_hash = contract.constructor().transact({"from": acct})
    receipt = w3.eth.wait_for_transaction_receipt(tx_hash)
    address = receipt["contractAddress"]
    save_deployment(address, tx_hash.hex())
    _fund_demo_account(w3)
    return address


def _fund_demo_account(w3):
    """Give the fork demo account USDT from a whale. Fork only."""
    assert_fork_rpc()
    whale = _cs(USDT_WHALE)
    demo = _cs(FORK_DEMO_ACCOUNT)
    usdt = w3.eth.contract(address=_cs(USDT), abi=ERC20_ABI)
    w3.provider.make_request("anvil_impersonateAccount", [whale])
    w3.provider.make_request("anvil_setBalance", [whale, hex(10**20)])
    amount = 50_000 * 10**18
    tx = usdt.functions.transfer(demo, amount).transact({"from": whale})
    w3.eth.wait_for_transaction_receipt(tx)
    w3.provider.make_request("anvil_stopImpersonatingAccount", [whale])


def run_scan(min_profit=None, notional=None):
    w3 = connect()
    result = scan(w3, min_profit=min_profit, notional_usd=notional)
    _cache["scan"] = result
    _cache["routes"] = {route["id"]: route for route in result["routes"]}
    # Keep near-miss proofs so Approve can re-simulate a route that just went stale.
    for route in result.get("top_simulated", []):
        _cache["routes"].setdefault(route["id"], route)
    return result


def get_route(route_id):
    return _cache["routes"].get(route_id)


def resimulate(route_id, min_profit=None):
    route = get_route(route_id)
    if not route:
        raise KeyError("Unknown route. Scan again.")
    w3 = connect()
    latest = scan(w3, min_profit=min_profit if min_profit is not None else route["min_profit_usd"],
                  notional_usd=route["amount_in_usd"])
    match = next((row for row in latest["routes"] if row["id"] == route_id), None)
    if match is None:
        # Recompute this exact path even if it fell below the list threshold.
        from .scanner import load_pool_state, discover_pools, simulate_route, token_usd_price
        pools = {p["address"]: p for p in load_pool_state(w3, discover_pools(w3))}
        prices = token_usd_price(w3, list(pools.values()))
        path = []
        for leg in route["legs"]:
            pool = pools.get(Web3.to_checksum_address(leg["pool"]))
            if not pool:
                raise RuntimeError("A pool in this route is no longer readable.")
            path.append(pool)
        proof = simulate_route(
            w3,
            (route["kind"], route["start_token"], path),
            prices,
            int(route["amount_in"]),
        )
        if not proof:
            return {"ok": False, "reason": "Route no longer simulates.", "route": None, "scan": latest}
        start = Web3.to_checksum_address(route["start_token"])
        price = prices[start]
        gas_units = 180_000 + 90_000 * len(proof["legs"])
        gas_usd = gas_units * w3.eth.gas_price / 1e18 * prices.get(Web3.to_checksum_address(
            "0xbb4CdB9CBd36B01bD1cBaEBF2De08d9173bc095c"), 0)
        gross_usd = (proof["gross_profit_wei"] / 1e18) * price
        proof.update({
            "id": route_id,
            "block_number": w3.eth.block_number,
            "simulated_at": time.time(),
            "amount_in_usd": route["amount_in_usd"],
            "gross_profit_usd": gross_usd,
            "gas_units": gas_units,
            "gas_usd": gas_usd,
            "net_profit_usd": gross_usd - gas_usd,
            "min_profit_usd": route["min_profit_usd"],
            "start_price_usd": price,
        })
        match = proof
    _cache["routes"][route_id] = match
    threshold = float(min_profit if min_profit is not None else match["min_profit_usd"])
    ok = match["net_profit_usd"] >= threshold
    return {
        "ok": ok,
        "reason": None if ok else "Re-simulation no longer clears the profit threshold.",
        "route": match,
        "scan": {"block_number": latest["block_number"], "cleared": latest["cleared"]},
    }


def build_execution(route, account, use_flash=False):
    assert_fork_rpc()
    w3 = connect(require_fork=True)
    executor = ensure_executor(w3)
    account = _cs(account)
    legs = []
    for leg in route["legs"]:
        legs.append((
            _cs(leg["pool"]),
            1 if leg["kind"] == "v3" else 0,
            _cs(leg["token_in"]),
            _cs(leg["token_out"]),
            int(leg["fee_bps"] if leg["kind"] == "v2" else 0),
        ))
    amount_in = int(route["amount_in"])
    # Floor minProfit in start-token wei from the USD threshold, minus a 1 wei cushion.
    min_profit_usd_value = float(route["min_profit_usd"])
    price = float(route["start_price_usd"])
    min_profit = max(1, int(min_profit_usd_value / price * 1e18) - 1)
    contract = w3.eth.contract(address=_cs(executor), abi=EXECUTOR_ABI)
    if use_flash and route["legs"][0]["kind"] == "v2":
        fn = contract.functions.executeFlash(legs, amount_in, min_profit)
    else:
        fn = contract.functions.execute(legs, amount_in, min_profit)
    tx = fn.build_transaction({
        "from": account,
        "nonce": w3.eth.get_transaction_count(account),
        "chainId": w3.eth.chain_id,
        "gas": 1_200_000,
        "gasPrice": w3.eth.gas_price,
    })
    token = w3.eth.contract(address=_cs(route["start_token"]), abi=ERC20_ABI)
    allowance = token.functions.allowance(account, _cs(executor)).call()
    approve_tx = None
    if not use_flash and allowance < amount_in:
        approve_tx = token.functions.approve(_cs(executor), 2**256 - 1).build_transaction({
            "from": account,
            "nonce": w3.eth.get_transaction_count(account),
            "chainId": w3.eth.chain_id,
            "gas": 80_000,
            "gasPrice": w3.eth.gas_price,
        })
    return {
        "executor": executor,
        "chain_id": w3.eth.chain_id,
        "min_profit_wei": str(min_profit),
        "use_flash": bool(use_flash and route["legs"][0]["kind"] == "v2"),
        "approve": _tx_payload(approve_tx) if approve_tx else None,
        "execute": _tx_payload(tx),
        "account": account,
    }


def _tx_payload(tx):
    return {
        "from": tx["from"],
        "to": tx["to"],
        "data": tx["data"] if isinstance(tx["data"], str) else Web3.to_hex(tx["data"]),
        "gas": hex(tx["gas"]),
        "gasPrice": hex(tx["gasPrice"]),
        "chainId": tx["chainId"],
        "nonce": hex(tx["nonce"]),
        "value": "0x0",
    }


def _cs(addr):
    return Web3.to_checksum_address(addr)
