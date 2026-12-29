"""Backtesting engine: DCA (定投), Smart MA DCA, Take-Profit DCA, Lump Sum & A/C fee breakeven."""

from __future__ import annotations

import datetime as _dt
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .metrics import max_drawdown_detail, sma


def alipay_redemption_rate(hold_days: int, share_class: str = "A") -> float:
    """Typical Alipay public A-share equity/mixed fund tiered redemption fee."""
    if hold_days < 7:
        return 0.015  # 证监会强制：持有<7天收取1.5%惩罚性赎回费
    if share_class.upper() == "C":
        if hold_days < 30:
            return 0.005
        return 0.0
    # Typical A-class schedule
    if hold_days < 30:
        return 0.0075
    if hold_days < 365:
        return 0.005
    if hold_days < 730:
        return 0.0025
    return 0.0


def compare_a_vs_c_fees(
    amount: float = 10000.0,
    a_purchase_orig: float = 0.015,
    alipay_discount: float = 0.1,
    c_sales_service_annual: float = 0.004,
    max_days: int = 1095,
    step_days: int = 15,
) -> Dict[str, Any]:
    """Compare total fee drag of Class A vs Class C shares over holding days (assuming flat NAV)."""
    a_buy_rate = a_purchase_orig * alipay_discount
    points: List[Dict[str, Any]] = []
    breakeven_day: Optional[int] = None
    prev_diff: Optional[float] = None

    for day in range(1, max_days + 1):
        # A class: purchase fee + redemption fee at exit
        a_buy_fee = amount * a_buy_rate
        a_net_principal = amount - a_buy_fee
        a_redeem_fee = a_net_principal * alipay_redemption_rate(day, "A")
        a_total_cost = a_buy_fee + a_redeem_fee
        a_cost_pct = a_total_cost / amount

        # C class: no purchase fee, daily accrued sales service fee + redemption fee at exit
        c_service_fee = amount * (1.0 - (1.0 - c_sales_service_annual / 365.0) ** day)
        c_after_service = amount - c_service_fee
        c_redeem_fee = c_after_service * alipay_redemption_rate(day, "C")
        c_total_cost = c_service_fee + c_redeem_fee
        c_cost_pct = c_total_cost / amount

        diff = a_total_cost - c_total_cost
        # First day where A becomes strictly cheaper than C (and stays cheaper thereafter)
        if prev_diff is not None and prev_diff > 0 and diff <= 0 and day >= 30:
            breakeven_day = day
        prev_diff = diff

        if day in (1, 7, 30, 90, 180, 365, 540, 730, 1095) or day % step_days == 0:
            points.append(
                {
                    "day": day,
                    "a_cost": round(a_total_cost, 2),
                    "c_cost": round(c_total_cost, 2),
                    "a_cost_pct": round(a_cost_pct, 5),
                    "c_cost_pct": round(c_cost_pct, 5),
                    "better": "A类" if a_total_cost < c_total_cost else ("C类" if c_total_cost < a_total_cost else "持平"),
                }
            )

    # Check if A is always cheaper from day 1
    if breakeven_day is None:
        a_end = amount * a_buy_rate + (amount * (1 - a_buy_rate)) * alipay_redemption_rate(max_days, "A")
        c_end = amount * (1.0 - (1.0 - c_sales_service_annual / 365.0) ** max_days)
        if a_end < c_end:
            breakeven_day = 30

    summary_days = [7, 30, 90, 180, 365, 730, 1095]
    summary = []
    for d in summary_days:
        a_buy_fee = amount * a_buy_rate
        a_redeem = (amount - a_buy_fee) * alipay_redemption_rate(d, "A")
        a_tot = a_buy_fee + a_redeem
        c_svc = amount * (1.0 - (1.0 - c_sales_service_annual / 365.0) ** d)
        c_red = (amount - c_svc) * alipay_redemption_rate(d, "C")
        c_tot = c_svc + c_red
        summary.append(
            {
                "days": d,
                "label": f"{d}天" if d < 365 else f"{d // 365}年",
                "a_cost": round(a_tot, 2),
                "a_pct": round(a_tot / amount, 5),
                "c_cost": round(c_tot, 2),
                "c_pct": round(c_tot / amount, 5),
                "save_with": "A类" if a_tot < c_tot else "C类",
                "diff": round(abs(a_tot - c_tot), 2),
            }
        )

    return {
        "amount": amount,
        "a_purchase_orig": a_purchase_orig,
        "alipay_discount": alipay_discount,
        "a_buy_rate": round(a_buy_rate, 5),
        "c_sales_service_annual": c_sales_service_annual,
        "breakeven_day": breakeven_day,
        "recommendation": (
            f"预计持有 ≥ {breakeven_day} 天优先选 A 类，短期波段（< {breakeven_day} 天，且避开 < 7 天 1.5% 惩罚费）优先选 C 类。"
            if breakeven_day
            else "当前参数下长期持有 A 类更省费用，短线可优先看 C 类。"
        ),
        "summary": summary,
        "curve": points,
    }


def _parse_date(d: str) -> _dt.date:
    return _dt.date.fromisoformat(d[:10])


def _xirr(cashflows: List[Tuple[_dt.date, float]]) -> float:
    """Compute annualized IRR (XIRR) via Newton-Raphson with bisection fallback."""
    if len(cashflows) < 2:
        return 0.0
    t0 = cashflows[0][0]
    has_pos = any(cf > 0 for _, cf in cashflows)
    has_neg = any(cf < 0 for _, cf in cashflows)
    if not (has_pos and has_neg):
        return 0.0

    def npv(rate: float) -> float:
        total = 0.0
        for d, cf in cashflows:
            yrs = (d - t0).days / 365.0
            total += cf / ((1.0 + rate) ** yrs)
        return total

    low, high = -0.95, 5.0
    f_low = npv(low)
    f_high = npv(high)
    if f_low * f_high > 0:
        return 0.0

    for _ in range(80):
        mid = 0.5 * (low + high)
        f_mid = npv(mid)
        if abs(f_mid) < 1e-6 or (high - low) < 1e-6:
            return mid
        if f_low * f_mid <= 0:
            high = mid
            f_high = f_mid
        else:
            low = mid
            f_low = f_mid
    return 0.5 * (low + high)


def _select_period_indices(dates: Sequence[str], freq: str) -> List[int]:
    """Select trade indices matching weekly / biweekly / monthly frequency."""
    if not dates:
        return []
    freq = freq.lower()
    if freq == "weekly":
        min_gap = 5
    elif freq == "biweekly":
        min_gap = 10
    else:  # monthly
        min_gap = 20

    if freq == "monthly":
        idxs: List[int] = []
        seen_months = set()
        for i, d in enumerate(dates):
            ym = d[:7]
            if ym not in seen_months:
                seen_months.add(ym)
                idxs.append(i)
        return idxs

    idxs = [0]
    last = 0
    for i in range(1, len(dates)):
        if (i - last) >= min_gap:
            idxs.append(i)
            last = i
    return idxs


def _simulate_dca_variant(
    dates: List[str],
    navs: List[float],
    trade_indices: set,
    base_amount: float,
    buy_fee_rate: float,
    annual_service_fee: float,
    mode: str,
    ma_values: List[Optional[float]],
    take_profit_pct: Optional[float] = None,
) -> Dict[str, Any]:
    shares = 0.0
    total_invested = 0.0
    cash_realized = 0.0
    total_fees = 0.0
    trades = 0
    tp_triggers = 0
    cycle_cost = 0.0
    daily_drag = annual_service_fee / 252.0 if annual_service_fee > 0 else 0.0

    cashflows: List[Tuple[_dt.date, float]] = []
    equity_curve: List[float] = []
    invested_curve: List[float] = []
    profit_rate_curve: List[float] = []
    trade_log: List[Dict[str, Any]] = []

    for i, (d, nav) in enumerate(zip(dates, navs)):
        # Daily sales service fee drag on C-class shares
        if shares > 0 and daily_drag > 0:
            shares *= 1.0 - daily_drag

        if i in trade_indices:
            invest = base_amount
            if mode == "smart_ma":
                ma = ma_values[i]
                if ma and ma > 0:
                    ratio = (nav - ma) / ma
                    if ratio <= -0.15:
                        invest = base_amount * 2.0
                    elif ratio <= -0.05:
                        invest = base_amount * 1.5
                    elif ratio >= 0.15:
                        invest = base_amount * 0.4
                    elif ratio >= 0.05:
                        invest = base_amount * 0.7
            fee = invest * buy_fee_rate
            net = invest - fee
            bought = net / nav if nav > 0 else 0.0
            shares += bought
            total_invested += invest
            cycle_cost += invest
            total_fees += fee
            trades += 1
            cashflows.append((_parse_date(d), -invest))
            if len(trade_log) < 200:
                trade_log.append(
                    {
                        "date": d,
                        "action": "买入",
                        "amount": round(invest, 2),
                        "nav": round(nav, 4),
                        "shares": round(bought, 2),
                    }
                )

        cur_val = shares * nav
        # Optional take-profit reset (re-invests future DCA from zero cost cycle)
        if (
            take_profit_pct is not None
            and take_profit_pct > 0
            and cycle_cost > 0
            and (cur_val - cycle_cost) / cycle_cost >= take_profit_pct
        ):
            cash_realized += cur_val
            cashflows.append((_parse_date(d), cur_val))
            tp_triggers += 1
            if len(trade_log) < 200:
                trade_log.append(
                    {
                        "date": d,
                        "action": f"止盈(+{take_profit_pct*100:.0f}%)",
                        "amount": round(cur_val, 2),
                        "nav": round(nav, 4),
                        "shares": round(shares, 2),
                    }
                )
            shares = 0.0
            cycle_cost = 0.0
            cur_val = 0.0

        total_wealth = cur_val + cash_realized
        equity_curve.append(round(total_wealth, 2))
        invested_curve.append(round(total_invested, 2))
        pr = (total_wealth - total_invested) / total_invested if total_invested > 0 else 0.0
        profit_rate_curve.append(round(pr, 5))

    final_value = shares * navs[-1] + cash_realized
    profit = final_value - total_invested
    total_return = profit / total_invested if total_invested > 0 else 0.0

    final_cfs = list(cashflows)
    if shares > 0:
        final_cfs.append((_parse_date(dates[-1]), shares * navs[-1]))
    xirr = _xirr(final_cfs)

    # Max drawdown of profit rate curve (wealth vs peak wealth relative to invested)
    peak_wealth = 0.0
    max_dd = 0.0
    for w, inv in zip(equity_curve, invested_curve):
        # Track return-based drawdown on unitized portfolio
        if w > peak_wealth:
            peak_wealth = w
        if peak_wealth > 0:
            dd = (w - peak_wealth) / peak_wealth
            if dd < max_dd:
                max_dd = dd

    # Better metric: peak-to-trough drop of total_wealth minus cumulative invested (profit DD / invested)
    peak_profit_pct = 0.0
    max_profit_dd = 0.0
    for pr in profit_rate_curve:
        if pr > peak_profit_pct:
            peak_profit_pct = pr
        dd = pr - peak_profit_pct
        if dd < max_profit_dd:
            max_profit_dd = dd

    return {
        "final_value": round(final_value, 2),
        "total_invested": round(total_invested, 2),
        "profit": round(profit, 2),
        "total_return": round(total_return, 5),
        "xirr": round(xirr, 5),
        "max_profit_drawdown": round(max_profit_dd, 5),
        "total_fees": round(total_fees, 2),
        "trades": trades,
        "tp_triggers": tp_triggers,
        "equity_curve": equity_curve,
        "invested_curve": invested_curve,
        "profit_rate_curve": profit_rate_curve,
        "recent_trades": trade_log[-20:],
    }


def run_dca_backtest(
    nav_series: List[Dict[str, Any]],
    amount: float = 1000.0,
    freq: str = "monthly",
    lookback_days: int = 756,
    share_class: str = "A",
    purchase_fee_orig: float = 0.015,
    alipay_discount: float = 0.1,
    sales_service_annual: float = 0.004,
    take_profit_pct: float = 0.25,
) -> Dict[str, Any]:
    """Compare Fixed DCA, Smart MA DCA, Take-Profit DCA, and Lump Sum on the same window."""
    if len(nav_series) < 20:
        return {"error": "历史净值数据不足（至少需要20个交易日）"}

    window = nav_series[-lookback_days:] if lookback_days > 0 else nav_series
    dates = [p["date"] for p in window]
    navs = [float(p["nav"]) for p in window]
    ma120 = sma(navs, min(120, max(20, len(navs) // 4)))

    trade_idxs = set(_select_period_indices(dates, freq))
    if share_class.upper() == "C":
        buy_fee_rate = 0.0
        service_fee = sales_service_annual
    else:
        buy_fee_rate = purchase_fee_orig * alipay_discount
        service_fee = 0.0

    fixed = _simulate_dca_variant(
        dates, navs, trade_idxs, amount, buy_fee_rate, service_fee, "fixed", ma120, None
    )
    smart = _simulate_dca_variant(
        dates, navs, trade_idxs, amount, buy_fee_rate, service_fee, "smart_ma", ma120, None
    )
    tp = _simulate_dca_variant(
        dates, navs, trade_idxs, amount, buy_fee_rate, service_fee, "fixed", ma120, take_profit_pct
    )

    # Lump sum matched to fixed total invested on day 0
    lump_capital = fixed["total_invested"]
    lump_fee = lump_capital * buy_fee_rate
    lump_shares = (lump_capital - lump_fee) / navs[0] if navs[0] > 0 else 0.0
    daily_drag = service_fee / 252.0 if service_fee > 0 else 0.0
    lump_curve = []
    for nav in navs:
        if daily_drag > 0:
            lump_shares *= 1.0 - daily_drag
        lump_curve.append(round(lump_shares * nav, 2))
    lump_final = lump_curve[-1]
    lump_profit = lump_final - lump_capital
    lump_ret = lump_profit / lump_capital if lump_capital > 0 else 0.0
    lump_xirr = _xirr(
        [(_parse_date(dates[0]), -lump_capital), (_parse_date(dates[-1]), lump_final)]
    )
    lump_dd = max_drawdown_detail(dates, lump_curve)["max_drawdown"]

    # Downsample curves for fast frontend rendering
    n = len(dates)
    step = max(1, math.ceil(n / 180))
    idxs = list(range(0, n, step))
    if idxs[-1] != n - 1:
        idxs.append(n - 1)

    return {
        "start_date": dates[0],
        "end_date": dates[-1],
        "trading_days": n,
        "freq": freq,
        "amount": amount,
        "share_class": share_class.upper(),
        "effective_buy_fee": round(buy_fee_rate, 5),
        "annual_service_fee": service_fee,
        "take_profit_pct": take_profit_pct,
        "strategies": {
            "fixed_dca": {k: v for k, v in fixed.items() if k not in ("equity_curve", "invested_curve", "profit_rate_curve")},
            "smart_ma_dca": {k: v for k, v in smart.items() if k not in ("equity_curve", "invested_curve", "profit_rate_curve")},
            "tp_dca": {k: v for k, v in tp.items() if k not in ("equity_curve", "invested_curve", "profit_rate_curve")},
            "lump_sum": {
                "final_value": round(lump_final, 2),
                "total_invested": round(lump_capital, 2),
                "profit": round(lump_profit, 2),
                "total_return": round(lump_ret, 5),
                "xirr": round(lump_xirr, 5),
                "max_profit_drawdown": round(lump_dd, 5),
                "total_fees": round(lump_fee, 2),
                "trades": 1,
                "tp_triggers": 0,
            },
        },
        "chart": {
            "dates": [dates[i] for i in idxs],
            "fixed_equity": [fixed["equity_curve"][i] for i in idxs],
            "fixed_invested": [fixed["invested_curve"][i] for i in idxs],
            "smart_equity": [smart["equity_curve"][i] for i in idxs],
            "tp_equity": [tp["equity_curve"][i] for i in idxs],
            "lump_equity": [lump_curve[i] for i in idxs],
            "nav": [round(navs[i], 4) for i in idxs],
        },
        "recent_trades": smart["recent_trades"][-12:],
    }
