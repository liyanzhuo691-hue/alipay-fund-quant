"""Alipay A-Share Fund Quantitative Tool - Local HTTP Server & REST API."""

from __future__ import annotations

import csv
import hashlib
import hmac
import http.cookies
import io
import json
import mimetypes
import os
import re
import sys
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List

from quant.advisor import generate_daily_advice
from quant.backtest import compare_a_vs_c_fees, run_dca_backtest
from quant.data_provider import MarketDataStore
from quant.metrics import align_series_by_date, correlation_matrix, rolling_series_payload
from quant.news_fetcher import enrich_news_item, get_daily_news
from quant.portfolio import analyze_portfolio
from quant.screener import FUND_PRESETS, STOCK_PRESETS, screen_funds, screen_stocks
from quant.screenshot_parser import parse_holding_screenshot
from quant.storage import (
    DEFAULT_HOLDINGS,
    has_holdings_file,
    load_custom_news,
    load_holdings,
    load_settings,
    load_watchlist,
    save_custom_news,
    save_holdings,
    save_settings,
    save_watchlist,
)

BASE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
STATIC_DIR = os.path.join(BASE_DIR, "static")

STORE = MarketDataStore()

_SESSION_COOKIE = "quant_session"
_SESSION_TTL = 30 * 24 * 3600  # 30 days


def _app_password() -> str:
    return os.environ.get("APP_PASSWORD", "").strip()


def _signing_key() -> bytes:
    secret = os.environ.get("SECRET_KEY", "").strip()
    base = secret or f"alipay-quant::{_app_password()}"
    return hashlib.sha256(base.encode("utf-8")).digest()


def _make_session_token() -> str:
    exp = int(time.time()) + _SESSION_TTL
    msg = str(exp).encode("ascii")
    sig = hmac.new(_signing_key(), msg, hashlib.sha256).hexdigest()
    return f"{exp}.{sig}"


def _verify_session_token(token: str) -> bool:
    if not token or "." not in token:
        return False
    exp_str, sig = token.split(".", 1)
    try:
        exp = int(exp_str)
    except ValueError:
        return False
    if exp < int(time.time()):
        return False
    expected = hmac.new(_signing_key(), exp_str.encode("ascii"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig, expected)


def _is_authenticated(handler: BaseHTTPRequestHandler) -> bool:
    if not _app_password():
        return True
    raw_cookie = handler.headers.get("Cookie", "")
    if not raw_cookie:
        return False
    c = http.cookies.SimpleCookie()
    try:
        c.load(raw_cookie)
    except Exception:
        return False
    morsel = c.get(_SESSION_COOKIE)
    return bool(morsel and _verify_session_token(morsel.value))


def _set_cookie_json(
    handler: BaseHTTPRequestHandler,
    data: Any,
    cookie_val: str,
    max_age: int = _SESSION_TTL,
    status: int = 200,
) -> None:
    payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(payload)))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header(
        "Set-Cookie",
        f"{_SESSION_COOKIE}={cookie_val}; Path=/; Max-Age={max_age}; HttpOnly; SameSite=Lax",
    )
    handler.end_headers()
    handler.wfile.write(payload)


def _json_response(handler: BaseHTTPRequestHandler, data: Any, status: int = 200) -> None:
    payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(payload)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(payload)


def _read_json_body(handler: BaseHTTPRequestHandler) -> Dict[str, Any]:
    length = int(handler.headers.get("Content-Length", "0") or "0")
    if length <= 0:
        return {}
    raw = handler.rfile.read(length)
    try:
        return json.loads(raw.decode("utf-8"))
    except Exception:
        return {}


def _parse_csv_holdings(csv_text: str) -> List[Dict[str, Any]]:
    """Parse flexible Chinese/English CSV rows exported from Alipay notes or spreadsheets."""
    rows: List[Dict[str, Any]] = []
    reader = csv.reader(io.StringIO(csv_text.strip()))
    for row in reader:
        if not row:
            continue
        code = row[0].strip()
        if not re.fullmatch(r"\d{6}", code):
            continue  # skip header
        try:
            shares = float(row[1].strip()) if len(row) > 1 and row[1].strip() else 0.0
            cost_nav = float(row[2].strip()) if len(row) > 2 and row[2].strip() else 1.0
            share_class = row[3].strip().upper() if len(row) > 3 and row[3].strip() else "A"
            if share_class not in ("A", "C"):
                share_class = "A"
            hold_days = int(float(row[4].strip())) if len(row) > 4 and row[4].strip() else 180
        except ValueError:
            continue
        if shares > 0:
            STORE.add_or_lookup_fund(code)
            rows.append(
                {
                    "code": code,
                    "shares": shares,
                    "cost_nav": cost_nav,
                    "share_class": share_class,
                    "hold_days": hold_days,
                }
            )
    return rows


class QuantHTTPHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        # Keep console tidy
        return

    def _serve_static(self, rel_path: str) -> None:
        if rel_path in ("", "/"):
            rel_path = "index.html"
        rel_path = rel_path.lstrip("/").replace("\\", "/")
        if ".." in rel_path:
            _json_response(self, {"error": "Forbidden"}, 403)
            return
        full_path = os.path.join(STATIC_DIR, rel_path)
        if not os.path.isfile(full_path):
            full_path = os.path.join(STATIC_DIR, "index.html")
        ctype, _ = mimetypes.guess_type(full_path)
        if full_path.endswith(".js"):
            ctype = "application/javascript; charset=utf-8"
        elif full_path.endswith(".css"):
            ctype = "text/css; charset=utf-8"
        elif full_path.endswith(".html"):
            ctype = "text/html; charset=utf-8"
        elif full_path.endswith(".svg"):
            ctype = "image/svg+xml"
        elif full_path.endswith(".json"):
            ctype = "application/manifest+json; charset=utf-8"
        with open(full_path, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        try:
            if path == "/api/health":
                _json_response(self, {"status": "ok", "version": "1.0.0", "auth_enabled": bool(_app_password())})
                return

            if path == "/api/auth/status":
                _json_response(
                    self,
                    {"auth_enabled": bool(_app_password()), "authenticated": _is_authenticated(self)},
                )
                return

            # Public static assets allowed before login
            if path in ("/login", "/login.html", "/manifest.json", "/icon.svg"):
                self._serve_static("login.html" if path == "/login" else path)
                return

            # Enforce login when APP_PASSWORD is set
            if not _is_authenticated(self):
                if path.startswith("/api/"):
                    _json_response(self, {"error": "未登录，请先输入访问密码"}, 401)
                else:
                    self.send_response(302)
                    self.send_header("Location", "/login")
                    self.end_headers()
                return

            if path == "/api/overview":
                _json_response(self, STORE.get_market_overview())
                return

            if path == "/api/presets":
                funds = STORE.get_fund_list_enriched()
                fund_types = sorted({f["type"] for f in funds})
                fund_sectors = sorted({f["sector"] for f in funds})
                industries = sorted({s["industry"] for s in STORE.stocks})
                boards = sorted({s["board"] for s in STORE.stocks})
                _json_response(
                    self,
                    {
                        "fund_presets": FUND_PRESETS,
                        "stock_presets": STOCK_PRESETS,
                        "fund_types": fund_types,
                        "fund_sectors": fund_sectors,
                        "stock_industries": industries,
                        "stock_boards": boards,
                    },
                )
                return

            if path.startswith("/api/funds/"):
                code = path.split("/api/funds/", 1)[1].strip()
                if code in STORE.funds:
                    f = STORE.funds[code]
                    payload = dict(f)
                    navs = payload.pop("nav_series", [])
                    qs = urllib.parse.parse_qs(parsed.query)
                    days = int(qs.get("days", ["504"])[0] or "504")
                    window = navs[-days:] if days > 0 else navs
                    payload["series"] = rolling_series_payload(window, max_points=260)
                    # Add normalized benchmark aligned for direct comparison
                    bench_map = {p["date"]: float(p["nav"]) for p in STORE.benchmark_series}
                    dates = payload["series"]["dates"]
                    f_base = payload["series"]["nav"][0] if payload["series"]["nav"] else 1.0
                    b_vals = [bench_map.get(d) for d in dates]
                    b_base = next((v for v in b_vals if v and v > 0), None)
                    payload["series"]["nav_norm"] = [round(v / f_base, 4) for v in payload["series"]["nav"]]
                    payload["series"]["bench_norm"] = [
                        round(v / b_base, 4) if (b_base and v) else None for v in b_vals
                    ]
                    payload["in_watchlist"] = code in load_watchlist()
                    _json_response(self, payload)
                    return
                _json_response(self, {"error": f"未找到基金 {code}"}, 404)
                return

            if path == "/api/portfolio":
                holdings = load_holdings()
                res = analyze_portfolio(holdings, STORE.funds, STORE.benchmark_series, STORE.risk_free_rate)
                res["raw_holdings"] = holdings
                res["is_default_holdings"] = not has_holdings_file()
                _json_response(self, res)
                return

            if path == "/api/news":
                _json_response(self, get_daily_news(force_refresh=False))
                return

            if path == "/api/advisor/daily":
                holdings = load_holdings()
                port = analyze_portfolio(holdings, STORE.funds, STORE.benchmark_series, STORE.risk_free_rate)
                news = get_daily_news(force_refresh=False)
                settings = load_settings()
                report = generate_daily_advice(port, STORE.funds, news, settings)
                report["news"] = news
                _json_response(self, report)
                return

            if path == "/api/settings":
                cfg = load_settings()
                safe = dict(cfg)
                k = safe.get("vision_api_key", "")
                safe["has_vision_api_key"] = bool(k)
                safe["vision_api_key"] = (k[:4] + "..." + k[-4:]) if len(k) > 10 else ("***" if k else "")
                _json_response(self, safe)
                return

            if path == "/api/portfolio/export":
                holdings = load_holdings()
                buf = io.StringIO()
                writer = csv.writer(buf)
                writer.writerow(["code", "shares", "cost_nav", "share_class", "hold_days"])
                for h in holdings:
                    writer.writerow([
                        h.get("code", ""),
                        h.get("shares", 0),
                        h.get("cost_nav", 1.0),
                        h.get("share_class", "A"),
                        h.get("hold_days", 180),
                    ])
                csv_bytes = ("\ufeff" + buf.getvalue()).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="alipay_holdings.csv"')
                self.send_header("Content-Length", str(len(csv_bytes)))
                self.end_headers()
                self.wfile.write(csv_bytes)
                return

            if path == "/api/watchlist":
                codes = load_watchlist()
                items = []
                for c in codes:
                    if c in STORE.funds:
                        f = STORE.funds[c]
                        items.append(
                            {
                                "code": c,
                                "name": f["name"],
                                "type": f["type"],
                                "sector": f["sector"],
                                "latest_nav": f["metrics"]["latest_nav"],
                                "daily_change": f["metrics"]["daily_change"],
                                "ret_1y": f["metrics"]["ret_1y"],
                                "sharpe": f["metrics"]["sharpe"],
                                "max_drawdown": f["metrics"]["max_drawdown"],
                            }
                        )
                _json_response(self, {"codes": codes, "items": items})
                return

            if path.startswith("/api/"):
                _json_response(self, {"error": "API endpoint not found"}, 404)
                return

            self._serve_static(path)
        except Exception as exc:
            _json_response(self, {"error": f"服务器内部错误: {exc}"}, 500)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        body = _read_json_body(self)

        try:
            if path == "/api/auth/login":
                expected = _app_password()
                if not expected:
                    _json_response(self, {"ok": True, "auth_enabled": False})
                    return
                provided = str(body.get("password", ""))
                if not hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8")):
                    _json_response(self, {"error": "访问密码不正确"}, 401)
                    return
                _set_cookie_json(self, {"ok": True}, _make_session_token())
                return

            if path == "/api/auth/logout":
                _set_cookie_json(self, {"ok": True}, "", max_age=0)
                return

            if not _is_authenticated(self):
                _json_response(self, {"error": "未登录，请先输入访问密码"}, 401)
                return

            if path == "/api/refresh":
                codes = body.get("codes")
                res = STORE.refresh_live(codes if isinstance(codes, list) and codes else None)
                _json_response(self, res)
                return

            if path == "/api/funds/screen":
                preset = str(body.get("preset", "balanced"))
                weights = body.get("weights")
                filters = body.get("filters")
                ranked = screen_funds(STORE.get_fund_list_enriched(), preset, weights, filters)
                watch = set(load_watchlist())
                for item in ranked:
                    item["in_watchlist"] = item["code"] in watch
                _json_response(
                    self,
                    {
                        "count": len(ranked),
                        "preset": preset,
                        "data_source": STORE.data_source,
                        "items": ranked,
                    },
                )
                return

            if path == "/api/funds/add":
                code = str(body.get("code", "")).strip()
                if not re.fullmatch(r"\d{6}", code):
                    _json_response(self, {"error": "请输入有效的6位公募基金代码（如 110022）"}, 400)
                    return
                info = STORE.add_or_lookup_fund(code)
                if not info:
                    _json_response(self, {"error": "添加失败"}, 400)
                    return
                _json_response(
                    self,
                    {
                        "ok": True,
                        "code": code,
                        "name": info["name"],
                        "source": info.get("source", "demo"),
                        "message": f"已载入 {info['name']} ({code})",
                    },
                )
                return

            if path == "/api/funds/compare":
                codes = [str(c).strip() for c in body.get("codes", []) if str(c).strip() in STORE.funds][:5]
                days = int(body.get("days", 504) or 504)
                if len(codes) < 2:
                    _json_response(self, {"error": "请至少选择2只基金进行对比"}, 400)
                    return
                s_map = {c: STORE.funds[c]["nav_series"][-days:] for c in codes}
                dates, aligned = align_series_by_date(s_map, min_overlap=10)
                step = max(1, len(dates) // 180)
                idxs = list(range(0, len(dates), step))
                if idxs and idxs[-1] != len(dates) - 1:
                    idxs.append(len(dates) - 1)
                norm_curves = {}
                for c in codes:
                    base = aligned[c][0] if aligned[c] else 1.0
                    norm_curves[c] = [round(aligned[c][i] / base, 4) for i in idxs]
                corr = correlation_matrix(s_map)
                corr["names"] = [STORE.funds[c]["name"][:8] for c in corr["codes"]]
                summary = [
                    {
                        "code": c,
                        "name": STORE.funds[c]["name"],
                        "type": STORE.funds[c]["type"],
                        "sector": STORE.funds[c]["sector"],
                        "metrics": STORE.funds[c]["metrics"],
                    }
                    for c in codes
                ]
                _json_response(
                    self,
                    {
                        "dates": [dates[i] for i in idxs],
                        "curves": norm_curves,
                        "correlation": corr,
                        "summary": summary,
                    },
                )
                return

            if path == "/api/stocks/screen":
                preset = str(body.get("preset", "all_weather"))
                weights = body.get("weights")
                filters = body.get("filters")
                holders_map = STORE.stock_to_funds_map()
                ranked = screen_stocks(STORE.stocks, holders_map, preset, weights, filters)
                _json_response(
                    self,
                    {
                        "count": len(ranked),
                        "preset": preset,
                        "items": ranked,
                    },
                )
                return

            if path == "/api/backtest/dca":
                code = str(body.get("code", "005827")).strip()
                if code not in STORE.funds:
                    STORE.add_or_lookup_fund(code)
                if code not in STORE.funds:
                    _json_response(self, {"error": f"未找到基金 {code}"}, 404)
                    return
                fund = STORE.funds[code]
                res = run_dca_backtest(
                    nav_series=fund["nav_series"],
                    amount=float(body.get("amount", 1000.0)),
                    freq=str(body.get("freq", "monthly")),
                    lookback_days=int(body.get("lookback_days", 756)),
                    share_class=str(body.get("share_class", "A")),
                    purchase_fee_orig=float(body.get("purchase_fee_orig", 0.015)),
                    alipay_discount=float(body.get("alipay_discount", 0.1)),
                    sales_service_annual=float(body.get("sales_service_annual", fund.get("c_service_fee", 0.004))),
                    take_profit_pct=float(body.get("take_profit_pct", 0.25)),
                )
                res["code"] = code
                res["name"] = fund["name"]
                _json_response(self, res)
                return

            if path == "/api/fees/compare":
                res = compare_a_vs_c_fees(
                    amount=float(body.get("amount", 10000.0)),
                    a_purchase_orig=float(body.get("a_purchase_orig", 0.015)),
                    alipay_discount=float(body.get("alipay_discount", 0.1)),
                    c_sales_service_annual=float(body.get("c_sales_service_annual", 0.004)),
                )
                _json_response(self, res)
                return

            if path == "/api/portfolio/import-screenshot":
                images = body.get("images") or []
                if not images and body.get("image_base64"):
                    images = [body["image_base64"]]
                if not images:
                    _json_response(self, {"error": "请先选择至少一张持仓截图"}, 400)
                    return
                settings = load_settings()
                merged_items: List[Dict[str, Any]] = []
                raw_lines: List[str] = []
                seen_codes = set()
                engine_used = "windows_local_ocr"
                for img in images[:5]:
                    res = parse_holding_screenshot(str(img), STORE.funds, settings)
                    engine_used = res.get("engine", engine_used)
                    raw_lines.extend(res.get("raw_lines", [])[:40])
                    for it in res.get("items", []):
                        key = it["code"] or it["raw_name"]
                        if key in seen_codes:
                            continue
                        seen_codes.add(key)
                        merged_items.append(it)
                _json_response(
                    self,
                    {
                        "ok": True,
                        "engine": engine_used,
                        "image_count": len(images[:5]),
                        "count": len(merged_items),
                        "items": merged_items,
                        "raw_lines": raw_lines[:80],
                        "message": f"共识别 {len(images[:5])} 张截图、匹配 {len(merged_items)} 只持仓基金，请核对后点击确认导入。",
                    },
                )
                return

            if path == "/api/portfolio/apply-parsed":
                rows = body.get("items", [])
                mode = str(body.get("mode", "merge"))  # merge | replace
                if not isinstance(rows, list) or not rows:
                    _json_response(self, {"error": "没有可导入的持仓项"}, 400)
                    return
                cur = [] if mode == "replace" else load_holdings()
                cur_map = {h["code"]: h for h in cur if h.get("code")}
                added = 0
                for r in rows:
                    code = str(r.get("code", "")).strip()
                    if not re.fullmatch(r"\d{6}", code):
                        continue
                    STORE.add_or_lookup_fund(code)
                    latest_nav = STORE.funds[code]["metrics"]["latest_nav"]
                    amount = float(r.get("amount", 0) or 0)
                    pnl = float(r.get("holding_pnl", 0) or 0)
                    shares = float(r.get("shares", 0) or 0)
                    if amount > 0 and latest_nav > 0:
                        shares = amount / latest_nav
                        cost_val = max(0.01, amount - pnl)
                        cost_nav = cost_val / shares
                    elif shares > 0:
                        cost_nav = float(r.get("cost_nav", latest_nav) or latest_nav)
                    else:
                        continue
                    sc = "C" if str(r.get("share_class", "A")).upper() == "C" else "A"
                    hold_days = int(r.get("hold_days", 90) or 0)
                    cur_map[code] = {
                        "code": code,
                        "shares": round(shares, 4),
                        "cost_nav": round(cost_nav, 6),
                        "share_class": sc,
                        "hold_days": hold_days,
                    }
                    added += 1
                final_h = list(cur_map.values())
                save_holdings(final_h)
                res = analyze_portfolio(final_h, STORE.funds, STORE.benchmark_series, STORE.risk_free_rate)
                res["raw_holdings"] = final_h
                res["imported_count"] = added
                _json_response(self, res)
                return

            if path == "/api/news/refresh":
                _json_response(self, get_daily_news(force_refresh=True))
                return

            if path == "/api/news/custom":
                action = str(body.get("action", "add"))
                items = load_custom_news()
                if action == "delete":
                    idx = int(body.get("index", -1))
                    if 0 <= idx < len(items):
                        items.pop(idx)
                        save_custom_news(items)
                elif action == "clear":
                    save_custom_news([])
                else:
                    title = str(body.get("title", "")).strip()
                    if not title:
                        _json_response(self, {"error": "请输入新闻/消息内容"}, 400)
                        return
                    import datetime as _dt
                    summary = str(body.get("summary", "")).strip()
                    enriched = enrich_news_item(
                        title, "手动录入", _dt.datetime.now().strftime("%Y-%m-%d %H:%M"), summary
                    )
                    # Allow explicit sector/sentiment override if user picks them
                    if body.get("sector") and body["sector"] != "自动识别":
                        enriched["sectors"] = [str(body["sector"])]
                    if body.get("sentiment") in ("利好", "偏多", "中性", "偏空", "利空"):
                        map_s = {"利好": 0.75, "偏多": 0.35, "中性": 0.0, "偏空": -0.35, "利空": -0.75}
                        enriched["sentiment"] = body["sentiment"]
                        enriched["sentiment_score"] = map_s[body["sentiment"]]
                    items.insert(0, enriched)
                    save_custom_news(items)
                _json_response(self, get_daily_news(force_refresh=False))
                return

            if path == "/api/settings":
                cfg = load_settings()
                for key in ("vision_provider", "vision_base_url", "vision_model", "risk_profile"):
                    if key in body and body[key] is not None:
                        cfg[key] = str(body[key]).strip()
                if "vision_api_key" in body and str(body["vision_api_key"]).strip() and "***" not in str(body["vision_api_key"]):
                    cfg["vision_api_key"] = str(body["vision_api_key"]).strip()
                if body.get("clear_api_key"):
                    cfg["vision_api_key"] = ""
                if "take_profit_pct" in body:
                    cfg["take_profit_pct"] = max(0.05, min(2.0, float(body["take_profit_pct"])))
                if "daily_budget" in body:
                    cfg["daily_budget"] = max(10.0, float(body["daily_budget"]))
                save_settings(cfg)
                safe = dict(cfg)
                k = safe.get("vision_api_key", "")
                safe["has_vision_api_key"] = bool(k)
                safe["vision_api_key"] = (k[:4] + "..." + k[-4:]) if len(k) > 10 else ("***" if k else "")
                _json_response(self, {"ok": True, "settings": safe})
                return

            if path == "/api/sync/restore":
                restored_h = 0
                raw_h = body.get("holdings")
                if isinstance(raw_h, list) and raw_h:
                    clean_h = []
                    for item in raw_h:
                        code = str(item.get("code", "")).strip()
                        if not re.fullmatch(r"\d{6}", code):
                            continue
                        STORE.add_or_lookup_fund(code)
                        shares = float(item.get("shares", 0) or 0)
                        if shares <= 0:
                            continue
                        latest_nav = STORE.funds[code]["metrics"]["latest_nav"]
                        clean_h.append({
                            "code": code,
                            "shares": round(shares, 4),
                            "cost_nav": float(item.get("cost_nav", latest_nav) or latest_nav),
                            "share_class": "C" if str(item.get("share_class", "A")).upper() == "C" else "A",
                            "hold_days": int(item.get("hold_days", 90) or 0),
                        })
                    if clean_h:
                        save_holdings(clean_h)
                        restored_h = len(clean_h)
                if isinstance(body.get("watchlist"), list):
                    save_watchlist([str(c) for c in body["watchlist"]])
                if isinstance(body.get("custom_news"), list) and body["custom_news"]:
                    save_custom_news(body["custom_news"][:40])
                if isinstance(body.get("prefs"), dict):
                    cfg = load_settings()
                    p = body["prefs"]
                    if "daily_budget" in p:
                        cfg["daily_budget"] = max(10.0, float(p["daily_budget"]))
                    if "take_profit_pct" in p:
                        cfg["take_profit_pct"] = max(0.05, min(2.0, float(p["take_profit_pct"])))
                    if p.get("risk_profile") in ("conservative", "balanced", "aggressive"):
                        cfg["risk_profile"] = p["risk_profile"]
                    save_settings(cfg)
                cur_h = load_holdings()
                res = analyze_portfolio(cur_h, STORE.funds, STORE.benchmark_series, STORE.risk_free_rate)
                res["raw_holdings"] = cur_h
                res["is_default_holdings"] = not has_holdings_file()
                res["restored_count"] = restored_h
                _json_response(self, res)
                return

            if path == "/api/portfolio/holdings":
                action = str(body.get("action", "replace"))
                if action == "reset_demo":
                    save_holdings(list(DEFAULT_HOLDINGS))
                elif action == "import_csv":
                    csv_text = str(body.get("csv", ""))
                    parsed_rows = _parse_csv_holdings(csv_text)
                    if not parsed_rows:
                        _json_response(self, {"error": "CSV 中未识别到有效的 6 位基金持仓行（格式: 代码,份额,成本净值,A或C,持有天数）"}, 400)
                        return
                    save_holdings(parsed_rows)
                elif action == "upsert":
                    item = body.get("item", {})
                    code = str(item.get("code", "")).strip()
                    if not re.fullmatch(r"\d{6}", code):
                        _json_response(self, {"error": "请输入6位基金代码"}, 400)
                        return
                    STORE.add_or_lookup_fund(code)
                    latest_nav = STORE.funds[code]["metrics"]["latest_nav"]
                    shares = float(item.get("shares", 0) or 0)
                    amount = float(item.get("amount", 0) or 0)
                    holding_pnl = item.get("holding_pnl")
                    if shares <= 0 and amount > 0 and latest_nav > 0:
                        shares = amount / latest_nav
                    if shares <= 0:
                        _json_response(self, {"error": "请输入有效的持有份额或买入金额"}, 400)
                        return
                    if holding_pnl is not None and str(holding_pnl) != "" and amount > 0:
                        cost_nav = max(0.01, amount - float(holding_pnl)) / shares
                    else:
                        cost_nav = float(item.get("cost_nav", latest_nav) or latest_nav)
                    entry = {
                        "code": code,
                        "shares": round(shares, 4),
                        "cost_nav": round(cost_nav, 6),
                        "share_class": "C" if str(item.get("share_class", "A")).upper() == "C" else "A",
                        "hold_days": int(item.get("hold_days", 180) or 0),
                    }
                    cur = load_holdings()
                    replaced = False
                    for idx, h in enumerate(cur):
                        if h.get("code") == code:
                            cur[idx] = entry
                            replaced = True
                            break
                    if not replaced:
                        cur.append(entry)
                    save_holdings(cur)
                elif action == "delete":
                    code = str(body.get("code", "")).strip()
                    cur = [h for h in load_holdings() if h.get("code") != code]
                    save_holdings(cur)
                else:
                    holdings = body.get("holdings", [])
                    if isinstance(holdings, list):
                        save_holdings(holdings)

                cur_h = load_holdings()
                res = analyze_portfolio(cur_h, STORE.funds, STORE.benchmark_series, STORE.risk_free_rate)
                res["raw_holdings"] = cur_h
                _json_response(self, res)
                return

            if path == "/api/watchlist":
                codes = load_watchlist()
                action = str(body.get("action", "toggle"))
                code = str(body.get("code", "")).strip()
                if action == "toggle" and code:
                    if code in codes:
                        codes.remove(code)
                    else:
                        codes.append(code)
                    save_watchlist(codes)
                elif action == "replace" and isinstance(body.get("codes"), list):
                    save_watchlist(body["codes"])
                    codes = load_watchlist()
                _json_response(self, {"ok": True, "codes": codes})
                return

            _json_response(self, {"error": "API endpoint not found"}, 404)
        except Exception as exc:
            _json_response(self, {"error": f"请求处理失败: {exc}"}, 500)


def _detect_lan_ip() -> str:
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("223.5.5.5", 80))
        ip = s.getsockname()[0]
        s.close()
        if ip and not ip.startswith("127.") and not ip.startswith("198.18."):
            return ip
    except Exception:
        pass
    return "你的电脑局域网IP"


def run_server(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = False) -> None:
    import threading
    import webbrowser

    server = ThreadingHTTPServer((host, port), QuantHTTPHandler)
    local_url = f"http://127.0.0.1:{port}"
    print(f"支付宝 A 股基金量化工具已启动: {local_url}")
    if host == "0.0.0.0":
        lan_ip = _detect_lan_ip()
        print(f"手机/局域网访问地址 (同一 Wi-Fi 下打开): http://{lan_ip}:{port}")
        print("安全提示: 局域网模式无登录密码，请仅在可信的家庭/个人热点 Wi-Fi 下使用！")
    print(f"当前数据源: {STORE.data_source} | 基金池: {len(STORE.funds)} 只 | A股池: {len(STORE.stocks)} 只")
    print("按 Ctrl+C 停止服务")
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(local_url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n正在关闭服务...")
        server.shutdown()


if __name__ == "__main__":
    p = int(os.environ.get("PORT", "8765"))
    is_frozen = bool(getattr(sys, "frozen", False))
    open_b = "--open" in sys.argv or (is_frozen and not os.environ.get("PORT"))
    lan_mode = "--lan" in sys.argv or bool(os.environ.get("PORT")) or os.environ.get("CLOUD") == "1"
    for arg in sys.argv[1:]:
        if arg.isdigit():
            p = int(arg)
    run_server(host="0.0.0.0" if lan_mode else "127.0.0.1", port=p, open_browser=open_b)
