// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

interface IERC20 {
    function balanceOf(address account) external view returns (uint256);
    function transfer(address to, uint256 amount) external returns (bool);
    function transferFrom(address from, address to, uint256 amount) external returns (bool);
}

interface IV2Pair {
    function token0() external view returns (address);
    function token1() external view returns (address);
    function getReserves() external view returns (uint112 reserve0, uint112 reserve1, uint32 blockTimestampLast);
    function swap(uint256 amount0Out, uint256 amount1Out, address to, bytes calldata data) external;
}

interface IPancakeV3Pool {
    function token0() external view returns (address);
    function token1() external view returns (address);
    function swap(
        address recipient,
        bool zeroForOne,
        int256 amountSpecified,
        uint160 sqrtPriceLimitX96,
        bytes calldata data
    ) external returns (int256 amount0, int256 amount1);
}

/// @notice Atomic BNB Chain arb executor. Reverts unless the start token
/// balance after all legs is at least start + minProfit.
contract BnbArbExecutor {
    uint8 public constant KIND_V2 = 0;
    uint8 public constant KIND_V3 = 1;

    uint160 private constant MIN_SQRT_RATIO = 4295128739 + 1;
    uint160 private constant MAX_SQRT_RATIO = 1461446703485210103287273052203988822378723970342 - 1;

    struct Leg {
        address pool;
        uint8 kind;
        address tokenIn;
        address tokenOut;
        uint16 feeBps;
    }

    address public immutable owner;
    address private lockedPool;
    bytes private callbackData;

    error BadLegs();
    error BadCallback();
    error MinProfit(uint256 received, uint256 required);
    error TransferFailed();

    constructor() {
        owner = msg.sender;
    }

    function execute(
        Leg[] calldata legs,
        uint256 amountIn,
        uint256 minProfit
    ) external returns (uint256 profit) {
        if (legs.length < 2 || legs.length > 3 || amountIn == 0) revert BadLegs();
        address startToken = legs[0].tokenIn;
        uint256 beforeBal = IERC20(startToken).balanceOf(address(this));
        _pull(startToken, msg.sender, amountIn);
        _run(legs, amountIn);
        uint256 endBal = IERC20(startToken).balanceOf(address(this));
        if (endBal < beforeBal + amountIn + minProfit) {
            revert MinProfit(endBal - beforeBal, amountIn + minProfit);
        }
        profit = endBal - beforeBal - amountIn;
        _push(startToken, msg.sender, endBal - beforeBal);
    }

    /// @notice Flash-swap the first V2 pool so the caller does not need start capital.
    function executeFlash(
        Leg[] calldata legs,
        uint256 amountBorrow,
        uint256 minProfit
    ) external returns (uint256 profit) {
        if (legs.length < 2 || legs.length > 3 || amountBorrow == 0) revert BadLegs();
        if (legs[0].kind != KIND_V2) revert BadLegs();

        address startToken = legs[0].tokenIn;
        uint256 startBal = IERC20(startToken).balanceOf(address(this));

        IV2Pair pair = IV2Pair(legs[0].pool);
        bool borrowToken1 = legs[0].tokenOut == pair.token1();
        if (legs[0].tokenOut != (borrowToken1 ? pair.token1() : pair.token0())) revert BadLegs();

        lockedPool = legs[0].pool;
        callbackData = abi.encode(legs, amountBorrow, startToken);
        pair.swap(borrowToken1 ? 0 : amountBorrow, borrowToken1 ? amountBorrow : 0, address(this), hex"01");
        lockedPool = address(0);
        callbackData = "";

        uint256 endBal = IERC20(startToken).balanceOf(address(this));
        if (endBal < startBal + minProfit) revert MinProfit(endBal - startBal, minProfit);
        profit = endBal - startBal;
        if (profit > 0) _push(startToken, msg.sender, profit);
    }

    function pancakeCall(address, uint256, uint256, bytes calldata) external {
        _flashCallback();
    }

    function uniswapV2Call(address, uint256, uint256, bytes calldata) external {
        _flashCallback();
    }

    function BiswapCall(address, uint256, uint256, bytes calldata) external {
        _flashCallback();
    }

    function pancakeV3SwapCallback(int256 amount0Delta, int256 amount1Delta, bytes calldata data) external {
        if (msg.sender != lockedPool) revert BadCallback();
        (address tokenIn,) = abi.decode(data, (address, uint256));
        uint256 pay = amount0Delta > 0 ? uint256(amount0Delta) : uint256(amount1Delta);
        if (pay == 0) revert BadCallback();
        _push(tokenIn, msg.sender, pay);
    }

    function _flashCallback() internal {
        if (msg.sender != lockedPool) revert BadCallback();
        (Leg[] memory legs, uint256 amountBorrow, address startToken) =
            abi.decode(callbackData, (Leg[], uint256, address));

        uint256 amount = amountBorrow;
        for (uint256 i = 1; i < legs.length; i++) {
            amount = _swapLeg(legs[i], amount);
        }

        uint256 repay = _v2RepayAmount(legs[0], amountBorrow);
        if (amount < repay) revert MinProfit(amount, repay);
        _push(startToken, legs[0].pool, repay);
    }

    function _run(Leg[] calldata legs, uint256 amountIn) internal {
        uint256 amount = amountIn;
        for (uint256 i = 0; i < legs.length; i++) {
            amount = _swapLegCalldata(legs[i], amount);
        }
    }

    function _swapLegCalldata(Leg calldata leg, uint256 amountIn) internal returns (uint256) {
        return _swapLeg(leg, amountIn);
    }

    function _swapLeg(Leg memory leg, uint256 amountIn) internal returns (uint256 amountOut) {
        if (leg.kind == KIND_V2) {
            IV2Pair pair = IV2Pair(leg.pool);
            (uint112 r0, uint112 r1,) = pair.getReserves();
            bool inIs0 = leg.tokenIn == pair.token0();
            uint256 reserveIn = inIs0 ? uint256(r0) : uint256(r1);
            uint256 reserveOut = inIs0 ? uint256(r1) : uint256(r0);
            amountOut = _getAmountOut(amountIn, reserveIn, reserveOut, leg.feeBps);
            _push(leg.tokenIn, leg.pool, amountIn);
            pair.swap(inIs0 ? 0 : amountOut, inIs0 ? amountOut : 0, address(this), "");
        } else if (leg.kind == KIND_V3) {
            IPancakeV3Pool pool = IPancakeV3Pool(leg.pool);
            bool zeroForOne = leg.tokenIn == pool.token0();
            lockedPool = leg.pool;
            (int256 amount0, int256 amount1) = pool.swap(
                address(this),
                zeroForOne,
                int256(amountIn),
                zeroForOne ? MIN_SQRT_RATIO : MAX_SQRT_RATIO,
                abi.encode(leg.tokenIn, amountIn)
            );
            lockedPool = address(0);
            int256 received = zeroForOne ? amount1 : amount0;
            amountOut = uint256(-received);
        } else {
            revert BadLegs();
        }
    }

    function _v2RepayAmount(Leg memory leg, uint256 amountOut) internal view returns (uint256) {
        IV2Pair pair = IV2Pair(leg.pool);
        (uint112 r0, uint112 r1,) = pair.getReserves();
        bool outIs0 = leg.tokenOut == pair.token0();
        uint256 reserveOut = outIs0 ? uint256(r0) : uint256(r1);
        uint256 reserveIn = outIs0 ? uint256(r1) : uint256(r0);
        uint256 feeFactor = 10000 - uint256(leg.feeBps);
        uint256 numerator = reserveIn * amountOut * 10000;
        uint256 denominator = (reserveOut - amountOut) * feeFactor;
        return numerator / denominator + 1;
    }

    function _getAmountOut(
        uint256 amountIn,
        uint256 reserveIn,
        uint256 reserveOut,
        uint256 feeBps
    ) internal pure returns (uint256) {
        uint256 amountInWithFee = amountIn * (10000 - feeBps);
        return (amountInWithFee * reserveOut) / (reserveIn * 10000 + amountInWithFee);
    }

    function _pull(address token, address from, uint256 amount) internal {
        if (!IERC20(token).transferFrom(from, address(this), amount)) revert TransferFailed();
    }

    function _push(address token, address to, uint256 amount) internal {
        if (!IERC20(token).transfer(to, amount)) revert TransferFailed();
    }
}
