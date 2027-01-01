// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import "forge-std/Test.sol";
import {BnbArbExecutor} from "../src/BnbArbExecutor.sol";

interface IERC20 {
    function balanceOf(address) external view returns (uint256);
    function approve(address, uint256) external returns (bool);
    function transfer(address, uint256) external returns (bool);
}

interface IFactory {
    function getPair(address, address) external view returns (address);
}

interface IPair {
    function token0() external view returns (address);
    function swap(uint256, uint256, address, bytes calldata) external;
}

contract BnbArbExecutorForkTest is Test {
    address constant WBNB = 0xbb4CdB9CBd36B01bD1cBaEBF2De08d9173bc095c;
    address constant USDT = 0x55d398326f99059fF775485246999027B3197955;
    address constant PANCAKE_V2 = 0xcA143Ce32Fe78f1f7019d7d551a6402fC5350c73;
    address constant BISWAP = 0x858E3312ed3A876947EA49d572A7C42DE08af7EE;
    address constant WHALE = 0xF977814e90dA44bFA03b6295A0616a897441aceC;

    BnbArbExecutor executor;
    address pancakePair;
    address biswapPair;

    function setUp() public {
        string memory rpc = vm.envOr("BNB_FORK_RPC", string("http://127.0.0.1:8545"));
        vm.createSelectFork(rpc);
        executor = new BnbArbExecutor();
        pancakePair = IFactory(PANCAKE_V2).getPair(WBNB, USDT);
        biswapPair = IFactory(BISWAP).getPair(WBNB, USDT);
        require(pancakePair != address(0) && biswapPair != address(0), "pairs");
    }

    function testRejectsWhenMinProfitNotMet() public {
        uint256 amountIn = 1000 ether;
        vm.prank(WHALE);
        IERC20(USDT).transfer(address(this), amountIn);
        IERC20(USDT).approve(address(executor), amountIn);

        BnbArbExecutor.Leg[] memory legs = _twoPool(USDT, WBNB);
        vm.expectRevert();
        executor.execute(legs, amountIn, 1);
    }

    function testFlashAndCapitalPathsRevertWithoutEdge() public {
        BnbArbExecutor.Leg[] memory legs = _twoPool(USDT, WBNB);
        vm.expectRevert();
        executor.executeFlash(legs, 100 ether, 1);
    }

    function _twoPool(address start, address mid) internal view returns (BnbArbExecutor.Leg[] memory legs) {
        legs = new BnbArbExecutor.Leg[](2);
        legs[0] = BnbArbExecutor.Leg({
            pool: pancakePair,
            kind: 0,
            tokenIn: start,
            tokenOut: mid,
            feeBps: 25
        });
        legs[1] = BnbArbExecutor.Leg({
            pool: biswapPair,
            kind: 0,
            tokenIn: mid,
            tokenOut: start,
            feeBps: 10
        });
    }
}
