from web3 import Web3
from web3.middleware import ExtraDataToPOAMiddleware

from .config import assert_fork_rpc, rpc_url


def connect(url=None, require_fork=False):
    target = assert_fork_rpc(url) if require_fork else (url or rpc_url())
    w3 = Web3(Web3.HTTPProvider(target, request_kwargs={"timeout": 30}))
    w3.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)
    if not w3.is_connected():
        raise RuntimeError(f"Cannot connect to BNB RPC {target}")
    return w3
