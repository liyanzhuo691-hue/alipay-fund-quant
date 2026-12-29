"""Automated tests for Alipay A-share Fund Quant Tool."""

from __future__ import annotations

import http.client
import json
import os
import sys
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from quant.advisor import generate_daily_advice
from quant.backtest import alipay_redemption_rate, compare_a_vs_c_fees, run_dca_backtest
from quant.data_provider import MarketDataStore
from quant.news_fetcher import enrich_news_item, get_daily_news, score_news_sentiment, tag_news_sectors
from quant.metrics import (
    bollinger_bands,
    compute_metrics,
    correlation,
    correlation_matrix,
    daily_returns,
    macd,
    max_drawdown_detail,
    rsi,
    sma,
    var_cvar,
)
from quant.portfolio import analyze_portfolio
from quant.screener import screen_funds, screen_stocks
from app import QuantHTTPHandler
from http.server import ThreadingHTTPServer


class TestMetrics(unittest.TestCase):
    def test_drawdown_and_returns(self) -> None:
        dates = [f"2025-01-{i:02d}" for i in range(1, 6)]
        navs = [1.0, 1.2, 0.9, 1.0, 1.25]
        dd = max_drawdown_detail(dates, navs)
        self.assertAlmostEqual(dd["max_drawdown"], -0.25, places=6)
        self.assertEqual(dd["peak_date"], "2025-01-02")
        self.assertEqual(dd["trough_date"], "2025-01-03")
        self.assertEqual(dd["recovery_date"], "2025-01-05")

    def test_indicators(self) -> None:
        vals = [1.0 + i * 0.01 for i in range(60)]
        self.assertIsNone(sma(vals, 20)[18])
        self.assertIsNotNone(sma(vals, 20)[19])
        m = macd(vals)
        self.assertEqual(len(m["dif"]), 60)
        r = rsi(vals, 14)
        self.assertGreater(r[-1], 95.0)
        bb = bollinger_bands(vals, 20, 2.0)
        self.assertGreater(bb["upper"][-1], bb["mid"][-1])

    def test_corr_and_var(self) -> None:
        x = [0.01, -0.02, 0.03, -0.01, 0.02]
        y = [0.02, -0.04, 0.06, -0.02, 0.04]
        self.assertAlmostEqual(correlation(x, y), 1.0, places=5)
        v95, cv95 = var_cvar(x, 0.95)
        self.assertGreaterEqual(cv95, v95)

    def test_compute_metrics_full(self) -> None:
        store = MarketDataStore()
        fund = store.funds["005827"]
        m = compute_metrics(fund["nav_series"], store.benchmark_series, 0.02)
        self.assertGreater(m["count"], 100)
        self.assertIn("sharpe", m)
        self.assertIn("alpha", m)
        self.assertIn("technicals", m)
        self.assertIn("trend_signal", m["technicals"])


class TestBacktestAndFees(unittest.TestCase):
    def test_alipay_redemption_rules(self) -> None:
        self.assertEqual(alipay_redemption_rate(3, "A"), 0.015)
        self.assertEqual(alipay_redemption_rate(3, "C"), 0.015)
        self.assertEqual(alipay_redemption_rate(30, "C"), 0.0)
        self.assertEqual(alipay_redemption_rate(30, "A"), 0.005)
        self.assertEqual(alipay_redemption_rate(730, "A"), 0.0)

    def test_a_vs_c_breakeven(self) -> None:
        res = compare_a_vs_c_fees(10000, 0.015, 0.1, 0.004)
        self.assertIsNotNone(res["breakeven_day"])
        self.assertGreaterEqual(res["breakeven_day"], 30)
        # At 3 years A should beat C
        s3y = [x for x in res["summary"] if x["days"] == 1095][0]
        self.assertEqual(s3y["save_with"], "A类")

    def test_dca_backtest(self) -> None:
        store = MarketDataStore()
        res = run_dca_backtest(
            store.funds["110020"]["nav_series"],
            amount=1000,
            freq="monthly",
            lookback_days=504,
            share_class="A",
            take_profit_pct=0.20,
        )
        self.assertIn("strategies", res)
        self.assertGreater(res["strategies"]["fixed_dca"]["trades"], 15)
        self.assertEqual(len(res["chart"]["dates"]), len(res["chart"]["fixed_equity"]))


class TestScreenerAndPortfolio(unittest.TestCase):
    def test_fund_and_stock_screener(self) -> None:
        store = MarketDataStore()
        ranked_f = screen_funds(store.get_fund_list_enriched(), preset="defensive")
        self.assertEqual(len(ranked_f), len(store.funds))
        self.assertGreaterEqual(ranked_f[0]["score"], ranked_f[-1]["score"])

        ranked_s = screen_stocks(store.stocks, store.stock_to_funds_map(), preset="value_dividend")
        self.assertEqual(len(ranked_s), len(store.stocks))
        self.assertGreater(ranked_s[0]["score"], 0)
        # Maotai should be held by multiple funds
        mt = [s for s in ranked_s if s["code"] == "600519"][0]
        self.assertGreaterEqual(mt["holding_fund_count"], 3)

    def test_portfolio_lookthrough_and_opt(self) -> None:
        store = MarketDataStore()
        holdings = [
            {"code": "005827", "shares": 5000, "cost_nav": 1.8, "share_class": "A", "hold_days": 300},
            {"code": "161725", "shares": 8000, "cost_nav": 0.9, "share_class": "C", "hold_days": 5},
            {"code": "000311", "shares": 3000, "cost_nav": 2.4, "share_class": "A", "hold_days": 400},
        ]
        res = analyze_portfolio(holdings, store.funds, store.benchmark_series)
        self.assertFalse(res["empty"])
        self.assertGreater(len(res["lookthrough_stocks"]), 0)
        self.assertEqual(res["lookthrough_stocks"][0]["code"], "600519")  # 重仓茅台穿透应排第一
        self.assertIn("risk_parity", res["optimization"])
        self.assertTrue(any("1.50%" in w for w in res["warnings"]))  # <7天惩罚费预警


class TestHTTPServerAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), QuantHTTPHandler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def _get(self, path: str) -> dict:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request("GET", path)
            resp = conn.getresponse()
            raw = resp.read().decode("utf-8")
            self.assertEqual(resp.status, 200, f"GET {path} failed: {resp.status} {raw}")
            return json.loads(raw)
        finally:
            conn.close()

    def _post(self, path: str, body: dict) -> dict:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            data = json.dumps(body).encode("utf-8")
            conn.request("POST", path, body=data, headers={"Content-Type": "application/json"})
            resp = conn.getresponse()
            raw = resp.read().decode("utf-8")
            self.assertEqual(resp.status, 200, f"POST {path} failed: {resp.status} {raw}")
            return json.loads(raw)
        finally:
            conn.close()

    def test_api_smoke(self) -> None:
        self.assertEqual(self._get("/api/health")["status"], "ok")
        ov = self._get("/api/overview")
        self.assertGreater(ov["fund_count"], 20)
        f_res = self._post("/api/funds/screen", {"preset": "balanced"})
        self.assertGreater(f_res["count"], 20)
        d = self._get("/api/funds/005827")
        self.assertEqual(d["code"], "005827")
        s_res = self._post("/api/stocks/screen", {"preset": "all_weather"})
        self.assertGreater(s_res["count"], 25)
        bt = self._post("/api/backtest/dca", {"code": "005827", "amount": 1000, "freq": "monthly", "lookback_days": 504})
        self.assertIn("strategies", bt)
        fee = self._post("/api/fees/compare", {"amount": 10000})
        self.assertIn("breakeven_day", fee)
        port = self._get("/api/portfolio")
        self.assertIn("summary", port)
        news = self._get("/api/news")
        self.assertGreater(news["count"], 0)
        adv = self._get("/api/advisor/daily")
        self.assertIn("actions", adv)
        self.assertIn("market_mood", adv)
        cfg = self._get("/api/settings")
        self.assertIn("vision_provider", cfg)
        cmp_res = self._post("/api/funds/compare", {"codes": ["005827", "161725", "007300"]})
        self.assertEqual(len(cmp_res["summary"]), 3)
        # Also verify static assets serve with 200 OK
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        for asset in ("/", "/styles.css", "/charts.js", "/app.js", "/manifest.json", "/icon.svg", "/login"):
            conn.request("GET", asset)
            r = conn.getresponse()
            body = r.read()
            self.assertEqual(r.status, 200, f"Asset {asset} failed")
            self.assertGreater(len(body), 100)
        conn.close()

    def test_password_auth_protection(self) -> None:
        old = os.environ.get("APP_PASSWORD")
        os.environ["APP_PASSWORD"] = "secret123"
        try:
            conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
            # Health check stays open
            conn.request("GET", "/api/health")
            r = conn.getresponse()
            data = json.loads(r.read().decode("utf-8"))
            self.assertEqual(r.status, 200)
            self.assertTrue(data["auth_enabled"])

            # Protected API returns 401
            conn.request("GET", "/api/overview")
            r = conn.getresponse()
            r.read()
            self.assertEqual(r.status, 401)

            # Wrong password fails
            conn.request(
                "POST", "/api/auth/login",
                body=json.dumps({"password": "wrong"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            r = conn.getresponse()
            r.read()
            self.assertEqual(r.status, 401)

            # Correct password succeeds and returns HttpOnly cookie
            conn.request(
                "POST", "/api/auth/login",
                body=json.dumps({"password": "secret123"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            r = conn.getresponse()
            r.read()
            self.assertEqual(r.status, 200)
            set_cookie = r.getheader("Set-Cookie") or ""
            self.assertIn("quant_session=", set_cookie)
            cookie_kv = set_cookie.split(";", 1)[0]

            # Authenticated request succeeds
            conn.request("GET", "/api/overview", headers={"Cookie": cookie_kv})
            r = conn.getresponse()
            r.read()
            self.assertEqual(r.status, 200)
            conn.close()
        finally:
            if old is None:
                os.environ.pop("APP_PASSWORD", None)
            else:
                os.environ["APP_PASSWORD"] = old


class TestNewsAndAdvisor(unittest.TestCase):
    def test_sentiment_and_tagging(self) -> None:
        s1, lbl1 = score_news_sentiment("美联储释放降息利好，标普500大涨创新高")
        self.assertGreater(s1, 0.3)
        self.assertIn(lbl1, ("利好", "偏多"))
        secs = tag_news_sectors("国际金价暴跌承压，央行购金放缓")
        self.assertIn("黄金避险", secs)
        s2, lbl2 = score_news_sentiment("国际金价暴跌承压，短期回调风险加大")
        self.assertLess(s2, -0.3)
        self.assertIn(lbl2, ("利空", "偏空"))

    def test_daily_advisor_combines_quant_and_news(self) -> None:
        store = MarketDataStore()
        holdings = [
            {"code": "017641", "shares": 450, "cost_nav": 1.50, "share_class": "A", "hold_days": 90},
            {"code": "020973", "shares": 190, "cost_nav": 1.25, "share_class": "C", "hold_days": 3},
            {"code": "022008", "shares": 280, "cost_nav": 1.03, "share_class": "C", "hold_days": 110},
        ]
        port = analyze_portfolio(holdings, store.funds, store.benchmark_series)
        news = {
            "source": "test",
            "last_updated": "2026-12-29",
            "count": 1,
            "items": [enrich_news_item("人形机器人板块暴跌利空承压回调风险", "测试", "2026-12-29")],
            "sector_summary": {
                "机器人AI": {"score": -0.8, "label": "利空", "count": 1, "headlines": [{"title": "机器人回调"}]},
            },
        }
        adv = generate_daily_advice(port, store.funds, news, {"daily_budget": 100, "take_profit_pct": 0.15})
        self.assertEqual(len(adv["actions"]), 3)
        rob = [a for a in adv["actions"] if a["code"] == "020973"][0]
        # <7d holding should never recommend an active sell amount
        self.assertEqual(rob["suggested_delta"], 0.0)


if __name__ == "__main__":
    unittest.main()
