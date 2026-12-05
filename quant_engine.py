"""Quantitative finance & DEX arbitrage math engine for Solana Quant Terminal."""

from __future__ import annotations

import math
from typing import Any


def safe_float(val: Any, default: float = 0.0) -> float:
    """Convert numeric string or value to float safely."""
    try:
        if val is None or val == "":
            return default
        num = float(val)
        return num if math.isfinite(num) else default
    except (TypeError, ValueError):
        return default


def compute_ema(values: list[float], period: int) -> list[float | None]:
    """Compute Exponential Moving Average (EMA) for a price series."""
    if not values or period <= 0:
        return []
    out: list[float | None] = [None] * len(values)
    if len(values) < period:
        return out
    sma = sum(values[:period]) / period
    out[period - 1] = sma
    k = 2.0 / (period + 1)
    prev = sma
    for i in range(period, len(values)):
        prev = values[i] * k + prev * (1.0 - k)
        out[i] = prev
    return out


def compute_rsi(closes: list[float], period: int = 14) -> float | None:
    """Compute Wilder's Relative Strength Index (RSI) on the latest bar."""
    if len(closes) <= period:
        return None
    gains = []
    losses = []
    for i in range(1, period + 1):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    for i in range(period + 1, len(closes)):
        diff = closes[i] - closes[i - 1]
        avg_gain = (avg_gain * (period - 1) + max(diff, 0.0)) / period
        avg_loss = (avg_loss * (period - 1) + max(-diff, 0.0)) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return round(100.0 - (100.0 / (1.0 + rs)), 2)


def compute_risk_metrics(candles: list[dict[str, float]], timeframe: str = "hour") -> dict[str, Any]:
    """Calculate volatility, max drawdown, 95% historical VaR, RSI, and EMAs."""
    if len(candles) < 3:
        return {
            "rsi_14": None,
            "ema_9": None,
            "ema_21": None,
            "annualized_volatility_pct": 0.0,
            "max_drawdown_pct": 0.0,
            "var_95_pct": 0.0,
            "period_return_pct": 0.0,
        }

    closes = [c["close"] for c in candles if c["close"] > 0]
    if len(closes) < 3:
        return {
            "rsi_14": None,
            "ema_9": None,
            "ema_21": None,
            "annualized_volatility_pct": 0.0,
            "max_drawdown_pct": 0.0,
            "var_95_pct": 0.0,
            "period_return_pct": 0.0,
        }

    returns = [(closes[i] - closes[i - 1]) / closes[i - 1] for i in range(1, len(closes))]
    mean_ret = sum(returns) / len(returns)
    variance = sum((r - mean_ret) ** 2 for r in returns) / max(1, len(returns) - 1)
    std_ret = math.sqrt(variance)

    periods_per_year = {"day": 365.0, "hour": 8760.0, "minute": 525600.0 / 15.0}.get(timeframe, 8760.0)
    ann_vol = std_ret * math.sqrt(periods_per_year) * 100.0

    # Max drawdown
    peak = closes[0]
    max_dd = 0.0
    for p in closes:
        if p > peak:
            peak = p
        dd = ((peak - p) / peak) * 100.0 if peak > 0 else 0.0
        if dd > max_dd:
            max_dd = dd

    # 95% Historical VaR (5th percentile loss)
    sorted_rets = sorted(returns)
    idx = max(0, int(math.floor(0.05 * len(sorted_rets))))
    var_95 = abs(min(0.0, sorted_rets[idx])) * 100.0

    ema9 = compute_ema(closes, 9)
    ema21 = compute_ema(closes, 21)
    period_ret = ((closes[-1] - closes[0]) / closes[0]) * 100.0 if closes[0] > 0 else 0.0

    # Support / Resistance (20-bar range)
    recent = closes[-20:]
    support = min(recent)
    resistance = max(recent)

    # EMA(9/21) Crossover Backtest vs Buy & Hold
    in_pos = False
    entry_price = 0.0
    equity = 1.0
    trades = 0
    wins = 0
    for i in range(21, len(closes)):
        e9, e21 = ema9[i], ema21[i]
        if e9 is None or e21 is None:
            continue
        if not in_pos and e9 > e21:
            in_pos = True
            entry_price = closes[i]
        elif in_pos and e9 < e21:
            ret = (closes[i] - entry_price) / entry_price if entry_price > 0 else 0.0
            equity *= (1.0 + ret)
            trades += 1
            if ret > 0:
                wins += 1
            in_pos = False
    if in_pos and entry_price > 0:
        ret = (closes[-1] - entry_price) / entry_price
        equity *= (1.0 + ret)
        trades += 1
        if ret > 0:
            wins += 1

    strat_ret = (equity - 1.0) * 100.0
    win_rate = (wins / trades) * 100.0 if trades > 0 else 0.0

    return {
        "rsi_14": compute_rsi(closes, 14),
        "ema_9": ema9[-1] if ema9 else None,
        "ema_21": ema21[-1] if ema21 else None,
        "annualized_volatility_pct": round(ann_vol, 2),
        "max_drawdown_pct": round(max_dd, 2),
        "var_95_pct": round(var_95, 2),
        "period_return_pct": round(period_ret, 2),
        "support_usd": support,
        "resistance_usd": resistance,
        "backtest": {
            "strategy": "EMA(9/21) Crossover",
            "strategy_return_pct": round(strat_ret, 2),
            "buy_hold_return_pct": round(period_ret, 2),
            "trades": trades,
            "win_rate_pct": round(win_rate, 1),
        },
    }


def estimate_amm_slippage_pct(trade_usd: float, pool_reserve_usd: float) -> float:
    """Estimate constant-product AMM price impact % for a USD trade size."""
    if trade_usd <= 0 or pool_reserve_usd <= 0:
        return 100.0
    half_depth = pool_reserve_usd / 2.0
    return (trade_usd / (half_depth + trade_usd)) * 100.0


def analyze_pool_arbitrage(pools: list[dict[str, Any]], trade_usd: float = 1000.0, spot_price: float = 0.0) -> dict[str, Any]:
    """Compare Solana DEX pools for spread, slippage, order-flow imbalance, and net arbitrage edge."""
    parsed_pools = []
    total_buys = 0
    total_sells = 0

    for p in pools:
        attrs = p.get("attributes") or {}
        rels = p.get("relationships") or {}
        dex_id = ((rels.get("dex") or {}).get("data") or {}).get("id") or "solana-dex"
        price = safe_float(attrs.get("base_token_price_usd"))
        reserve = safe_float(attrs.get("reserve_in_usd"))
        vol_24h = safe_float((attrs.get("volume_usd") or {}).get("h24"))
        txns = (attrs.get("transactions") or {}).get("h24") or {}
        buys = int(txns.get("buys") or 0)
        sells = int(txns.get("sells") or 0)
        total_buys += buys
        total_sells += sells

        slip = estimate_amm_slippage_pct(trade_usd, reserve)
        turnover = (vol_24h / reserve) if reserve > 0 else 0.0

        # Only include pools where base_token price is sane relative to spot (avoids inverted pair pricing)
        sane_price = True
        if spot_price > 0 and price > 0:
            ratio = price / spot_price
            sane_price = 0.5 <= ratio <= 2.0

        if price > 0 and reserve > 0 and sane_price:
            parsed_pools.append({
                "name": attrs.get("name") or "Pool",
                "address": attrs.get("address") or "",
                "dex": dex_id,
                "price_usd": price,
                "reserve_usd": reserve,
                "volume_24h_usd": vol_24h,
                "turnover_24h": round(turnover, 2),
                "buys_24h": buys,
                "sells_24h": sells,
                "est_slippage_pct": round(slip, 3),
            })

    # Filter liquid pools (>= $25,000 reserve) for reliable arbitrage spread calculation
    liquid = [p for p in parsed_pools if p["reserve_usd"] >= 25000.0]
    arb_summary = {
        "has_opportunity": False,
        "gross_spread_pct": 0.0,
        "net_edge_pct": 0.0,
        "buy_pool": None,
        "sell_pool": None,
    }
    if len(liquid) >= 2:
        cheapest = min(liquid, key=lambda x: x["price_usd"])
        richest = max(liquid, key=lambda x: x["price_usd"])
        gross_spread = ((richest["price_usd"] - cheapest["price_usd"]) / cheapest["price_usd"]) * 100.0
        # Two-leg slippage + ~0.50% typical DEX fees (2x 25bps)
        round_trip_cost = cheapest["est_slippage_pct"] + richest["est_slippage_pct"] + 0.50
        net_edge = gross_spread - round_trip_cost
        arb_summary = {
            "has_opportunity": net_edge > 0.1,
            "gross_spread_pct": round(gross_spread, 3),
            "net_edge_pct": round(net_edge, 3),
            "buy_pool": f"{cheapest['name']} ({cheapest['dex']})",
            "sell_pool": f"{richest['name']} ({richest['dex']})",
        }

    total_txns = total_buys + total_sells
    buy_pressure_pct = (total_buys / total_txns) * 100.0 if total_txns > 0 else 50.0

    return {
        "pools": parsed_pools,
        "arbitrage": arb_summary,
        "order_flow": {
            "buys_24h": total_buys,
            "sells_24h": total_sells,
            "buy_pressure_pct": round(buy_pressure_pct, 1),
        },
    }


def compute_portfolio_concentration(holdings: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute portfolio total USD, weights, and Herfindahl-Hirschman Index (HHI)."""
    total_usd = sum(max(0.0, safe_float(h.get("usd_value"))) for h in holdings)
    if total_usd <= 0:
        return {"total_usd": 0.0, "hhi": 0.0, "concentration_label": "Empty", "holdings": holdings}

    hhi = 0.0
    enriched = []
    for h in holdings:
        val = max(0.0, safe_float(h.get("usd_value")))
        weight = (val / total_usd) * 100.0
        hhi += (weight / 100.0) ** 2
        enriched.append({**h, "weight_pct": round(weight, 2)})

    enriched.sort(key=lambda x: x["usd_value"], reverse=True)
    hhi_score = round(hhi * 10000.0, 0)
    if hhi_score >= 5000:
        label = "High Concentration Risk"
    elif hhi_score >= 2500:
        label = "Moderate Concentration"
    else:
        label = "Well Diversified"

    return {
        "total_usd": round(total_usd, 2),
        "hhi": hhi_score,
        "concentration_label": label,
        "holdings": enriched,
    }
