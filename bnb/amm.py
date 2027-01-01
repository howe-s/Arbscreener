"""Constant-product math used for V2 simulation and proof display."""


def v2_amount_out(amount_in, reserve_in, reserve_out, fee_bps):
    if min(amount_in, reserve_in, reserve_out) <= 0:
        return 0
    amount_in_with_fee = amount_in * (10_000 - fee_bps)
    return (amount_in_with_fee * reserve_out) // (reserve_in * 10_000 + amount_in_with_fee)


def v2_price_impact_bps(amount_in, reserve_in, reserve_out, fee_bps):
    """Impact versus the fee-adjusted spot quote, in basis points."""
    spot_out = v2_amount_out(10**18, reserve_in, reserve_out, fee_bps)
    if spot_out == 0 or amount_in == 0:
        return 0
    actual = v2_amount_out(amount_in, reserve_in, reserve_out, fee_bps)
    ideal = spot_out * amount_in // 10**18
    if ideal == 0:
        return 0
    lost = max(0, ideal - actual)
    return lost * 10_000 // ideal


def biswap_fee_bps(swap_fee):
    # Biswap stores fee in 1/1000 units. Default 1 => 0.1% => 10 bps.
    return int(swap_fee) * 10
