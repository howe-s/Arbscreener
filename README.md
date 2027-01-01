# Arbitrage Contract Finder

***Work in progress***

A Flask-based application that detects and analyzes arbitrage opportunities across cryptocurrency trading pairs and decentralized exchange in real-time. 

<!-- ![image](https://github.com/user-attachments/assets/ac8d58c4-5d32-4a73-a79e-5e417c57f4cb) -->


https://github.com/user-attachments/assets/7c92e9a7-4685-47dc-bdd7-7f81f5b96f49 




## Run and test

Use Python 3.12. Create a virtual environment, activate it, then run:

```sh
python -m pip install -r requirements.txt
python app.py
```

Open http://localhost:8080. `PORT` overrides the port. `/health` is the
health endpoint. Run `python -m pytest -q` for the offline regression suite.
The Flask app is the maintained entry point; the Firebase folders and
`old_files` contain earlier experiments.

Search accepts a token or pool address (blank uses the example token).
A pool address is expanded to pairs for that pool's tokens, then results
are limited to routes that include the searched pool. Queries shorter than
two characters are rejected.
Investment is USD. Slippage and fee inputs are fractions: `0.001` means 0.1%.
Results include same-chain two-pool routes and three-pool cycles, sorted by
estimated net profit. Triangles apply slippage and fees on every trade;
two-pool routes use a liquidity-scaled slippage estimate. These are screening
estimates, excluding gas, transfer costs, execution timing, and pool-specific
price impact. The app does not execute trades. API searches are not exhaustive.

Market data uses the public [DEX Screener API](https://docs.dexscreener.com/api/reference)
with bounded request timeouts and retries for rate limits. External failures
return HTTP 502 instead of a successful empty scan. Logs are bounded and
process-local; the log panel is a development aid, not a multi-user audit trail.

Docker uses Python 3.12 and defaults to port 8080. Build with
`docker build -t arbscreener .` and run with
`docker run --rm -p 8080:8080 arbscreener`.

## Profitability dashboard

The dashboard shows estimated proceeds, known costs, net profit and margin.
Scan inputs display fee and slippage as percentages and convert them to the
backend's fractional rates. Expand a route to enter gas/network and
transfer/other costs in USD. Blank costs stay unknown; enter zero explicitly
only when no cost applies. Assumptions reset on a new scan or page reload.

PROFITABLE means entered costs leave a positive return meeting the visible
minimum margin (default 1%). REVIEW means missing economics, break-even, or
margin below the chosen target. NOT PROFITABLE means known costs already
exceed proceeds. All results remain estimates, including green results.
Margin is net profit divided by expected proceeds, not return on investment.
Potential profit includes only cost-complete profitable estimates and is not
an executable total because routes may overlap.

The UI requests `include_unprofitable=true` so loss-making and break-even
routes remain inspectable; existing API callers retain the positive-only
default. Three-pool cycles display their best direction. Run
`node tests/test_frontend.js` for calculation, missing-data, sorting and
HTML-escaping checks, alongside the Python suite.

## BNB Chain fork page

`/bnb` lists single-chain BNB routes from direct pool reads, not DEX Screener.
The app talks to a local Anvil fork (`BNB_RPC_URL`, default
`http://127.0.0.1:8545`). Execution refuses any non-loopback RPC.

RPC choice: fork from `https://bsc-rpc.publicnode.com`. It is free, needs no
API key, supports `eth_getLogs`, and stayed in sync with the official
dataseed. Official `bsc-dataseed` endpoints disable `eth_getLogs`.

Start a fork, then the app:

```sh
anvil --fork-url https://bsc-rpc.publicnode.com --chain-id 31337 --port 8545
python app.py
```

Open http://localhost:8080/bnb. Scan prices PancakeSwap V2/V3 and Biswap
pools through Multicall3, simulates survivors with V2 math and the Pancake
V3 quoter, subtracts gas, and lists only routes above the USD floor.
Approve re-simulates at the latest block, then asks MetaMask or Rabby to
sign. A local fork demo account can submit through Anvil without the app
ever seeing a private key.

`BnbArbExecutor` runs every leg in one transaction and reverts unless the
final start-token balance is at least start + minProfit. Flash execution is
available when the first leg is a V2 pool. Do not deploy this to BNB
mainnet from this repo.

Forge tests: `forge test --fork-url http://127.0.0.1:8545`.
Python fork checks: `BNB_RPC_URL=http://127.0.0.1:8545 python -m pytest -q tests/test_bnb.py tests/test_bnb_fork.py`.
