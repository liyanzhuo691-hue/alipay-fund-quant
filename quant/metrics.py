"""Pure-Python quantitative metrics & technical indicator library."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple


def _safe_float(v: float, default: float = 0.0) -> float:
    if v is None or math.isnan(v) or math.isinf(v):
        return default
    return float(v)


def mean(values: Sequence[float]) -> float:
    if not values:
        return 0.0
    return sum(values) / len(values)


def std(values: Sequence[float], ddof: int = 1) -> float:
    n = len(values)
    if n <= ddof:
        return 0.0
    m = mean(values)
    var = sum((x - m) ** 2 for x in values) / (n - ddof)
    return math.sqrt(max(var, 0.0))


def covariance(x: Sequence[float], y: Sequence[float], ddof: int = 1) -> float:
    n = min(len(x), len(y))
    if n <= ddof:
        return 0.0
    mx = mean(x[:n])
    my = mean(y[:n])
    return sum((x[i] - mx) * (y[i] - my) for i in range(n)) / (n - ddof)


def correlation(x: Sequence[float], y: Sequence[float]) -> float:
    n = min(len(x), len(y))
    if n < 3:
        return 0.0
    sx = std(x[:n], ddof=1)
    sy = std(y[:n], ddof=1)
    if sx == 0.0 or sy == 0.0:
        return 0.0
    return max(-1.0, min(1.0, covariance(x[:n], y[:n], ddof=1) / (sx * sy)))


def daily_returns(navs: Sequence[float]) -> List[float]:
    rets: List[float] = []
    for i in range(1, len(navs)):
        prev = navs[i - 1]
        cur = navs[i]
        if prev and prev > 0 and cur is not None:
            rets.append((cur - prev) / prev)
        else:
            rets.append(0.0)
    return rets


def align_series_by_date(
    series_map: Dict[str, List[Dict[str, Any]]],
    min_overlap: int = 20,
) -> Tuple[List[str], Dict[str, List[float]]]:
    """Intersect dates across multiple [{date, nav}] series."""
    if not series_map:
        return [], {}
    date_sets = []
    lookup: Dict[str, Dict[str, float]] = {}
    for key, pts in series_map.items():
        dmap = {p["date"]: float(p["nav"]) for p in pts if p.get("nav", 0) > 0}
        lookup[key] = dmap
        date_sets.append(set(dmap.keys()))
    common = sorted(set.intersection(*date_sets)) if date_sets else []
    if len(common) < min_overlap:
        return common, {k: [lookup[k][d] for d in common] for k in series_map}
    return common, {k: [lookup[k][d] for d in common] for k in series_map}


def align_pair_returns(
    series_a: List[Dict[str, Any]],
    series_b: List[Dict[str, Any]],
) -> Tuple[List[str], List[float], List[float]]:
    dates, aligned = align_series_by_date({"a": series_a, "b": series_b}, min_overlap=5)
    if len(dates) < 5:
        return [], [], []
    ra = daily_returns(aligned["a"])
    rb = daily_returns(aligned["b"])
    return dates[1:], ra, rb


def max_drawdown_detail(
    dates: Sequence[str], navs: Sequence[float]
) -> Dict[str, Any]:
    if not navs:
        return {
            "max_drawdown": 0.0,
            "peak_date": "",
            "trough_date": "",
            "recovery_date": "",
            "duration_days": 0,
            "series": [],
        }
    peak = navs[0]
    peak_idx = 0
    max_dd = 0.0
    best_peak_idx = 0
    best_trough_idx = 0
    dd_series: List[float] = []

    for i, nav in enumerate(navs):
        if nav > peak:
            peak = nav
            peak_idx = i
        dd = (nav - peak) / peak if peak > 0 else 0.0
        dd_series.append(dd)
        if dd < max_dd:
            max_dd = dd
            best_peak_idx = peak_idx
            best_trough_idx = i

    peak_val = navs[best_peak_idx] if navs else 0.0
    recovery_date = ""
    for i in range(best_trough_idx + 1, len(navs)):
        if navs[i] >= peak_val:
            recovery_date = dates[i] if i < len(dates) else ""
            break

    return {
        "max_drawdown": _safe_float(max_dd),
        "peak_date": dates[best_peak_idx] if best_peak_idx < len(dates) else "",
        "trough_date": dates[best_trough_idx] if best_trough_idx < len(dates) else "",
        "recovery_date": recovery_date or "未修复",
        "duration_days": max(0, best_trough_idx - best_peak_idx),
        "series": [round(d, 5) for d in dd_series],
    }


def sma(values: Sequence[float], window: int) -> List[Optional[float]]:
    out: List[Optional[float]] = []
    running = 0.0
    for i, v in enumerate(values):
        running += v
        if i >= window:
            running -= values[i - window]
        if i >= window - 1:
            out.append(running / window)
        else:
            out.append(None)
    return out


def ema(values: Sequence[float], span: int) -> List[float]:
    if not values:
        return []
    alpha = 2.0 / (span + 1.0)
    out = [float(values[0])]
    for i in range(1, len(values)):
        out.append(alpha * float(values[i]) + (1.0 - alpha) * out[-1])
    return out


def macd(
    values: Sequence[float], fast: int = 12, slow: int = 26, signal: int = 9
) -> Dict[str, List[float]]:
    if not values:
        return {"dif": [], "dea": [], "hist": []}
    ef = ema(values, fast)
    es = ema(values, slow)
    dif = [f - s for f, s in zip(ef, es)]
    dea = ema(dif, signal)
    hist = [(d - a) * 2.0 for d, a in zip(dif, dea)]
    return {"dif": dif, "dea": dea, "hist": hist}


def rsi(values: Sequence[float], period: int = 14) -> List[Optional[float]]:
    n = len(values)
    if n < 2:
        return [None] * n
    gains = [0.0]
    losses = [0.0]
    for i in range(1, n):
        diff = values[i] - values[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))

    out: List[Optional[float]] = [None] * n
    if n <= period:
        return out

    avg_gain = sum(gains[1 : period + 1]) / period
    avg_loss = sum(losses[1 : period + 1]) / period
    out[period] = 100.0 if avg_loss == 0 else 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)

    for i in range(period + 1, n):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
        out[i] = 100.0 if avg_loss == 0 else 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)
    return out


def bollinger_bands(
    values: Sequence[float], window: int = 20, num_std: float = 2.0
) -> Dict[str, List[Optional[float]]]:
    mid = sma(values, window)
    upper: List[Optional[float]] = []
    lower: List[Optional[float]] = []
    for i in range(len(values)):
        if i < window - 1 or mid[i] is None:
            upper.append(None)
            lower.append(None)
        else:
            s = std(values[i - window + 1 : i + 1], ddof=0)
            upper.append(mid[i] + num_std * s)
            lower.append(mid[i] - num_std * s)
    return {"upper": upper, "mid": mid, "lower": lower}


def percentile_rank(values: Sequence[float], target: float) -> float:
    if not values:
        return 50.0
    below = sum(1 for v in values if v < target)
    equal = sum(1 for v in values if v == target)
    return ((below + 0.5 * equal) / len(values)) * 100.0


def period_return(navs: Sequence[float], lookback_days: int) -> Optional[float]:
    if len(navs) <= lookback_days or lookback_days <= 0:
        return None
    start = navs[-(lookback_days + 1)]
    end = navs[-1]
    if start <= 0:
        return None
    return (end - start) / start


def var_cvar(rets: Sequence[float], confidence: float = 0.95) -> Tuple[float, float]:
    """Historical VaR and CVaR (positive numbers representing loss magnitude)."""
    if not rets:
        return 0.0, 0.0
    sorted_r = sorted(rets)
    idx = max(0, min(len(sorted_r) - 1, int(math.floor((1.0 - confidence) * len(sorted_r)))))
    var_val = -sorted_r[idx]
    tail = sorted_r[: idx + 1]
    cvar_val = -mean(tail) if tail else var_val
    return max(0.0, var_val), max(0.0, cvar_val)


def compute_metrics(
    nav_series: List[Dict[str, Any]],
    benchmark_series: Optional[List[Dict[str, Any]]] = None,
    risk_free_rate: float = 0.02,
    annual_days: int = 252,
) -> Dict[str, Any]:
    """Compute comprehensive risk/return & technical metrics for a NAV series."""
    clean = [
        {"date": p["date"], "nav": float(p["nav"])}
        for p in nav_series
        if p.get("nav") is not None and float(p["nav"]) > 0
    ]
    if len(clean) < 2:
        return {
            "count": len(clean),
            "start_date": clean[0]["date"] if clean else "",
            "end_date": clean[-1]["date"] if clean else "",
            "latest_nav": clean[-1]["nav"] if clean else 0.0,
            "total_return": 0.0,
            "cagr": 0.0,
            "annual_vol": 0.0,
            "sharpe": 0.0,
            "sortino": 0.0,
            "max_drawdown": 0.0,
            "calmar": 0.0,
            "var_95": 0.0,
            "cvar_95": 0.0,
            "win_rate": 0.0,
            "alpha": 0.0,
            "beta": 1.0,
            "info_ratio": 0.0,
            "tracking_error": 0.0,
            "excess_return": 0.0,
            "ret_1w": None,
            "ret_1m": None,
            "ret_3m": None,
            "ret_6m": None,
            "ret_1y": None,
            "ret_2y": None,
            "ret_3y": None,
            "dd_detail": {},
            "technicals": {},
        }

    dates = [p["date"] for p in clean]
    navs = [p["nav"] for p in clean]
    rets = daily_returns(navs)
    n_rets = len(rets)

    total_ret = (navs[-1] - navs[0]) / navs[0] if navs[0] > 0 else 0.0
    years = max(n_rets / annual_days, 1.0 / annual_days)
    cagr = (navs[-1] / navs[0]) ** (1.0 / years) - 1.0 if navs[0] > 0 else 0.0

    daily_mean = mean(rets)
    daily_std = std(rets, ddof=1)
    ann_arith_ret = daily_mean * annual_days
    ann_vol = daily_std * math.sqrt(annual_days)

    sharpe = (ann_arith_ret - risk_free_rate) / ann_vol if ann_vol > 1e-12 else 0.0

    daily_rf = risk_free_rate / annual_days
    downside_sq = [min(0.0, r - daily_rf) ** 2 for r in rets]
    downside_dev = math.sqrt(sum(downside_sq) / max(1, len(downside_sq))) * math.sqrt(annual_days)
    sortino = (ann_arith_ret - risk_free_rate) / downside_dev if downside_dev > 1e-12 else 0.0

    dd_detail = max_drawdown_detail(dates, navs)
    max_dd = dd_detail["max_drawdown"]
    calmar = cagr / abs(max_dd) if abs(max_dd) > 1e-12 else 0.0

    var_95, cvar_95 = var_cvar(rets, 0.95)
    win_rate = sum(1 for r in rets if r > 0) / n_rets if n_rets > 0 else 0.0

    # Benchmark-relative metrics
    alpha = 0.0
    beta = 1.0
    info_ratio = 0.0
    tracking_error = 0.0
    excess_return = 0.0
    if benchmark_series and len(benchmark_series) >= 5:
        _, ra, rb = align_pair_returns(clean, benchmark_series)
        if len(ra) >= 5:
            var_b = covariance(rb, rb, ddof=1)
            beta = covariance(ra, rb, ddof=1) / var_b if var_b > 1e-12 else 1.0
            ann_ra = mean(ra) * annual_days
            ann_rb = mean(rb) * annual_days
            # CAPM Alpha
            alpha = (ann_ra - risk_free_rate) - beta * (ann_rb - risk_free_rate)
            active = [a - b for a, b in zip(ra, rb)]
            excess_return = mean(active) * annual_days
            tracking_error = std(active, ddof=1) * math.sqrt(annual_days)
            info_ratio = excess_return / tracking_error if tracking_error > 1e-12 else 0.0

    # Technical indicators
    ma5 = sma(navs, 5)[-1]
    ma20 = sma(navs, 20)[-1]
    ma60 = sma(navs, 60)[-1]
    ma120 = sma(navs, 120)[-1]
    ma250 = sma(navs, 250)[-1]
    macd_res = macd(navs)
    rsi_vals = rsi(navs, 14)
    rsi14 = rsi_vals[-1] if rsi_vals else None
    bb = bollinger_bands(navs, 20, 2.0)
    bb_upper = bb["upper"][-1]
    bb_lower = bb["lower"][-1]
    bb_pos = None
    if bb_upper is not None and bb_lower is not None and bb_upper > bb_lower:
        bb_pos = (navs[-1] - bb_lower) / (bb_upper - bb_lower)

    last_nav = navs[-1]
    bias20 = (last_nav - ma20) / ma20 if ma20 else None
    bias60 = (last_nav - ma60) / ma60 if ma60 else None
    bias250 = (last_nav - ma250) / ma250 if ma250 else None

    # Trend signal label
    if ma5 and ma20 and ma60:
        if last_nav > ma5 > ma20 > ma60:
            trend_signal = "强势多头"
        elif last_nav > ma20 and ma20 >= ma60:
            trend_signal = "震荡偏多"
        elif last_nav < ma5 < ma20 < ma60:
            trend_signal = "空头下行"
        elif last_nav < ma20 and ma20 <= ma60:
            trend_signal = "弱势震荡"
        else:
            trend_signal = "区间整理"
    else:
        trend_signal = "数据较短"

    dif_now = macd_res["dif"][-1] if macd_res["dif"] else 0.0
    dea_now = macd_res["dea"][-1] if macd_res["dea"] else 0.0
    dif_prev = macd_res["dif"][-2] if len(macd_res["dif"]) >= 2 else dif_now
    dea_prev = macd_res["dea"][-2] if len(macd_res["dea"]) >= 2 else dea_now
    if dif_prev <= dea_prev and dif_now > dea_now:
        macd_signal = "金叉"
    elif dif_prev >= dea_prev and dif_now < dea_now:
        macd_signal = "死叉"
    elif dif_now > dea_now:
        macd_signal = "多头"
    else:
        macd_signal = "空头"

    # Valuation/price percentile inside available history
    nav_pct = percentile_rank(navs[-min(len(navs), 756) :], last_nav)

    # Current drawdown from latest peak
    cur_dd = dd_detail["series"][-1] if dd_detail["series"] else 0.0

    # Annual return breakdown by calendar year
    yearly_returns: Dict[str, float] = {}
    by_year: Dict[str, List[float]] = {}
    for p in clean:
        y = p["date"][:4]
        by_year.setdefault(y, []).append(p["nav"])
    years_sorted = sorted(by_year.keys())
    for i, y in enumerate(years_sorted):
        base = by_year[years_sorted[i - 1]][-1] if i > 0 else by_year[y][0]
        end = by_year[y][-1]
        if base > 0:
            yearly_returns[y] = round((end - base) / base, 4)

    return {
        "count": len(clean),
        "start_date": dates[0],
        "end_date": dates[-1],
        "latest_nav": round(last_nav, 4),
        "daily_change": round(rets[-1], 5) if rets else 0.0,
        "total_return": round(_safe_float(total_ret), 5),
        "cagr": round(_safe_float(cagr), 5),
        "annual_vol": round(_safe_float(ann_vol), 5),
        "sharpe": round(_safe_float(sharpe), 4),
        "sortino": round(_safe_float(sortino), 4),
        "max_drawdown": round(_safe_float(max_dd), 5),
        "current_drawdown": round(_safe_float(cur_dd), 5),
        "calmar": round(_safe_float(calmar), 4),
        "var_95": round(_safe_float(var_95), 5),
        "cvar_95": round(_safe_float(cvar_95), 5),
        "win_rate": round(_safe_float(win_rate), 4),
        "alpha": round(_safe_float(alpha), 5),
        "beta": round(_safe_float(beta), 4),
        "info_ratio": round(_safe_float(info_ratio), 4),
        "tracking_error": round(_safe_float(tracking_error), 5),
        "excess_return": round(_safe_float(excess_return), 5),
        "ret_1w": _round_opt(period_return(navs, 5), 5),
        "ret_1m": _round_opt(period_return(navs, 21), 5),
        "ret_3m": _round_opt(period_return(navs, 63), 5),
        "ret_6m": _round_opt(period_return(navs, 126), 5),
        "ret_1y": _round_opt(period_return(navs, 252), 5),
        "ret_2y": _round_opt(period_return(navs, 504), 5),
        "ret_3y": _round_opt(period_return(navs, 756), 5),
        "yearly_returns": yearly_returns,
        "dd_detail": {
            "max_drawdown": round(dd_detail["max_drawdown"], 5),
            "peak_date": dd_detail["peak_date"],
            "trough_date": dd_detail["trough_date"],
            "recovery_date": dd_detail["recovery_date"],
            "duration_days": dd_detail["duration_days"],
        },
        "technicals": {
            "ma5": _round_opt(ma5, 4),
            "ma20": _round_opt(ma20, 4),
            "ma60": _round_opt(ma60, 4),
            "ma120": _round_opt(ma120, 4),
            "ma250": _round_opt(ma250, 4),
            "bias20": _round_opt(bias20, 4),
            "bias60": _round_opt(bias60, 4),
            "bias250": _round_opt(bias250, 4),
            "rsi14": _round_opt(rsi14, 2),
            "macd_dif": round(dif_now, 5),
            "macd_dea": round(dea_now, 5),
            "macd_hist": round((dif_now - dea_now) * 2.0, 5),
            "macd_signal": macd_signal,
            "bb_upper": _round_opt(bb_upper, 4),
            "bb_lower": _round_opt(bb_lower, 4),
            "bb_pos": _round_opt(bb_pos, 4),
            "trend_signal": trend_signal,
            "nav_percentile": round(nav_pct, 1),
        },
    }


def _round_opt(val: Optional[float], ndigits: int) -> Optional[float]:
    if val is None or math.isnan(val) or math.isinf(val):
        return None
    return round(float(val), ndigits)


def correlation_matrix(
    series_map: Dict[str, List[Dict[str, Any]]]
) -> Dict[str, Any]:
    codes = list(series_map.keys())
    dates, aligned = align_series_by_date(series_map, min_overlap=10)
    rets_map = {c: daily_returns(aligned[c]) for c in codes}
    matrix: List[List[float]] = []
    for c1 in codes:
        row: List[float] = []
        for c2 in codes:
            if c1 == c2:
                row.append(1.0)
            else:
                row.append(round(correlation(rets_map[c1], rets_map[c2]), 3))
        matrix.append(row)
    return {
        "codes": codes,
        "overlap_days": len(dates),
        "matrix": matrix,
    }


def rolling_series_payload(
    nav_series: List[Dict[str, Any]], max_points: int = 260
) -> Dict[str, Any]:
    """Return downsampled NAV, MA20/60/120, Bollinger, and Drawdown series for charting."""
    dates = [p["date"] for p in nav_series]
    navs = [float(p["nav"]) for p in nav_series]
    ma20 = sma(navs, 20)
    ma60 = sma(navs, 60)
    ma120 = sma(navs, 120)
    bb = bollinger_bands(navs, 20, 2.0)
    dd = max_drawdown_detail(dates, navs)["series"]
    macd_res = macd(navs)
    rsi_vals = rsi(navs, 14)

    n = len(dates)
    step = max(1, math.ceil(n / max_points))
    idxs = list(range(0, n, step))
    if idxs and idxs[-1] != n - 1:
        idxs.append(n - 1)

    return {
        "dates": [dates[i] for i in idxs],
        "nav": [round(navs[i], 4) for i in idxs],
        "ma20": [_round_opt(ma20[i], 4) for i in idxs],
        "ma60": [_round_opt(ma60[i], 4) for i in idxs],
        "ma120": [_round_opt(ma120[i], 4) for i in idxs],
        "bb_upper": [_round_opt(bb["upper"][i], 4) for i in idxs],
        "bb_lower": [_round_opt(bb["lower"][i], 4) for i in idxs],
        "drawdown": [round(dd[i], 5) for i in idxs],
        "macd_hist": [round(macd_res["hist"][i], 5) for i in idxs],
        "macd_dif": [round(macd_res["dif"][i], 5) for i in idxs],
        "macd_dea": [round(macd_res["dea"][i], 5) for i in idxs],
        "rsi14": [_round_opt(rsi_vals[i], 2) for i in idxs],
    }
