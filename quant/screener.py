"""Multi-factor screener for Alipay A-share mutual funds (选基) & A-share stocks (选股)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from .metrics import percentile_rank

FUND_PRESETS: Dict[str, Dict[str, Any]] = {
    "balanced": {
        "name": "均衡成长",
        "desc": "兼顾收益、夏普比率、回撤控制与趋势动量",
        "weights": {"return": 25, "efficiency": 30, "risk": 20, "momentum": 15, "cost": 10},
    },
    "defensive": {
        "name": "稳健低回撤",
        "desc": "重仓风险控制与卡玛比率，适合底仓配置",
        "weights": {"return": 10, "efficiency": 25, "risk": 45, "momentum": 5, "cost": 15},
    },
    "momentum": {
        "name": "动量趋势",
        "desc": "聚焦近1/3/6月相对强度与均线多头排列",
        "weights": {"return": 30, "efficiency": 20, "risk": 10, "momentum": 35, "cost": 5},
    },
    "dca_smile": {
        "name": "定投微笑曲线",
        "desc": "偏向高弹性、低估值分位且长期Alpha稳健的基金",
        "weights": {"return": 20, "efficiency": 25, "risk": 15, "momentum": 20, "cost": 20},
    },
    "low_cost_index": {
        "name": "低费指数",
        "desc": "偏好低综合费率、合理规模与高流动性宽基/行业指数",
        "weights": {"return": 15, "efficiency": 20, "risk": 20, "momentum": 10, "cost": 35},
    },
}

STOCK_PRESETS: Dict[str, Dict[str, Any]] = {
    "all_weather": {
        "name": "多因子均衡",
        "desc": "价值 + 质量 + 成长 + 动量四因子等权综合",
        "weights": {"value": 25, "quality": 25, "growth": 25, "momentum": 25},
    },
    "value_dividend": {
        "name": "红利价值",
        "desc": "低PE/PB + 高股息率 + 稳健ROE",
        "weights": {"value": 50, "quality": 30, "growth": 10, "momentum": 10},
    },
    "growth_quality": {
        "name": "高质量成长",
        "desc": "高ROE护城河 + 高营收/净利增速",
        "weights": {"value": 10, "quality": 40, "growth": 40, "momentum": 10},
    },
    "trend_breakout": {
        "name": "趋势动量",
        "desc": "均线多头、MACD金叉、近20/60日强势股",
        "weights": {"value": 10, "quality": 20, "growth": 20, "momentum": 50},
    },
}


def _pct_score(values: List[float], target: Optional[float], higher_is_better: bool = True) -> float:
    if not values or target is None:
        return 50.0
    rank = percentile_rank(values, target)
    return rank if higher_is_better else (100.0 - rank)


def screen_funds(
    funds_enriched: List[Dict[str, Any]],
    preset: str = "balanced",
    weights: Optional[Dict[str, float]] = None,
    filters: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Score and rank Alipay funds with multi-factor percentile ranking."""
    w = dict(FUND_PRESETS.get(preset, FUND_PRESETS["balanced"])["weights"])
    if weights:
        for k in ("return", "efficiency", "risk", "momentum", "cost"):
            if k in weights and weights[k] is not None:
                w[k] = max(0.0, float(weights[k]))
    w_sum = sum(w.values()) or 1.0
    wn = {k: v / w_sum for k, v in w.items()}

    # Build universe distributions for cross-sectional ranking
    u_ret1y = [f["metrics"].get("ret_1y") or f["metrics"].get("total_return", 0.0) for f in funds_enriched]
    u_cagr = [f["metrics"].get("cagr", 0.0) for f in funds_enriched]
    u_sharpe = [f["metrics"].get("sharpe", 0.0) for f in funds_enriched]
    u_calmar = [f["metrics"].get("calmar", 0.0) for f in funds_enriched]
    u_alpha = [f["metrics"].get("alpha", 0.0) for f in funds_enriched]
    u_mdd = [abs(f["metrics"].get("max_drawdown", 0.0)) for f in funds_enriched]
    u_vol = [f["metrics"].get("annual_vol", 0.0) for f in funds_enriched]
    u_ret3m = [f["metrics"].get("ret_3m") or 0.0 for f in funds_enriched]
    u_ret1m = [f["metrics"].get("ret_1m") or 0.0 for f in funds_enriched]
    u_fee = [f.get("mgmt_fee", 0.01) + f.get("custody_fee", 0.002) for f in funds_enriched]

    flt = filters or {}
    fund_type = (flt.get("type") or "").strip()
    sector = (flt.get("sector") or "").strip()
    keyword = (flt.get("keyword") or "").strip().lower()
    min_sharpe = flt.get("min_sharpe")
    max_mdd = flt.get("max_mdd")  # positive fraction e.g. 0.30
    max_fee = flt.get("max_fee")  # annual total mgmt+custody e.g. 0.015
    min_scale = flt.get("min_scale")  # 亿

    scored: List[Dict[str, Any]] = []
    for f in funds_enriched:
        m = f["metrics"]
        tech = m.get("technicals", {})

        # Factor 1: Return
        r1y = m.get("ret_1y") if m.get("ret_1y") is not None else m.get("total_return", 0.0)
        s_ret = 0.55 * _pct_score(u_ret1y, r1y, True) + 0.45 * _pct_score(u_cagr, m.get("cagr", 0.0), True)

        # Factor 2: Efficiency
        s_eff = (
            0.45 * _pct_score(u_sharpe, m.get("sharpe", 0.0), True)
            + 0.30 * _pct_score(u_calmar, m.get("calmar", 0.0), True)
            + 0.25 * _pct_score(u_alpha, m.get("alpha", 0.0), True)
        )

        # Factor 3: Risk (lower drawdown & vol = higher score)
        s_risk = 0.60 * _pct_score(u_mdd, abs(m.get("max_drawdown", 0.0)), False) + 0.40 * _pct_score(
            u_vol, m.get("annual_vol", 0.0), False
        )

        # Factor 4: Momentum (for dca_smile, reward lower percentile / oversold)
        if preset == "dca_smile":
            pct = tech.get("nav_percentile", 50.0)
            s_mom = max(10.0, 100.0 - pct) * 0.65 + _pct_score(u_ret3m, m.get("ret_3m") or 0.0, True) * 0.35
        else:
            rsi_val = tech.get("rsi14")
            rsi_bonus = 75.0 if (rsi_val is not None and 45 <= rsi_val <= 70) else (45.0 if (rsi_val is not None and rsi_val > 75) else 55.0)
            s_mom = (
                0.45 * _pct_score(u_ret3m, m.get("ret_3m") or 0.0, True)
                + 0.30 * _pct_score(u_ret1m, m.get("ret_1m") or 0.0, True)
                + 0.25 * rsi_bonus
            )

        # Factor 5: Cost & scale suitability
        total_fee = f.get("mgmt_fee", 0.01) + f.get("custody_fee", 0.002)
        scale = f.get("scale_yi", 20.0)
        if 5.0 <= scale <= 200.0:
            scale_score = 90.0
        elif 2.0 <= scale < 5.0 or 200.0 < scale <= 500.0:
            scale_score = 70.0
        else:
            scale_score = 45.0
        s_cost = 0.70 * _pct_score(u_fee, total_fee, False) + 0.30 * scale_score

        total_score = (
            wn["return"] * s_ret
            + wn["efficiency"] * s_eff
            + wn["risk"] * s_risk
            + wn["momentum"] * s_mom
            + wn["cost"] * s_cost
        )

        # Hard filters
        if fund_type and fund_type != "全部" and f.get("type") != fund_type:
            continue
        if sector and sector != "全部" and f.get("sector") != sector:
            continue
        if keyword:
            hay = f"{f.get('code','')} {f.get('name','')} {f.get('manager','')} {f.get('sector','')} {f.get('company','')}".lower()
            if keyword not in hay:
                continue
        if min_sharpe is not None and m.get("sharpe", 0.0) < float(min_sharpe):
            continue
        if max_mdd is not None and abs(m.get("max_drawdown", 0.0)) > float(max_mdd):
            continue
        if max_fee is not None and total_fee > float(max_fee):
            continue
        if min_scale is not None and scale < float(min_scale):
            continue

        # Action tag
        nav_pct = tech.get("nav_percentile", 50.0)
        trend = tech.get("trend_signal", "")
        if total_score >= 72 and nav_pct <= 60:
            signal = "重点关注"
        elif nav_pct <= 35 and m.get("sharpe", 0.0) >= 0.3:
            signal = "低位定投"
        elif "多头" in trend and total_score >= 60:
            signal = "顺势持有"
        elif total_score < 42:
            signal = "谨慎观望"
        else:
            signal = "均衡配置"

        item = dict(f)
        item.pop("nav_series", None)
        item["score"] = round(total_score, 1)
        item["signal"] = signal
        item["factor_scores"] = {
            "return": round(s_ret, 1),
            "efficiency": round(s_eff, 1),
            "risk": round(s_risk, 1),
            "momentum": round(s_mom, 1),
            "cost": round(s_cost, 1),
        }
        item["total_annual_fee"] = round(total_fee, 4)
        scored.append(item)

    scored.sort(key=lambda x: x["score"], reverse=True)
    for idx, item in enumerate(scored, start=1):
        item["rank"] = idx
    return scored


def screen_stocks(
    stocks: List[Dict[str, Any]],
    fund_holders_map: Dict[str, List[Dict[str, Any]]],
    preset: str = "all_weather",
    weights: Optional[Dict[str, float]] = None,
    filters: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Multi-factor A-share stock screener with reverse fund lookup (以股选基)."""
    w = dict(STOCK_PRESETS.get(preset, STOCK_PRESETS["all_weather"])["weights"])
    if weights:
        for k in ("value", "quality", "growth", "momentum"):
            if k in weights and weights[k] is not None:
                w[k] = max(0.0, float(weights[k]))
    w_sum = sum(w.values()) or 1.0
    wn = {k: v / w_sum for k, v in w.items()}

    u_pe = [s["pe"] for s in stocks if s.get("pe", 0) > 0]
    u_pb = [s["pb"] for s in stocks if s.get("pb", 0) > 0]
    u_div = [s["dividend_yield"] for s in stocks]
    u_roe = [s["roe"] for s in stocks]
    u_rev = [s["rev_growth"] for s in stocks]
    u_prof = [s["profit_growth"] for s in stocks]
    u_m20 = [s["ret_20d"] for s in stocks]
    u_m60 = [s["ret_60d"] for s in stocks]
    u_pe_pct = [s["pe_percentile"] for s in stocks]

    flt = filters or {}
    industry = (flt.get("industry") or "").strip()
    board = (flt.get("board") or "").strip()
    keyword = (flt.get("keyword") or "").strip().lower()
    max_pe = flt.get("max_pe")
    min_roe = flt.get("min_roe")
    min_div = flt.get("min_div")
    only_with_funds = bool(flt.get("only_with_funds", False))

    results: List[Dict[str, Any]] = []
    for s in stocks:
        pe_val = s["pe"] if s.get("pe", 0) > 0 else 999.0
        s_value = (
            0.35 * _pct_score(u_pe, pe_val, False)
            + 0.20 * _pct_score(u_pb, s["pb"], False)
            + 0.25 * _pct_score(u_div, s["dividend_yield"], True)
            + 0.20 * _pct_score(u_pe_pct, s["pe_percentile"], False)
        )
        s_quality = (
            0.65 * _pct_score(u_roe, s["roe"], True)
            + 0.35 * (85.0 if s.get("market_cap_yi", 0) >= 1000 else (70.0 if s.get("market_cap_yi", 0) >= 300 else 55.0))
        )
        s_growth = 0.45 * _pct_score(u_rev, s["rev_growth"], True) + 0.55 * _pct_score(u_prof, s["profit_growth"], True)
        macd_bonus = 82.0 if s.get("macd_signal") == "金叉" else (68.0 if s.get("macd_signal") == "多头" else (42.0 if s.get("macd_signal") == "空头" else 30.0))
        s_mom = (
            0.40 * _pct_score(u_m20, s["ret_20d"], True)
            + 0.35 * _pct_score(u_m60, s["ret_60d"], True)
            + 0.25 * macd_bonus
        )

        total_score = (
            wn["value"] * s_value
            + wn["quality"] * s_quality
            + wn["growth"] * s_growth
            + wn["momentum"] * s_mom
        )

        holders = fund_holders_map.get(s["code"], [])

        if industry and industry != "全部" and s.get("industry") != industry:
            continue
        if board and board != "全部" and s.get("board") != board:
            continue
        if keyword:
            hay = f"{s['code']} {s['name']} {s['industry']} {s.get('board','')}".lower()
            if keyword not in hay:
                continue
        if max_pe is not None and (s.get("pe", 999) <= 0 or s["pe"] > float(max_pe)):
            continue
        if min_roe is not None and s["roe"] < float(min_roe):
            continue
        if min_div is not None and s["dividend_yield"] < float(min_div):
            continue
        if only_with_funds and not holders:
            continue

        if s["pe_percentile"] <= 30 and s["roe"] >= 12:
            signal = "低估优质"
        elif s.get("macd_signal") == "金叉" and s["ret_20d"] > 0:
            signal = "趋势转强"
        elif s["dividend_yield"] >= 3.5:
            signal = "高股息红利"
        elif total_score >= 70:
            signal = "综合强势"
        elif s["pe_percentile"] >= 80:
            signal = "估值偏高"
        else:
            signal = "中性观察"

        item = dict(s)
        item["score"] = round(total_score, 1)
        item["signal"] = signal
        item["factor_scores"] = {
            "value": round(s_value, 1),
            "quality": round(s_quality, 1),
            "growth": round(s_growth, 1),
            "momentum": round(s_mom, 1),
        }
        item["holding_funds"] = sorted(holders, key=lambda x: x["weight"], reverse=True)
        item["holding_fund_count"] = len(holders)
        results.append(item)

    results.sort(key=lambda x: x["score"], reverse=True)
    for idx, item in enumerate(results, start=1):
        item["rank"] = idx
    return results
