"""Daily financial news fetcher, sector tagger & Chinese sentiment analyzer."""

from __future__ import annotations

import datetime as _dt
import json
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Tuple

AUTO_REFRESH_TTL_SECONDS = 1800  # 30 分钟内复用缓存，超过或无缓存则自动联网更新

from .storage import load_custom_news, load_news_cache, save_news_cache

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
}

# Mapping fund sectors/themes to news keywords
SECTOR_KEYWORDS: Dict[str, List[str]] = {
    "黄金避险": ["黄金", "金价", "贵金属", "伦敦金", "现货金", "央行购金", "comex", "au9999", "避险"],
    "美股海外": ["美股", "标普", "纳斯达克", "纳指", "道琼斯", "美联储", "fed", "英伟达", "微软", "苹果", "美国通胀", "非农", "降息", "cpi", "美元"],
    "宽基指数": ["a股", "沪深300", "上证", "深证", "中证", "大盘", "北向资金", "外资", "宽基", "etf", "降准", "政治局", "国常会", "稳增长", "印花税"],
    "机器人AI": ["机器人", "人形机器人", "具身智能", "特斯拉", "智元", "宇树", "人工智能", "ai", "大模型", "算力", "自动化", "工业母机", "汇川"],
    "固收防御": ["债市", "国债", "债券", "收益率", "降息", "降准", "mlf", "lpr", "逆回购", "流动性", "宽松", "资金面"],
    "海外REITs": ["reit", "reits", "美国地产", "商业地产", "美联储", "降息", "长端美债", "美债收益率"],
    "白酒消费": ["白酒", "茅台", "五粮液", "消费", "社零", "以旧换新", "促消费", "内需"],
    "医药医疗": ["医药", "医疗", "创新药", "集采", "医保", "fda", "biotech"],
    "科技半导体": ["半导体", "芯片", "光刻机", "中芯", "存储芯片", "国产替代", "晶圆", "科创板"],
    "新能源": ["新能源", "锂电", "光伏", "储能", "比亚迪", "宁德时代", "电动车", "碳中和"],
    "银行红利": ["银行", "红利", "高股息", "分红", "险资", "神华", "长江电力", "中特估"],
    "非银金融": ["券商", "证券", "并购重组", "资本市场", "成交额", "保险"],
    "高端军工": ["军工", "国防", "航空", "航天", "低空经济", "无人机"],
    "通信AI": ["5g", "6g", "光模块", "cpo", "通信", "游戏", "动漫", "算力", "ai"],
    "电子科技": ["消费电子", "苹果链", "华为", "折叠屏", "ai手机", "电子"],
}

BULLISH_WORDS = [
    "利好", "大涨", "飙升", "突破", "创新高", "超预期", "增持", "回购", "净流入", "降息", "降准",
    "宽松", "放量", "上调", "反弹", "爆发", "景气", "回暖", "复苏", "盈利增长", "买入", "催化",
    "获批", "签约", "订单", "加速", "走强", "连涨", "领涨", "资金涌入", "支持", "扶持", "新高",
]

BEARISH_WORDS = [
    "利空", "暴跌", "大跌", "跳水", "跌破", "下调", "回调", "承压", "减持", "净流出", "加息",
    "收紧", "鹰派", "通胀超预期", "关税", "制裁", "贸易摩擦", "违约", "风险", "预警", "下滑",
    "亏损", "暴雷", "监管处罚", "滞胀", "下跌", "走弱", "缩量", "抛售", "退市", "高估", "泡沫",
]


def score_news_sentiment(text: str) -> Tuple[float, str]:
    """Return (score in [-1.0, +1.0], label)."""
    t = text.lower()
    bull = sum(1 for w in BULLISH_WORDS if w in t)
    bear = sum(1 for w in BEARISH_WORDS if w in t)
    if bull == 0 and bear == 0:
        return 0.0, "中性"
    raw = (bull - bear) / max(bull + bear, 2)
    score = max(-1.0, min(1.0, raw))
    if score >= 0.45:
        return round(score, 2), "利好"
    if score > 0.05:
        return round(score, 2), "偏多"
    if score <= -0.45:
        return round(score, 2), "利空"
    if score < -0.05:
        return round(score, 2), "偏空"
    return 0.0, "中性"


def tag_news_sectors(text: str) -> List[str]:
    t = text.lower()
    matched = []
    for sec, kws in SECTOR_KEYWORDS.items():
        if any(kw in t for kw in kws):
            matched.append(sec)
    return matched or ["宏观综合"]


def enrich_news_item(title: str, source: str, pub_time: str, summary: str = "", url: str = "") -> Dict[str, Any]:
    full = f"{title} {summary}"
    score, label = score_news_sentiment(full)
    sectors = tag_news_sectors(full)
    return {
        "title": title.strip()[:160],
        "summary": summary.strip()[:260],
        "source": source,
        "time": pub_time,
        "url": url,
        "sentiment_score": score,
        "sentiment": label,
        "sectors": sectors,
    }


def _fetch_sina_7x24(limit: int = 25) -> List[Dict[str, Any]]:
    url = f"https://zhibo.sina.com.cn/api/zhibo/feed?page=1&page_size={limit}&zhibo_id=152"
    req = urllib.request.Request(url, headers={**_HEADERS, "Referer": "https://finance.sina.com.cn/"})
    with urllib.request.urlopen(req, timeout=4.5) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="ignore"))
    feed = data.get("result", {}).get("data", {}).get("feed", {}).get("list", [])
    items = []
    for row in feed:
        txt = re.sub(r"<[^>]+>", "", str(row.get("rich_text", ""))).strip()
        if len(txt) < 8:
            continue
        title = txt.split("。")[0][:120]
        summary = txt[len(title) :].lstrip("。； ")[:220]
        ctime = str(row.get("create_time", ""))
        items.append(enrich_news_item(title, "新浪7x24", ctime, summary, str(row.get("docurl", ""))))
    return items


def _fetch_eastmoney_news(limit: int = 20) -> List[Dict[str, Any]]:
    params = urllib.parse.urlencode(
        {
            "col": "102",
            "web": "1",
            "page": "1",
            "pageSize": str(limit),
            "sort": "showTime",
        }
    )
    url = f"https://np-listapi.eastmoney.com/comm/web/getNewsByColumns?{params}"
    req = urllib.request.Request(url, headers={**_HEADERS, "Referer": "https://finance.eastmoney.com/"})
    with urllib.request.urlopen(req, timeout=4.5) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="ignore"))
    lst = data.get("data", {}).get("list", [])
    items = []
    for row in lst:
        title = str(row.get("title", "")).strip()
        if not title:
            continue
        summary = str(row.get("summary", "")).strip()
        show_t = str(row.get("showTime", ""))
        items.append(enrich_news_item(title, "东方财富", show_t, summary, str(row.get("url", ""))))
    return items


def _fetch_google_news_rss(limit: int = 20) -> List[Dict[str, Any]]:
    """Overseas-friendly Chinese finance RSS fallback (works reliably on Render/Railway)."""
    q = urllib.parse.quote("A股 OR 沪深300 OR 黄金 OR 标普500 OR 美联储 OR 机器人")
    url = f"https://news.google.com/rss/search?q={q}&hl=zh-CN&gl=CN&ceid=CN:zh-Hans"
    req = urllib.request.Request(url, headers=_HEADERS)
    with urllib.request.urlopen(req, timeout=5.0) as resp:
        xml_bytes = resp.read()
    root = ET.fromstring(xml_bytes)
    items: List[Dict[str, Any]] = []
    for node in root.findall(".//item")[:limit]:
        title = (node.findtext("title") or "").strip()
        if not title:
            continue
        # Remove trailing " - 媒体名" suffix into source label
        src = "Google财经"
        if " - " in title:
            title, tail = title.rsplit(" - ", 1)
            src = tail.strip()[:16] or src
        link = (node.findtext("link") or "").strip()
        pub = (node.findtext("pubDate") or "").strip()
        # Trim verbose RFC822 timezone for compact mobile display
        pub = re.sub(r"\s+GMT|\s+\+\d{4}", "", pub)[-18:].strip()
        items.append(enrich_news_item(title, src, pub, "", link))
    return items


def _cache_is_stale(cache: Dict[str, Any]) -> bool:
    if not cache or not cache.get("items"):
        return True
    ts = cache.get("last_updated_ts")
    if not ts:
        return True
    try:
        return (_dt.datetime.now().timestamp() - float(ts)) >= AUTO_REFRESH_TTL_SECONDS
    except Exception:
        return True


def _demo_daily_news() -> List[Dict[str, Any]]:
    today = _dt.date.today().isoformat()
    raw = [
        ("美联储官员释放温和降息信号，美股标普500指数走强，科技权重股反弹", f"{today} 08:30", "利率预期回落利好美股成长与REITs估值修复，但需关注后续美国通胀数据波动。"),
        ("国际金价高位震荡回调，机构提示短期追高风险但央行购金逻辑未改", f"{today} 09:10", "伦敦金短期技术面承压，黄金资产适合低吸分批配置，控制单一仓位占比。"),
        ("人形机器人与具身智能产业链催化不断，核心零部件订单加速增长", f"{today} 10:05", "板块短期大涨后资金分歧加大，高弹性标的易出现剧烈波动，注意止盈纪律。"),
        ("央行开展流动性投放维持资金面宽松，中短债收益率平稳震荡", f"{today} 10:40", "债市防御属性稳定，适合作为权益组合的压舱石与现金管理底仓。"),
        ("沪深300宽基ETF持续获资金净流入，A股估值处于中低分位区域", f"{today} 11:20", "稳增长政策持续发力，外资与长线资金偏爱低估大盘蓝筹宽基。"),
        ("美国长端美债收益率小幅下行，海外REITs板块关注度回升", f"{today} 13:15", "REITs 对利率敏感度高，若降息预期兑现具备估值修复弹性。"),
        ("半导体国产替代加速推进，晶圆与设备龙头业绩预告超预期", f"{today} 14:00", "科技成长板块弹性高但估值分位抬升，建议均衡配置控制回撤。"),
        ("部分高股息银行与公用事业板块获险资增持，红利策略稳健占优", f"{today} 14:35", "低波动高分红资产可对冲高弹性主题仓位的回调风险。"),
    ]
    return [enrich_news_item(t, "演示资讯", tm, sm) for t, tm, sm in raw]


def get_daily_news(force_refresh: bool = False) -> Dict[str, Any]:
    """Return merged daily news (live or cached or demo) + user custom news items."""
    custom = load_custom_news()
    cache = load_news_cache()

    base_items: List[Dict[str, Any]] = []
    source = "demo"
    updated = cache.get("last_updated", _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    msg = ""

    if force_refresh or _cache_is_stale(cache):
        live_items: List[Dict[str, Any]] = []
        errs = []
        ok_sources = []
        try:
            s_items = _fetch_sina_7x24(40)
            if s_items:
                live_items.extend(s_items)
                ok_sources.append(f"新浪7x24({len(s_items)})")
        except Exception as e:
            errs.append(f"新浪7x24:{type(e).__name__}")
        try:
            e_items = _fetch_eastmoney_news(30)
            if e_items:
                live_items.extend(e_items)
                ok_sources.append(f"东方财富({len(e_items)})")
        except Exception as e:
            errs.append(f"东方财富:{type(e).__name__}")
        # Always try overseas-friendly RSS if domestic feeds returned too few items (e.g. Render cloud IP)
        if len(live_items) < 10:
            try:
                g_items = _fetch_google_news_rss(25)
                if g_items:
                    live_items.extend(g_items)
                    ok_sources.append(f"Google财经RSS({len(g_items)})")
            except Exception as e:
                errs.append(f"GoogleRSS:{type(e).__name__}")

        if live_items:
            # Deduplicate by title prefix
            seen = set()
            dedup = []
            for it in live_items:
                key = it["title"][:22]
                if key not in seen:
                    seen.add(key)
                    dedup.append(it)
            base_items = dedup[:60]
            source = "live"
            now_dt = _dt.datetime.now()
            updated = now_dt.strftime("%Y-%m-%d %H:%M:%S")
            save_news_cache({"last_updated": updated, "last_updated_ts": now_dt.timestamp(), "items": base_items})
            msg = f"已实时更新 {len(base_items)} 条快讯 [{'+'.join(ok_sources)}]" + (f"（异常: {'、'.join(errs)}）" if errs else "")
        else:
            err_detail = f"（{'、'.join(errs)}）" if errs else ""
            if cache.get("items"):
                base_items = cache["items"]
                source = "cache"
                msg = f"当前无法拉取实时新闻{err_detail}，已保持本地缓存快讯"
            else:
                base_items = _demo_daily_news()
                source = "demo"
                msg = f"当前无法拉取实时新闻{err_detail}，已展示示例快讯（可手动补充今日消息）"
    else:
        if cache.get("items"):
            base_items = cache["items"]
            source = "cache"
        else:
            base_items = _demo_daily_news()
            source = "demo"

    # Merge custom user news on top (highest priority!)
    merged = list(custom) + list(base_items)

    # Aggregate sentiment per sector
    sector_sent: Dict[str, Dict[str, Any]] = {}
    for it in merged:
        w = 1.6 if it.get("source") == "手动录入" else 1.0
        for sec in it.get("sectors", ["宏观综合"]):
            bucket = sector_sent.setdefault(sec, {"sum": 0.0, "weight": 0.0, "count": 0, "headlines": []})
            bucket["sum"] += float(it.get("sentiment_score", 0.0)) * w
            bucket["weight"] += w
            bucket["count"] += 1
            if len(bucket["headlines"]) < 3:
                bucket["headlines"].append({"title": it["title"], "sentiment": it["sentiment"], "source": it["source"]})

    sector_summary = {}
    for sec, b in sector_sent.items():
        avg = b["sum"] / b["weight"] if b["weight"] > 0 else 0.0
        if avg >= 0.30:
            lbl = "利好"
        elif avg >= 0.08:
            lbl = "偏多"
        elif avg <= -0.30:
            lbl = "利空"
        elif avg <= -0.08:
            lbl = "偏空"
        else:
            lbl = "中性"
        sector_summary[sec] = {
            "score": round(avg, 3),
            "label": lbl,
            "count": b["count"],
            "headlines": b["headlines"],
        }

    return {
        "source": source,
        "last_updated": updated,
        "message": msg,
        "count": len(merged),
        "custom_count": len(custom),
        "items": merged,
        "sector_summary": sector_summary,
    }
