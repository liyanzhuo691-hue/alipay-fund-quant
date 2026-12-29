"""Portfolio analysis: look-through stock exposure (持仓穿透), correlation, risk parity & optimization."""

from __future__ import annotations

import math
import random
from typing import Any, Dict, List, Optional, Tuple

from .metrics import (
    align_series_by_date,
    compute_metrics,
    correlation_matrix,
    covariance,
    daily_returns,
    mean,
    std,
)


def _portfolio_stats(
    weights: List[float],
    rets_matrix: List[List[float]],
    rf: float = 0.02,
    annual_days: int = 252,
) -> Dict[str, float]:
    n_assets = len(weights)
    t_len = len(rets_matrix[0]) if rets_matrix else 0
    if n_assets == 0 or t_len < 5:
        return {"ret": 0.0, "vol": 0.0, "sharpe": 0.0}
    port_rets = []
    for t in range(t_len):
        port_rets.append(sum(weights[i] * rets_matrix[i][t] for i in range(n_assets)))
    ann_ret = mean(port_rets) * annual_days
    ann_vol = std(port_rets, ddof=1) * math.sqrt(annual_days)
    sharpe = (ann_ret - rf) / ann_vol if ann_vol > 1e-12 else 0.0
    return {"ret": ann_ret, "vol": ann_vol, "sharpe": sharpe}


def _risk_contributions(weights: List[float], cov_mat: List[List[float]]) -> List[float]:
    n = len(weights)
    port_var = 0.0
    m_contrib = [0.0] * n
    for i in range(n):
        s = sum(cov_mat[i][j] * weights[j] for j in range(n))
        m_contrib[i] = s
        port_var += weights[i] * s
    if port_var <= 1e-15:
        return [1.0 / n] * n
    return [(weights[i] * m_contrib[i]) / port_var for i in range(n)]


def _stats_from_moments(
    weights: List[float],
    mu_ann: List[float],
    cov_mat: List[List[float]],
    rf: float = 0.02,
) -> Dict[str, float]:
    n = len(weights)
    ann_ret = sum(weights[i] * mu_ann[i] for i in range(n))
    port_var = 0.0
    for i in range(n):
        row_s = 0.0
        ci = cov_mat[i]
        for j in range(n):
            row_s += ci[j] * weights[j]
        port_var += weights[i] * row_s
    ann_vol = math.sqrt(max(port_var, 0.0))
    sharpe = (ann_ret - rf) / ann_vol if ann_vol > 1e-12 else 0.0
    return {"ret": ann_ret, "vol": ann_vol, "sharpe": sharpe}


def _optimize_weights(
    rets_matrix: List[List[float]],
    cur_weights: List[float],
    rf: float = 0.02,
) -> Dict[str, Dict[str, Any]]:
    """Fast deterministic Dirichlet/simplex search using precomputed mean & covariance matrix."""
    n = len(cur_weights)
    if n == 0 or not rets_matrix or len(rets_matrix[0]) < 10:
        return {}
    if n == 1:
        st = _portfolio_stats([1.0], rets_matrix, rf)
        return {
            "current": {"weights": [1.0], **{k: round(v, 4) for k, v in st.items()}},
            "equal": {"weights": [1.0], **{k: round(v, 4) for k, v in st.items()}},
        }

    # Precompute annualized mean vector & covariance matrix (100x faster than scanning T days each loop)
    mu_ann = [mean(rets_matrix[i]) * 252.0 for i in range(n)]
    cov_mat = [
        [covariance(rets_matrix[i], rets_matrix[j], ddof=1) * 252.0 for j in range(n)]
        for i in range(n)
    ]

    # Current & Equal
    eq_w = [1.0 / n] * n
    eq_st = _stats_from_moments(eq_w, mu_ann, cov_mat, rf)

    # Deterministic random search (fast & zero external deps)
    rng = random.Random(42)
    best_min_var = (eq_w, eq_st["vol"])
    best_max_sharpe = (eq_w, eq_st["sharpe"])
    best_rp = (eq_w, float("inf"))
    target_rc = 1.0 / n

    def eval_candidate(w: List[float]) -> None:
        nonlocal best_min_var, best_max_sharpe, best_rp
        st = _stats_from_moments(w, mu_ann, cov_mat, rf)
        if st["vol"] < best_min_var[1]:
            best_min_var = (w, st["vol"])
        if st["sharpe"] > best_max_sharpe[1]:
            best_max_sharpe = (w, st["sharpe"])
        rc = _risk_contributions(w, cov_mat)
        rp_err = sum((r - target_rc) ** 2 for r in rc)
        if rp_err < best_rp[1]:
            best_rp = (w, rp_err)

    eval_candidate(cur_weights)
    # Mix of uniform Dirichlet and inverse-volatility-centered candidates
    inv_vol = [1.0 / max(1e-4, math.sqrt(max(cov_mat[i][i], 1e-8))) for i in range(n)]
    iv_sum = sum(inv_vol)
    eval_candidate([v / iv_sum for v in inv_vol])

    for i in range(1800):
        if i < 1200:
            raw = [rng.gammavariate(1.2, 1.0) for _ in range(n)]
        else:
            raw = [rng.gammavariate(3.0, 1.0) for _ in range(n)]
        s = sum(raw)
        w = [x / s for x in raw]
        if n >= 3 and max(w) > 0.55:
            continue
        eval_candidate(w)

    def pack(w: List[float]) -> Dict[str, Any]:
        st = _stats_from_moments(w, mu_ann, cov_mat, rf)
        rc = _risk_contributions(w, cov_mat)
        return {
            "weights": [round(x, 4) for x in w],
            "risk_contrib": [round(x, 4) for x in rc],
            "ret": round(st["ret"], 4),
            "vol": round(st["vol"], 4),
            "sharpe": round(st["sharpe"], 4),
        }

    return {
        "current": pack(cur_weights),
        "equal": pack(eq_w),
        "min_var": pack(best_min_var[0]),
        "risk_parity": pack(best_rp[0]),
        "max_sharpe": pack(best_max_sharpe[0]),
    }


def analyze_portfolio(
    holdings: List[Dict[str, Any]],
    fund_map: Dict[str, Dict[str, Any]],
    benchmark_series: Optional[List[Dict[str, Any]]] = None,
    rf: float = 0.02,
) -> Dict[str, Any]:
    """Comprehensive portfolio health check, look-through exposure, correlation & rebalance plan."""
    valid_rows: List[Dict[str, Any]] = []
    total_market_value = 0.0
    total_cost_value = 0.0

    for h in holdings:
        code = str(h.get("code", "")).strip()
        if code not in fund_map:
            continue
        fund = fund_map[code]
        latest_nav = float(fund["metrics"]["latest_nav"])
        shares = float(h.get("shares", 0.0))
        cost_nav = float(h.get("cost_nav", latest_nav))
        if shares <= 0:
            # Support importing by amount directly
            amount = float(h.get("amount", 0.0))
            if amount > 0 and latest_nav > 0:
                shares = amount / latest_nav
            else:
                continue
        mv = shares * latest_nav
        cv = shares * cost_nav
        pnl = mv - cv
        pnl_pct = pnl / cv if cv > 0 else 0.0
        share_class = str(h.get("share_class", "A")).upper()
        hold_days = int(h.get("hold_days", 180))

        total_market_value += mv
        total_cost_value += cv
        valid_rows.append(
            {
                "code": code,
                "name": fund["name"],
                "type": fund["type"],
                "sector": fund["sector"],
                "share_class": share_class,
                "hold_days": hold_days,
                "shares": round(shares, 2),
                "cost_nav": round(cost_nav, 4),
                "latest_nav": round(latest_nav, 4),
                "market_value": round(mv, 2),
                "cost_value": round(cv, 2),
                "pnl": round(pnl, 2),
                "pnl_pct": round(pnl_pct, 5),
                "daily_change": fund["metrics"].get("daily_change", 0.0),
                "mgmt_fee": fund.get("mgmt_fee", 0.012),
                "custody_fee": fund.get("custody_fee", 0.002),
                "sales_service_fee": fund.get("c_service_fee", 0.004) if share_class == "C" else 0.0,
                "sharpe": fund["metrics"].get("sharpe", 0.0),
                "max_drawdown": fund["metrics"].get("max_drawdown", 0.0),
            }
        )

    if not valid_rows or total_market_value <= 0:
        return {
            "empty": True,
            "summary": {
                "total_value": 0.0,
                "total_cost": 0.0,
                "total_pnl": 0.0,
                "total_pnl_pct": 0.0,
                "fund_count": 0,
            },
            "holdings": [],
            "allocation_by_type": [],
            "allocation_by_sector": [],
            "lookthrough_stocks": [],
            "correlation": {"codes": [], "names": [], "matrix": []},
            "optimization": {},
            "warnings": ["当前持仓为空，请在上方添加或导入支付宝基金持仓。"],
        }

    # Assign weights
    for r in valid_rows:
        r["weight"] = round(r["market_value"] / total_market_value, 5)
        r["annual_fee_drag"] = round(
            r["market_value"] * (r["mgmt_fee"] + r["custody_fee"] + r["sales_service_fee"]), 2
        )

    valid_rows.sort(key=lambda x: x["weight"], reverse=True)
    weights = [r["weight"] for r in valid_rows]
    codes = [r["code"] for r in valid_rows]

    # Allocation by type & sector
    by_type: Dict[str, float] = {}
    by_sector: Dict[str, float] = {}
    for r in valid_rows:
        by_type[r["type"]] = by_type.get(r["type"], 0.0) + r["weight"]
        by_sector[r["sector"]] = by_sector.get(r["sector"], 0.0) + r["weight"]

    # Look-through stock exposure (持仓穿透)
    stock_agg: Dict[str, Dict[str, Any]] = {}
    for r in valid_rows:
        fund = fund_map[r["code"]]
        for st in fund.get("top_holdings", []):
            eff_w = r["weight"] * float(st.get("weight", 0.0))
            if eff_w <= 0:
                continue
            sc = st["code"]
            if sc not in stock_agg:
                stock_agg[sc] = {
                    "code": sc,
                    "name": st["name"],
                    "industry": st.get("industry", "其他"),
                    "weight": 0.0,
                    "value": 0.0,
                    "sources": [],
                }
            stock_agg[sc]["weight"] += eff_w
            stock_agg[sc]["value"] += eff_w * total_market_value
            stock_agg[sc]["sources"].append(
                {"fund_code": r["code"], "fund_name": r["name"], "contrib": round(eff_w, 5)}
            )

    lookthrough_stocks = sorted(stock_agg.values(), key=lambda x: x["weight"], reverse=True)[:15]
    for st in lookthrough_stocks:
        st["weight"] = round(st["weight"], 5)
        st["value"] = round(st["value"], 2)

    # Synthetic portfolio NAV series for risk metrics & optimization
    series_map = {c: fund_map[c]["nav_series"] for c in codes}
    dates, aligned = align_series_by_date(series_map, min_overlap=10)
    port_metrics: Dict[str, Any] = {}
    port_nav_curve: Dict[str, Any] = {"dates": [], "portfolio": [], "benchmark": []}
    optimization: Dict[str, Any] = {}
    rets_matrix: List[List[float]] = []

    if len(dates) >= 15:
        rets_matrix = [daily_returns(aligned[c]) for c in codes]
        # Construct rebalanced daily-weighted synthetic portfolio NAV starting at 1.0
        p_nav = 1.0
        p_series = [{"date": dates[0], "nav": 1.0}]
        for t in range(len(dates) - 1):
            dr = sum(weights[i] * rets_matrix[i][t] for i in range(len(codes)))
            p_nav *= 1.0 + dr
            p_series.append({"date": dates[t + 1], "nav": p_nav})
        port_metrics = compute_metrics(p_series, benchmark_series, rf)
        optimization = _optimize_weights(rets_matrix, weights, rf)

        # Attach per-fund risk contribution & suggested rebalance deltas
        if "current" in optimization:
            for idx, r in enumerate(valid_rows):
                r["risk_contrib"] = optimization["current"]["risk_contrib"][idx]
        if "risk_parity" in optimization:
            rp_w = optimization["risk_parity"]["weights"]
            ms_w = optimization["max_sharpe"]["weights"]
            for idx, r in enumerate(valid_rows):
                r["rp_target_weight"] = rp_w[idx]
                r["rp_delta_amount"] = round((rp_w[idx] - r["weight"]) * total_market_value, 2)
                r["ms_target_weight"] = ms_w[idx]
                r["ms_delta_amount"] = round((ms_w[idx] - r["weight"]) * total_market_value, 2)

        # Downsampled chart vs CSI300
        bench_map = {p["date"]: float(p["nav"]) for p in (benchmark_series or [])}
        b_vals = [bench_map.get(d) for d in dates]
        b_base = next((v for v in b_vals if v and v > 0), None)
        n = len(dates)
        step = max(1, math.ceil(n / 150))
        idxs = list(range(0, n, step))
        if idxs[-1] != n - 1:
            idxs.append(n - 1)
        port_nav_curve = {
            "dates": [dates[i] for i in idxs],
            "portfolio": [round(p_series[i]["nav"], 4) for i in idxs],
            "benchmark": [
                round(b_vals[i] / b_base, 4) if (b_base and b_vals[i]) else None for i in idxs
            ],
        }

    corr = correlation_matrix(series_map)
    corr["names"] = [fund_map[c]["name"][:8] for c in corr["codes"]]

    # Health diagnostics & warnings
    warnings: List[str] = []
    # 1. Redundant high correlation pairs
    mat = corr["matrix"]
    for i in range(len(corr["codes"])):
        for j in range(i + 1, len(corr["codes"])):
            if mat[i][j] >= 0.88:
                warnings.append(
                    f"高相关性重复持仓：{fund_map[corr['codes'][i]]['name']} 与 {fund_map[corr['codes'][j]]['name']} 相关系数达 {mat[i][j]:.2f}，分散效果较弱。"
                )
    # 2. Single stock concentration
    if lookthrough_stocks and lookthrough_stocks[0]["weight"] >= 0.08:
        top_s = lookthrough_stocks[0]
        warnings.append(
            f"穿透重仓集中度较高：{top_s['name']}({top_s['code']}) 合计占比 {top_s['weight']*100:.2f}%（约 ¥{top_s['value']:.0f}）。"
        )
    # 3. Holding < 7 days warning
    for r in valid_rows:
        if r["hold_days"] < 7:
            warnings.append(
                f"短期赎回费提示：{r['name']} 当前持有 {r['hold_days']} 天（<7天），立即卖出将产生 1.50% 惩罚性赎回费。"
            )
        elif r["share_class"] == "C" and r["hold_days"] >= 365:
            warnings.append(
                f"A/C 份额优化提示：{r['name']} 为 C 类份额且已持有 {r['hold_days']} 天，继续长期持有销售服务费损耗可能高于 A 类。"
            )
    # 4. Sector concentration
    top_sec, top_sec_w = max(by_sector.items(), key=lambda x: x[1])
    if top_sec_w >= 0.45 and len(valid_rows) >= 2:
        warnings.append(f"行业暴露偏高：[{top_sec}] 板块占比达 {top_sec_w*100:.1f}%，建议适当增加低相关资产对冲。")
    if not warnings:
        warnings.append("组合分散度、费率结构与持有期限均处于较健康状态。")

    total_fee_drag = sum(r["annual_fee_drag"] for r in valid_rows)
    total_pnl = total_market_value - total_cost_value
    weighted_daily = sum(r["weight"] * r["daily_change"] for r in valid_rows)

    return {
        "empty": False,
        "summary": {
            "total_value": round(total_market_value, 2),
            "total_cost": round(total_cost_value, 2),
            "total_pnl": round(total_pnl, 2),
            "total_pnl_pct": round(total_pnl / total_cost_value, 5) if total_cost_value > 0 else 0.0,
            "daily_est_pnl": round(total_market_value * weighted_daily, 2),
            "daily_change": round(weighted_daily, 5),
            "annual_fee_drag": round(total_fee_drag, 2),
            "weighted_fee_rate": round(total_fee_drag / total_market_value, 5),
            "fund_count": len(valid_rows),
        },
        "metrics": port_metrics,
        "curve": port_nav_curve,
        "holdings": valid_rows,
        "allocation_by_type": [
            {"name": k, "weight": round(v, 4), "value": round(v * total_market_value, 2)}
            for k, v in sorted(by_type.items(), key=lambda x: x[1], reverse=True)
        ],
        "allocation_by_sector": [
            {"name": k, "weight": round(v, 4), "value": round(v * total_market_value, 2)}
            for k, v in sorted(by_sector.items(), key=lambda x: x[1], reverse=True)
        ],
        "lookthrough_stocks": lookthrough_stocks,
        "correlation": corr,
        "optimization": optimization,
        "warnings": warnings,
    }
