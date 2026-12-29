"""Daily portfolio action advisor combining Quantitative metrics + Risk + Fees + Daily News."""

from __future__ import annotations

import datetime as _dt
from typing import Any, Dict, List, Optional

from .storage import load_advice_history, save_advice_history


def _round_trade(val: float, total_val: float) -> int:
    """Round suggested rebalance amount to clean Alipay-friendly increments."""
    if total_val < 5000:
        step = 10
    elif total_val < 30000:
        step = 50
    else:
        step = 100
    return int(round(val / step) * step)


def generate_daily_advice(
    portfolio: Dict[str, Any],
    fund_map: Dict[str, Dict[str, Any]],
    news_bundle: Dict[str, Any],
    settings: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Produce per-holding daily add/reduce/hold recommendations fusing quant + news."""
    cfg = settings or {}
    take_profit_pct = float(cfg.get("take_profit_pct", 0.15) or 0.15)
    daily_budget = float(cfg.get("daily_budget", 100.0) or 100.0)
    risk_profile = str(cfg.get("risk_profile", "balanced"))

    now = _dt.datetime.now()
    today = now.strftime("%Y-%m-%d")

    if portfolio.get("empty") or not portfolio.get("holdings"):
        return {
            "date": today,
            "generated_at": now.strftime("%Y-%m-%d %H:%M:%S"),
            "overall_summary": "当前持仓为空，请先上传截图或添加持仓后再生成每日建议。",
            "news_source": news_bundle.get("source", "demo"),
            "market_mood": "中性",
            "actions": [],
            "action_counts": {"add": 0, "reduce": 0, "hold": 0},
            "daily_plan": [],
        }

    holdings = portfolio["holdings"]
    total_val = float(portfolio["summary"]["total_value"] or 0.0)
    sec_news = news_bundle.get("sector_summary", {})
    macro_news = sec_news.get("宏观综合", {"score": 0.0, "label": "中性", "count": 0, "headlines": []})

    # Detect overall market mood from all news items
    all_scores = [float(it.get("sentiment_score", 0.0)) for it in news_bundle.get("items", [])[:25]]
    avg_mood = sum(all_scores) / len(all_scores) if all_scores else 0.0
    if avg_mood >= 0.22:
        market_mood = "偏暖乐观"
    elif avg_mood <= -0.22:
        market_mood = "偏冷谨慎"
    else:
        market_mood = "震荡分化"

    # Risk profile tolerance multiplier
    if risk_profile == "conservative":
        eq_target_max = 0.20
        single_cap = 0.22
    elif risk_profile == "aggressive":
        eq_target_max = 0.35
        single_cap = 0.32
    else:
        eq_target_max = 0.25
        single_cap = 0.26

    # Check if user has duplicate US stock overlap (e.g., S&P500 + US Growth)
    us_funds = [h for h in holdings if h.get("sector") == "美股海外"]
    small_us_codes = {h["code"] for h in us_funds if h["weight"] < 0.04} if len(us_funds) >= 2 else set()

    # Check bond / defense ratio
    bond_weight = sum(h["weight"] for h in holdings if h.get("type") == "债券型")

    actions: List[Dict[str, Any]] = []
    daily_plan: List[str] = []

    for h in holdings:
        code = h["code"]
        fund = fund_map.get(code, {})
        m = fund.get("metrics", {})
        tech = m.get("technicals", {})
        sector = h.get("sector", "")
        ftype = h.get("type", "")
        w = float(h.get("weight", 0.0))
        mv = float(h.get("market_value", 0.0))
        pnl_pct = float(h.get("pnl_pct", 0.0))
        rc = float(h.get("risk_contrib", w) or w)
        hold_days = int(h.get("hold_days", 90))
        sc = h.get("share_class", "A")

        quant_reasons: List[str] = []
        news_reasons: List[str] = []
        risk_notes: List[str] = []

        # --- 1. Quantitative Score [-3, +3] ---
        q_score = 0.0
        rsi14 = tech.get("rsi14")
        nav_pct = tech.get("nav_percentile", 50.0)
        trend = tech.get("trend_signal", "数据较短")
        ret_1m = m.get("ret_1m") or 0.0
        macd_sig = tech.get("macd_signal", "")

        if ftype == "债券型":
            if bond_weight < 0.18:
                q_score += 1.4
                quant_reasons.append(f"防御短债占比仅 {bond_weight*100:.1f}%（建议 20%~30% 压舱）")
            else:
                q_score += 0.2
                quant_reasons.append(f"固收底仓占比 {bond_weight*100:.1f}%，稳健达标")
        else:
            if nav_pct <= 30:
                q_score += 1.1
                quant_reasons.append(f"净值历史分位 {nav_pct:.0f}%（偏低估区间）")
            elif nav_pct >= 80:
                q_score -= 1.0
                quant_reasons.append(f"净值历史分位 {nav_pct:.0f}%（偏高位区间）")
            else:
                quant_reasons.append(f"净值历史分位 {nav_pct:.0f}%（中性）")

            if rsi14 is not None:
                if rsi14 <= 38:
                    q_score += 0.9
                    quant_reasons.append(f"RSI(14)={rsi14:.1f} 超卖反弹预期")
                elif rsi14 >= 72:
                    q_score -= 1.1
                    quant_reasons.append(f"RSI(14)={rsi14:.1f} 短期超买过热")

            if "强势多头" in trend:
                q_score += 0.4
                quant_reasons.append(f"均线{trend}，MACD {macd_sig}")
            elif "空头" in trend:
                q_score -= 0.4
                quant_reasons.append(f"均线{trend}，短期弱势")

            if ret_1m >= 0.08 and ftype in ("指数型", "股票型", "混合型"):
                q_score -= 0.45
                quant_reasons.append(f"近1月急涨 {ret_1m*100:+.1f}%，防追高回调")

        # --- 2. Portfolio Risk & Position Score [-2.5, +1.5] ---
        r_score = 0.0
        if w > single_cap and ftype != "债券型":
            r_score -= 1.2
            risk_notes.append(f"单只占比 {w*100:.1f}% 超出参考上限 {single_cap*100:.0f}%")
        if rc >= eq_target_max and ftype != "债券型" and rc > w * 1.4:
            r_score -= 1.0
            risk_notes.append(f"资金仅占 {w*100:.1f}% 却贡献 {rc*100:.1f}% 波动风险")
        if pnl_pct >= take_profit_pct and ftype != "债券型":
            r_score -= 1.6
            risk_notes.append(f"累计浮盈 {pnl_pct*100:+.1f}% 已触发止盈线(+{take_profit_pct*100:.0f}%)")
        elif pnl_pct <= -0.10 and nav_pct <= 45 and w < single_cap:
            r_score += 0.7
            quant_reasons.append(f"浮亏 {pnl_pct*100:.1f}% 但估值分位不高，适合分批摊低成本")
        if code in small_us_codes:
            risk_notes.append("与同组合美股宽基底层高度重合且仓位过小（碎仓），建议合并精简")
        elif w < 0.03 and ftype != "债券型":
            risk_notes.append(f"占比仅 {w*100:.1f}%（碎仓），对组合收益弹性有限")

        # --- 3. Fee / Holding Period Guardrails ---
        locked_short = False
        if hold_days < 7:
            locked_short = True
            risk_notes.append(f"持有仅 {hold_days} 天（<7天），卖出将扣 1.50% 惩罚性赎回费，今日禁卖")
        elif sc == "C" and hold_days >= 365:
            risk_notes.append(f"C类已持有 {hold_days} 天，按日销售服务费长期偏高，后续可考虑转 A 类")

        # --- 4. Daily News Sentiment Score [-1.8, +1.8] ---
        sn = sec_news.get(sector) or macro_news
        n_raw = float(sn.get("score", 0.0))
        n_cnt = int(sn.get("count", 0))
        n_label = sn.get("label", "中性")
        headlines = sn.get("headlines", [])
        n_score = max(-1.6, min(1.6, n_raw * 1.8))
        if headlines:
            news_reasons.append(f"【{sector}】今日{n_cnt}条相关消息，综合情绪「{n_label}」({n_raw:+.2f})")
            news_reasons.append(f"要点：{headlines[0]['title'][:52]}")
        else:
            news_reasons.append(f"今日无强相关【{sector}】突发消息，以量化与仓位纪律为主")

        # Combine total score
        total_score = q_score + r_score + n_score

        # Decide exact actionable rating & suggested RMB amount
        suggested_delta = 0.0
        action_type = "hold"
        if code in small_us_codes:
            action = "合并精简"
            action_type = "reduce"
            suggested_delta = -mv if not locked_short else 0.0
        elif locked_short and total_score <= -0.8:
            action = "锁定期·勿卖"
            action_type = "hold"
            suggested_delta = 0.0
        elif pnl_pct >= take_profit_pct and ftype != "债券型":
            action = "分批止盈"
            action_type = "reduce"
            suggested_delta = -_round_trade(mv * 0.25, total_val)
        elif total_score <= -1.6 or (rc >= 0.26 and w > 0.08 and n_raw <= 0.1 and ftype != "债券型"):
            action = "逢高减仓"
            action_type = "reduce"
            suggested_delta = -_round_trade(min(mv * 0.20, max(daily_budget, mv * 0.12)), total_val)
        elif total_score <= -0.85 and w > single_cap * 0.9:
            action = "小幅减仓"
            action_type = "reduce"
            suggested_delta = -_round_trade(min(mv * 0.12, daily_budget), total_val)
        elif total_score >= 1.35:
            action = "建议加仓"
            action_type = "add"
            suggested_delta = _round_trade(daily_budget * 1.2, total_val)
        elif total_score >= 0.55:
            action = "小幅加仓"
            action_type = "add"
            suggested_delta = _round_trade(daily_budget * 0.7, total_val)
        elif ftype == "QDII" or w >= 0.12:
            action = "定投持有"
            action_type = "hold"
            suggested_delta = 0.0
        else:
            action = "持有观望"
            action_type = "hold"
            suggested_delta = 0.0

        # Ensure non-zero clean number for active add/reduce
        if action_type == "add" and suggested_delta < 10:
            suggested_delta = max(10, _round_trade(daily_budget, total_val))
        if action_type == "reduce" and abs(suggested_delta) < 10 and mv >= 20 and not locked_short:
            suggested_delta = -min(round(mv), 50)

        actions.append(
            {
                "code": code,
                "name": h["name"],
                "sector": sector,
                "share_class": sc,
                "market_value": mv,
                "weight": w,
                "pnl_pct": pnl_pct,
                "risk_contrib": rc,
                "hold_days": hold_days,
                "action": action,
                "action_type": action_type,  # add | reduce | hold
                "suggested_delta": round(suggested_delta, 2),
                "total_score": round(total_score, 2),
                "score_breakdown": {
                    "quant": round(q_score, 2),
                    "risk": round(r_score, 2),
                    "news": round(n_score, 2),
                },
                "news_sentiment": n_label,
                "news_count": n_cnt,
                "headlines": headlines,
                "quant_reasons": quant_reasons,
                "news_reasons": news_reasons,
                "risk_notes": risk_notes,
            }
        )

    # Sort: reduce/profit-take first, then add, then hold
    order = {"reduce": 0, "add": 1, "hold": 2}
    actions.sort(key=lambda x: (order[x["action_type"]], -abs(x["total_score"])))

    add_list = [a for a in actions if a["action_type"] == "add"]
    red_list = [a for a in actions if a["action_type"] == "reduce"]
    hold_list = [a for a in actions if a["action_type"] == "hold"]

    if red_list:
        names = "、".join(f"{a['name'][:8]}({a['action']}约¥{abs(a['suggested_delta']):.0f})" for a in red_list[:2])
        daily_plan.append(f"控风险/精简：{names}")
    if add_list:
        names = "、".join(f"{a['name'][:8]}(+{a['suggested_delta']:.0f}元)" for a in add_list[:2])
        daily_plan.append(f"增量低吸/平衡：{names}")
    if not red_list and not add_list:
        daily_plan.append("今日量化信号与消息面整体平稳，维持现有持仓与既定定投节奏即可。")

    summary = (
        f"今日({today})市场消息面情绪「{market_mood}」；"
        f"共诊断 {len(actions)} 只持仓：{len(red_list)} 只建议减仓/精简，"
        f"{len(add_list)} 只建议加仓/平衡，{len(hold_list)} 只继续持有/定投。"
    )

    report = {
        "date": today,
        "generated_at": now.strftime("%Y-%m-%d %H:%M:%S"),
        "market_mood": market_mood,
        "news_source": news_bundle.get("source", "demo"),
        "news_updated": news_bundle.get("last_updated", ""),
        "daily_budget": daily_budget,
        "take_profit_pct": take_profit_pct,
        "risk_profile": risk_profile,
        "overall_summary": summary,
        "daily_plan": daily_plan,
        "action_counts": {"add": len(add_list), "reduce": len(red_list), "hold": len(hold_list)},
        "actions": actions,
    }

    # Save one snapshot per day into history
    history = load_advice_history()
    snapshot = {
        "date": today,
        "generated_at": report["generated_at"],
        "market_mood": market_mood,
        "overall_summary": summary,
        "action_counts": report["action_counts"],
        "highlights": [
            {"code": a["code"], "name": a["name"][:10], "action": a["action"], "delta": a["suggested_delta"]}
            for a in (red_list + add_list)[:5]
        ],
    }
    history = [h for h in history if h.get("date") != today]
    history.append(snapshot)
    save_advice_history(history)
    report["history"] = list(reversed(history[-10:]))
    return report
