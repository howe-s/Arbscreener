import os
from urllib.parse import urlparse

# PublicNode is the fork source: free, no API key, supports eth_getLogs,
# and stayed in sync with the official dataseed during this pass.
# Official bsc-dataseed endpoints disable eth_getLogs.
PUBLIC_BSC_RPC = "https://bsc-rpc.publicnode.com"
DEFAULT_FORK_RPC = "http://127.0.0.1:8545"

WBNB = "0xbb4CdB9CBd36B01bD1cBaEBF2De08d9173bc095c"
USDT = "0x55d398326f99059fF775485246999027B3197955"
USDC = "0x8AC76a51cc950d9822D68b83fE1Ad97B32Cd580d"
BUSD = "0xe9e7CEA3DedcA5984780Bafc599bD69ADd087D56"
ETH = "0x2170Ed0880ac9A755fd29B2688956BD959F933F8"
BTCB = "0x7130d2A12B9BCbFAe4f2634d864A1Ee1Ce3Ead9c"
CAKE = "0x0E09FaBB73Bd3Ade0a17ECC321fD13a19e81cE82"

TOKENS = {
    WBNB: {"symbol": "WBNB", "decimals": 18},
    USDT: {"symbol": "USDT", "decimals": 18},
    USDC: {"symbol": "USDC", "decimals": 18},
    BUSD: {"symbol": "BUSD", "decimals": 18},
    ETH: {"symbol": "ETH", "decimals": 18},
    BTCB: {"symbol": "BTCB", "decimals": 18},
    CAKE: {"symbol": "CAKE", "decimals": 18},
}

PANCAKE_V2_FACTORY = "0xcA143Ce32Fe78f1f7019d7d551a6402fC5350c73"
BISWAP_FACTORY = "0x858E3312ed3A876947EA49d572A7C42DE08af7EE"
PANCAKE_V3_FACTORY = "0x0BFbCF9fa4f9C56B0F40a671Ad40E0805A091865"
PANCAKE_V3_QUOTER = "0xB048Bbc1Ee6b733FFfCFb9e9CeF7375518e25997"
MULTICALL3 = "0xcA11bde05977b3631167028862bE2a173976CA11"

V3_FEES = (100, 500, 2500, 10000)
PANCAKE_V2_FEE_BPS = 25

# Anvil unlocked account 0. Used only as a fork demo sender via eth_sendTransaction.
# The app never stores or asks for this account's well-known development key.
FORK_DEMO_ACCOUNT = "0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266"
USDT_WHALE = "0xF977814e90dA44bFA03b6295A0616a897441aceC"

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def rpc_url():
    return os.getenv("BNB_RPC_URL", DEFAULT_FORK_RPC)


def min_profit_usd():
    return float(os.getenv("BNB_MIN_PROFIT_USD", "0.25"))


def trade_usd():
    return float(os.getenv("BNB_TRADE_USD", "1000"))


def stale_after_seconds():
    return int(os.getenv("BNB_STALE_SECONDS", "8"))


def is_loopback_rpc(url=None):
    host = urlparse(url or rpc_url()).hostname or ""
    return host in LOOPBACK_HOSTS


def assert_fork_rpc(url=None):
    target = url or rpc_url()
    if not is_loopback_rpc(target):
        raise RuntimeError(
            "BNB execution is fork/testnet only. Point BNB_RPC_URL at a local Anvil fork."
        )
    return target
