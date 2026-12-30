"""Local JSON persistence for Alipay holdings, watchlist, custom funds & market cache."""

from __future__ import annotations

import json
import os
import sys
import threading
from typing import Any, Dict, List

_LOCK = threading.Lock()

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.environ.get("DATA_DIR") or os.path.join(BASE_DIR, "data")


def _ensure_dir() -> None:
    os.makedirs(DATA_DIR, exist_ok=True)


def _read_json(filename: str, default: Any) -> Any:
    path = os.path.join(DATA_DIR, filename)
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _write_json(filename: str, data: Any) -> None:
    _ensure_dir()
    path = os.path.join(DATA_DIR, filename)
    tmp = path + ".tmp"
    with _LOCK:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)


DEFAULT_HOLDINGS: List[Dict[str, Any]] = [
    {"code": "005827", "shares": 4500.0, "cost_nav": 1.88, "share_class": "A", "hold_days": 420},
    {"code": "000311", "shares": 3800.0, "cost_nav": 2.42, "share_class": "A", "hold_days": 310},
    {"code": "161725", "shares": 5200.0, "cost_nav": 0.96, "share_class": "A", "hold_days": 265},
    {"code": "007300", "shares": 3000.0, "cost_nav": 1.52, "share_class": "C", "hold_days": 48},
    {"code": "001975", "shares": 6500.0, "cost_nav": 1.18, "share_class": "A", "hold_days": 510},
]


def has_holdings_file() -> bool:
    return os.path.exists(os.path.join(DATA_DIR, "holdings.json"))


def load_holdings() -> List[Dict[str, Any]]:
    data = _read_json("holdings.json", None)
    if data is None:
        return list(DEFAULT_HOLDINGS)
    return data if isinstance(data, list) else []


def save_holdings(holdings: List[Dict[str, Any]]) -> None:
    _write_json("holdings.json", holdings)


def load_watchlist() -> List[str]:
    data = _read_json("watchlist.json", None)
    if data is None:
        return ["005827", "161725", "007300", "012769", "001975"]
    return [str(x) for x in data] if isinstance(data, list) else []


def save_watchlist(codes: List[str]) -> None:
    seen = []
    for c in codes:
        c = str(c).strip()
        if c and c not in seen:
            seen.append(c)
    _write_json("watchlist.json", seen)


def load_market_cache() -> Dict[str, Any]:
    return _read_json("market_cache.json", {})


def save_market_cache(cache: Dict[str, Any]) -> None:
    _write_json("market_cache.json", cache)


def load_news_cache() -> Dict[str, Any]:
    return _read_json("news_cache.json", {})


def save_news_cache(data: Dict[str, Any]) -> None:
    _write_json("news_cache.json", data)


def load_advice_history() -> List[Dict[str, Any]]:
    data = _read_json("advice_history.json", [])
    return data if isinstance(data, list) else []


def save_advice_history(history: List[Dict[str, Any]]) -> None:
    _write_json("advice_history.json", history[-60:])


def load_custom_news() -> List[Dict[str, Any]]:
    data = _read_json("custom_news.json", [])
    return data if isinstance(data, list) else []


def save_custom_news(items: List[Dict[str, Any]]) -> None:
    _write_json("custom_news.json", items[-40:])


def load_settings() -> Dict[str, Any]:
    defaults = {
        "vision_provider": "local_ocr",  # local_ocr | gemini | openai
        "vision_api_key": "",
        "vision_base_url": "",
        "vision_model": "",
        "take_profit_pct": 0.15,
        "daily_budget": 100.0,
        "risk_profile": "balanced",  # conservative | balanced | aggressive
    }
    raw = _read_json("settings.json", {})
    if isinstance(raw, dict):
        defaults.update(raw)
    # Allow cloud env vars as fallback without writing secrets to disk
    if not defaults.get("vision_api_key"):
        if os.environ.get("GEMINI_API_KEY"):
            defaults["vision_provider"] = "gemini"
            defaults["vision_api_key"] = os.environ["GEMINI_API_KEY"].strip()
        elif os.environ.get("OPENAI_API_KEY"):
            defaults["vision_provider"] = "openai"
            defaults["vision_api_key"] = os.environ["OPENAI_API_KEY"].strip()
    return defaults


def save_settings(settings: Dict[str, Any]) -> None:
    _write_json("settings.json", settings)
