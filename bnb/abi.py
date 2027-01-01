EXECUTOR_ABI = [
    {
        "type": "function",
        "name": "execute",
        "stateMutability": "nonpayable",
        "inputs": [
            {
                "name": "legs",
                "type": "tuple[]",
                "components": [
                    {"name": "pool", "type": "address"},
                    {"name": "kind", "type": "uint8"},
                    {"name": "tokenIn", "type": "address"},
                    {"name": "tokenOut", "type": "address"},
                    {"name": "feeBps", "type": "uint16"},
                ],
            },
            {"name": "amountIn", "type": "uint256"},
            {"name": "minProfit", "type": "uint256"},
        ],
        "outputs": [{"name": "profit", "type": "uint256"}],
    },
    {
        "type": "function",
        "name": "executeFlash",
        "stateMutability": "nonpayable",
        "inputs": [
            {
                "name": "legs",
                "type": "tuple[]",
                "components": [
                    {"name": "pool", "type": "address"},
                    {"name": "kind", "type": "uint8"},
                    {"name": "tokenIn", "type": "address"},
                    {"name": "tokenOut", "type": "address"},
                    {"name": "feeBps", "type": "uint16"},
                ],
            },
            {"name": "amountBorrow", "type": "uint256"},
            {"name": "minProfit", "type": "uint256"},
        ],
        "outputs": [{"name": "profit", "type": "uint256"}],
    },
]

ERC20_ABI = [
    {"type": "function", "name": "balanceOf", "stateMutability": "view",
     "inputs": [{"name": "account", "type": "address"}],
     "outputs": [{"name": "", "type": "uint256"}]},
    {"type": "function", "name": "approve", "stateMutability": "nonpayable",
     "inputs": [{"name": "spender", "type": "address"}, {"name": "amount", "type": "uint256"}],
     "outputs": [{"name": "", "type": "bool"}]},
    {"type": "function", "name": "transfer", "stateMutability": "nonpayable",
     "inputs": [{"name": "to", "type": "address"}, {"name": "amount", "type": "uint256"}],
     "outputs": [{"name": "", "type": "bool"}]},
    {"type": "function", "name": "allowance", "stateMutability": "view",
     "inputs": [{"name": "owner", "type": "address"}, {"name": "spender", "type": "address"}],
     "outputs": [{"name": "", "type": "uint256"}]},
    {"type": "function", "name": "decimals", "stateMutability": "view",
     "inputs": [], "outputs": [{"name": "", "type": "uint8"}]},
]
