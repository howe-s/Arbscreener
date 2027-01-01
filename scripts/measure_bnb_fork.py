"""Sample the local BNB fork and print candidate / stale statistics."""
import json
import time

from bnb.rpc import connect
from bnb.scanner import scan


def main(samples=6, pause=3.0, min_profit=0.25, notional=1000):
    w3 = connect(require_fork=True)
    rows = []
    previous = {}
    for i in range(samples):
        result = scan(w3, min_profit=min_profit, notional_usd=notional)
        current = {route["id"]: route["net_profit_usd"] for route in result["routes"]}
        stale = 0
        reverted = 0
        if previous:
            for route_id, profit in previous.items():
                if route_id not in current:
                    stale += 1
                    reverted += 1
                elif current[route_id] < min_profit:
                    stale += 1
        rows.append({
            "sample": i + 1,
            "block": result["block_number"],
            "candidates": result["candidates"],
            "simulated": result["simulated"],
            "cleared": result["cleared"],
            "best_net_usd": result["best_net_usd"],
            "best_local_gross_usd": result.get("best_local_gross_usd"),
            "elapsed_ms": result["elapsed_ms"],
            "went_stale_or_reverted": stale,
            "previous_cleared": len(previous),
        })
        previous = current
        if i + 1 < samples:
            time.sleep(pause)
    print(json.dumps(rows, indent=2))


if __name__ == "__main__":
    main()
