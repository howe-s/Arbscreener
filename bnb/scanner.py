import time
from eth_abi import decode, encode
from web3 import Web3

from .amm import biswap_fee_bps, v2_amount_out, v2_price_impact_bps
from .config import (
    BISWAP_FACTORY,
    BTCB,
    BUSD,
    CAKE,
    ETH,
    MULTICALL3,
    PANCAKE_V2_FACTORY,
    PANCAKE_V2_FEE_BPS,
    PANCAKE_V3_FACTORY,
    PANCAKE_V3_QUOTER,
    TOKENS,
    USDC,
    USDT,
    V3_FEES,
    WBNB,
    min_profit_usd,
    trade_usd,
)

GET_PAIR = Web3.keccak(text="getPair(address,address)")[:4]
GET_POOL = Web3.keccak(text="getPool(address,address,uint24)")[:4]
GET_RESERVES = Web3.keccak(text="getReserves()")[:4]
TOKEN0 = Web3.keccak(text="token0()")[:4]
TOKEN1 = Web3.keccak(text="token1()")[:4]
SWAP_FEE = Web3.keccak(text="swapFee()")[:4]
SLOT0 = Web3.keccak(text="slot0()")[:4]
LIQUIDITY = Web3.keccak(text="liquidity()")[:4]
QUOTE_V3 = bytes.fromhex("c6a5026a")
AGGREGATE3 = bytes.fromhex("82ad56cb")

WATCHED = [WBNB, USDT, USDC, BUSD, ETH, BTCB, CAKE]


def _cs(addr):
    return Web3.to_checksum_address(addr)


def _call(w3, to, data, block="latest"):
    return w3.eth.call({"to": _cs(to), "data": data}, block_identifier=block)


def multicall(w3, calls, block="latest"):
    """calls: list of (target, data_bytes). Returns list of (success, returndata)."""
    payload = [(_cs(target), True, data) for target, data in calls]
    encoded = encode(["(address,bool,bytes)[]"], [payload])
    raw = _call(w3, MULTICALL3, AGGREGATE3 + encoded, block=block)
    (results,) = decode(["(bool,bytes)[]"], raw)
    return results


def discover_pools(w3, block="latest"):
    calls = []
    meta = []
    tokens = [_cs(t) for t in WATCHED]
    for i, a in enumerate(tokens):
        for b in tokens[i + 1 :]:
            pair_data = GET_PAIR + encode(["address", "address"], [a, b])
            calls.append((PANCAKE_V2_FACTORY, pair_data))
            meta.append(("pancake-v2", a, b, PANCAKE_V2_FEE_BPS, 0))
            calls.append((BISWAP_FACTORY, pair_data))
            meta.append(("biswap-v2", a, b, None, 0))
            for fee in V3_FEES:
                pool_data = GET_POOL + encode(["address", "address", "uint24"], [a, b, fee])
                calls.append((PANCAKE_V3_FACTORY, pool_data))
                meta.append(("pancake-v3", a, b, fee, 1))

    results = multicall(w3, calls, block=block)
    pools = []
    for (success, data), info in zip(results, meta):
        if not success or len(data) < 32:
            continue
        address = decode(["address"], data)[0]
        if int(address, 16) == 0:
            continue
        dex, token_a, token_b, fee, kind = info
        pools.append({
            "address": _cs(address),
            "dex": dex,
            "kind": kind,
            "token_a": token_a,
            "token_b": token_b,
            "fee": fee,
        })
    return pools


def load_pool_state(w3, pools, block="latest"):
    calls = []
    index = []
    for pool in pools:
        addr = pool["address"]
        calls.append((addr, TOKEN0))
        index.append((pool, "token0"))
        calls.append((addr, TOKEN1))
        index.append((pool, "token1"))
        if pool["kind"] == 0:
            calls.append((addr, GET_RESERVES))
            index.append((pool, "reserves"))
            if pool["dex"] == "biswap-v2":
                calls.append((addr, SWAP_FEE))
                index.append((pool, "swapFee"))
        else:
            calls.append((addr, SLOT0))
            index.append((pool, "slot0"))
            calls.append((addr, LIQUIDITY))
            index.append((pool, "liquidity"))

    results = multicall(w3, calls, block=block)
    loaded = {pool["address"]: dict(pool) for pool in pools}
    for (success, data), (pool, field) in zip(results, index):
        if not success:
            loaded[pool["address"]]["ok"] = False
            continue
        item = loaded[pool["address"]]
        item.setdefault("ok", True)
        if field in ("token0", "token1"):
            item[field] = _cs(decode(["address"], data)[0])
        elif field == "reserves":
            r0, r1, _ = decode(["uint112", "uint112", "uint32"], data)
            item["reserve0"] = int(r0)
            item["reserve1"] = int(r1)
        elif field == "swapFee":
            item["fee"] = biswap_fee_bps(decode(["uint32"], data)[0])
        elif field == "slot0":
            item["sqrtPriceX96"] = int(decode(
                ["uint160", "int24", "uint16", "uint16", "uint16", "uint32", "bool"], data
            )[0])
        elif field == "liquidity":
            item["liquidity"] = int(decode(["uint128"], data)[0])

    ready = []
    for pool in loaded.values():
        if not pool.get("ok"):
            continue
        if pool["kind"] == 0:
            if pool.get("reserve0", 0) <= 0 or pool.get("reserve1", 0) <= 0:
                continue
            if pool["fee"] is None:
                pool["fee"] = PANCAKE_V2_FEE_BPS
        else:
            if pool.get("liquidity", 0) <= 0 or pool.get("sqrtPriceX96", 0) <= 0:
                continue
        ready.append(pool)
    return ready


def token_usd_price(w3, pools, block="latest"):
    prices = {USDT: 1.0, USDC: 1.0, BUSD: 1.0}
    # Prefer Pancake V2 WBNB/USDT for BNB.
    for pool in pools:
        tokens = {pool["token0"], pool["token1"]}
        if pool["kind"] == 0 and tokens == {_cs(WBNB), _cs(USDT)} and pool["dex"] == "pancake-v2":
            if pool["token0"] == _cs(WBNB):
                prices[_cs(WBNB)] = (pool["reserve1"] / 1e18) / (pool["reserve0"] / 1e18)
            else:
                prices[_cs(WBNB)] = (pool["reserve0"] / 1e18) / (pool["reserve1"] / 1e18)
            break
    bnb = prices.get(_cs(WBNB), 0)
    for token in (_cs(ETH), _cs(BTCB), _cs(CAKE)):
        for pool in pools:
            tokens = {pool["token0"], pool["token1"]}
            if pool["kind"] != 0 or _cs(WBNB) not in tokens or token not in tokens:
                continue
            if pool["token0"] == token:
                px_bnb = (pool["reserve1"] / 1e18) / (pool["reserve0"] / 1e18)
            else:
                px_bnb = (pool["reserve0"] / 1e18) / (pool["reserve1"] / 1e18)
            prices[token] = px_bnb * bnb
            break
    return prices


def v3_virtual_reserves(pool):
    """Within-tick constant-product reserves from slot0 and liquidity."""
    sqrt_p = pool["sqrtPriceX96"] / 2**96
    liquidity = pool["liquidity"]
    if sqrt_p <= 0 or liquidity <= 0:
        return 0, 0
    reserve0 = int(liquidity / sqrt_p)
    reserve1 = int(liquidity * sqrt_p)
    return reserve0, reserve1


def quote_leg(w3, pool, token_in, amount_in, block="latest", exact=True):
    token_in = _cs(token_in)
    token_out = pool["token1"] if token_in == pool["token0"] else pool["token0"]
    if pool["kind"] == 0:
        reserve_in = pool["reserve0"] if token_in == pool["token0"] else pool["reserve1"]
        reserve_out = pool["reserve1"] if token_in == pool["token0"] else pool["reserve0"]
        amount_out = v2_amount_out(amount_in, reserve_in, reserve_out, pool["fee"])
        impact = v2_price_impact_bps(amount_in, reserve_in, reserve_out, pool["fee"])
        fee_amount = amount_in * pool["fee"] // 10_000
        return {
            "token_out": token_out,
            "amount_out": amount_out,
            "fee_amount": fee_amount,
            "fee_bps": pool["fee"],
            "price_impact_bps": impact,
            "slippage_bps": impact,
        }

    fee_bps = max(1, int(pool["fee"]) // 100)
    fee_amount = amount_in * int(pool["fee"]) // 1_000_000
    if not exact:
        reserve0, reserve1 = v3_virtual_reserves(pool)
        reserve_in = reserve0 if token_in == pool["token0"] else reserve1
        reserve_out = reserve1 if token_in == pool["token0"] else reserve0
        amount_out = v2_amount_out(amount_in, reserve_in, reserve_out, fee_bps)
        impact = v2_price_impact_bps(amount_in, reserve_in, reserve_out, fee_bps)
        return {
            "token_out": token_out,
            "amount_out": amount_out,
            "fee_amount": fee_amount,
            "fee_bps": fee_bps,
            "price_impact_bps": impact,
            "slippage_bps": impact,
        }

    params = encode(
        ["(address,address,uint256,uint24,uint160)"],
        [(token_in, token_out, amount_in, int(pool["fee"]), 0)],
    )
    raw = _call(w3, PANCAKE_V3_QUOTER, QUOTE_V3 + params, block=block)
    amount_out, sqrt_after, _, gas_est = decode(["uint256", "uint160", "uint32", "uint256"], raw)
    tiny = max(amount_in // 1000, 1)
    tiny_raw = _call(
        w3,
        PANCAKE_V3_QUOTER,
        QUOTE_V3 + encode(["(address,address,uint256,uint24,uint160)"], [(token_in, token_out, tiny, int(pool["fee"]), 0)]),
        block=block,
    )
    tiny_out = decode(["uint256", "uint160", "uint32", "uint256"], tiny_raw)[0]
    ideal = tiny_out * amount_in // tiny if tiny else 0
    impact = 0 if ideal == 0 else max(0, ideal - int(amount_out)) * 10_000 // ideal
    return {
        "token_out": token_out,
        "amount_out": int(amount_out),
        "fee_amount": fee_amount,
        "fee_bps": fee_bps,
        "price_impact_bps": impact,
        "slippage_bps": impact,
        "quoter_gas": int(gas_est),
        "sqrt_after": int(sqrt_after),
    }


def _pair_label(pool):
    a = TOKENS[pool["token0"]]["symbol"] if pool["token0"] in TOKENS else pool["token0"][:8]
    b = TOKENS[pool["token1"]]["symbol"] if pool["token1"] in TOKENS else pool["token1"][:8]
    return f"{a}/{b}"


def _enumerate_routes(pools):
    by_pair = {}
    by_token = {}
    for pool in pools:
        key = tuple(sorted([pool["token0"], pool["token1"]]))
        by_pair.setdefault(key, []).append(pool)
        by_token.setdefault(pool["token0"], []).append(pool)
        by_token.setdefault(pool["token1"], []).append(pool)

    routes = []
    for pair_pools in by_pair.values():
        if len(pair_pools) < 2:
            continue
        for i, p in enumerate(pair_pools):
            for q in pair_pools[i + 1 :]:
                for start in (p["token0"], p["token1"]):
                    routes.append(("two-pool", start, [p, q]))
                    routes.append(("two-pool", start, [q, p]))

    tokens = list(by_token)
    seen = set()
    for a in tokens:
        for p in by_token[a]:
            b = p["token1"] if p["token0"] == a else p["token0"]
            for q in by_token.get(b, []):
                c = q["token1"] if q["token0"] == b else q["token0"]
                if c in (a, b):
                    continue
                for r in by_token.get(c, []):
                    other = r["token1"] if r["token0"] == c else r["token0"]
                    if other != a:
                        continue
                    pools = (p["address"], q["address"], r["address"])
                    if len(set(pools)) < 3:
                        continue
                    # Keep one rotation per direction: start at the lowest token address.
                    start = min(a, b, c)
                    key = (start, pools)
                    if a != start or key in seen:
                        continue
                    seen.add(key)
                    routes.append(("three-pool", a, [p, q, r]))
                    routes.append(("three-pool", a, [r, q, p]))
                    seen.add((start, (r["address"], q["address"], p["address"])))
    return routes


def simulate_route(w3, route, prices, amount_in, block="latest", exact=True):
    kind, start, pools = route
    start = _cs(start)
    amount = amount_in
    legs = []
    token = start
    for pool in pools:
        quote = quote_leg(w3, pool, token, amount, block=block, exact=exact)
        if quote["amount_out"] <= 0:
            return None
        legs.append({
            "dex": pool["dex"],
            "pair": _pair_label(pool),
            "pool": pool["address"],
            "kind": "v3" if pool["kind"] == 1 else "v2",
            "token_in": token,
            "token_in_symbol": TOKENS[token]["symbol"],
            "token_out": quote["token_out"],
            "token_out_symbol": TOKENS[quote["token_out"]]["symbol"],
            "amount_in": str(amount),
            "amount_out": str(quote["amount_out"]),
            "amount_in_human": amount / 10 ** TOKENS[token]["decimals"],
            "amount_out_human": quote["amount_out"] / 10 ** TOKENS[quote["token_out"]]["decimals"],
            "fee_bps": quote["fee_bps"],
            "fee_amount": str(quote["fee_amount"]),
            "fee_human": quote["fee_amount"] / 10 ** TOKENS[token]["decimals"],
            "price_impact_bps": quote["price_impact_bps"],
            "slippage_bps": quote["slippage_bps"],
        })
        token = quote["token_out"]
        amount = quote["amount_out"]
    if token != start:
        return None
    return {
        "kind": kind,
        "start_token": start,
        "start_symbol": TOKENS[start]["symbol"],
        "amount_in": str(amount_in),
        "amount_out": str(amount),
        "legs": legs,
        "gross_profit_wei": amount - amount_in,
    }


def scan(w3, min_profit=None, notional_usd=None, block="latest"):
    started = time.time()
    block_number = w3.eth.block_number if block == "latest" else int(block)
    discovered = discover_pools(w3, block=block)
    pools = load_pool_state(w3, discovered, block=block)
    prices = token_usd_price(w3, pools, block=block)
    gas_price = w3.eth.gas_price
    bnb_usd = prices.get(_cs(WBNB), 0) or 0
    threshold = min_profit_usd() if min_profit is None else float(min_profit)
    notional = trade_usd() if notional_usd is None else float(notional_usd)

    candidates = _enumerate_routes(pools)
    simulated = []
    cleared = []
    screened = []
    local_simulated = 0
    local_best = None
    for route in candidates:
        start = _cs(route[1])
        price = prices.get(start)
        if not price:
            continue
        amount_in = int(notional / price * 10 ** TOKENS[start]["decimals"])
        if amount_in <= 0:
            continue
        try:
            local = simulate_route(w3, route, prices, amount_in, block=block, exact=False)
        except Exception:
            continue
        if not local:
            continue
        local_simulated += 1
        local_gross = (local["gross_profit_wei"] / 10 ** TOKENS[start]["decimals"]) * price
        if local_best is None or local_gross > local_best:
            local_best = local_gross
        # Keep a buffer so V3 tick crossings are not dropped before the quoter pass.
        if local_gross >= threshold - 1.0:
            screened.append((route, amount_in, local_gross))

    screened.sort(key=lambda item: item[2], reverse=True)
    for route, amount_in, _ in screened[:80]:
        start = _cs(route[1])
        price = prices[start]
        try:
            proof = simulate_route(w3, route, prices, amount_in, block=block, exact=True)
        except Exception:
            continue
        if not proof:
            continue
        simulated.append(proof)
        gas_units = 180_000 + 90_000 * len(proof["legs"])
        gas_bnb = gas_units * gas_price / 1e18
        gas_usd = gas_bnb * bnb_usd
        gross_usd = (proof["gross_profit_wei"] / 10 ** TOKENS[start]["decimals"]) * price
        net_usd = gross_usd - gas_usd
        proof.update({
            "id": f"{proof['kind']}:{start}:{'-'.join(leg['pool'] for leg in proof['legs'])}",
            "block_number": block_number,
            "simulated_at": time.time(),
            "amount_in_usd": notional,
            "gross_profit_usd": gross_usd,
            "gas_units": gas_units,
            "gas_price_wei": int(gas_price),
            "gas_usd": gas_usd,
            "net_profit_usd": net_usd,
            "min_profit_usd": threshold,
            "bnb_usd": bnb_usd,
            "start_price_usd": price,
        })
        if net_usd >= threshold:
            cleared.append(proof)

    cleared.sort(key=lambda row: row["net_profit_usd"], reverse=True)
    return {
        "block_number": block_number,
        "scanned_at": time.time(),
        "elapsed_ms": int((time.time() - started) * 1000),
        "pools": len(pools),
        "candidates": len(candidates),
        "simulated": local_simulated,
        "quoter_verified": len(simulated),
        "cleared": len(cleared),
        "best_local_gross_usd": local_best,
        "min_profit_usd": threshold,
        "trade_usd": notional,
        "bnb_usd": bnb_usd,
        "gas_price_wei": int(gas_price),
        "routes": cleared,
        "best_net_usd": cleared[0]["net_profit_usd"] if cleared else (
            max((p.get("net_profit_usd", float("-inf")) for p in simulated), default=None)
        ),
        "top_simulated": sorted(simulated, key=lambda row: row.get("net_profit_usd", float("-inf")), reverse=True)[:5],
    }
