"""Screenshot OCR parser for Alipay & Yangjibao (养基宝) holding screenshots.

Primary mode: Built-in Windows WinRT Chinese OCR (free, offline, zero API key).
Optional mode: Gemini or OpenAI-compatible Vision API if user configures a key.
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

BASE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OCR_SCRIPT = os.path.join(BASE_DIR, "quant", "win_ocr.ps1")


def _clean_text(s: str) -> str:
    """Normalize Chinese OCR spacing and punctuation artifacts."""
    if not s:
        return ""
    s = s.replace(" ", "").replace("\u3000", "")
    s = s.replace("．", ".").replace("·", ".").replace("。", ".")
    s = s.replace("，", ",").replace("％", "%").replace("＋", "+")
    s = s.replace("（", "(").replace("）", ")")
    s = s.replace("—", "-").replace("–", "-").replace("－", "-").replace("一", "-")
    return s


def _parse_number_token(raw: str) -> Optional[Tuple[float, bool]]:
    """Parse number token, returning (value, is_percent)."""
    s = _clean_text(raw)
    # Fix common OCR letter confusions inside numeric tokens
    s = s.replace("O", "0").replace("o", "0").replace("l", "1").replace("I", "1")
    s = s.replace("¥", "").replace("￥", "").replace(",", "")
    m = re.fullmatch(r"([+-]?\d+(?:\.\d+)?)(%?)", s)
    if not m:
        return None
    try:
        return float(m.group(1)), bool(m.group(2))
    except ValueError:
        return None


def _fund_name_similarity(ocr_name: str, catalog_name: str) -> float:
    a = _clean_text(ocr_name).lower()
    b = _clean_text(catalog_name).lower()
    # Strip trailing dots/ellipsis and share class letters
    a = re.sub(r"[.…]+$", "", a)
    a_core = re.sub(r"(etf联接|指数|股票|混合|债券|持有期|持有|\(qdii\)|qdii|a|c|e|lof)", "", a)
    b_core = re.sub(r"(etf联接|指数|股票|混合|债券|持有期|持有|\(qdii\)|qdii|a|c|e|lof)", "", b)
    if not a_core or not b_core:
        a_core, b_core = a, b
    if a_core in b_core or b_core in a_core:
        return 0.92 + min(len(a_core), len(b_core)) / max(len(a_core), len(b_core), 1) * 0.08
    # Character bigram overlap (robust for partial Chinese truncation)
    def bigrams(t: str) -> set:
        return {t[i : i + 2] for i in range(max(1, len(t) - 1))} if len(t) >= 2 else set(t)
    bg_a = bigrams(a_core)
    bg_b = bigrams(b_core)
    if not bg_a or not bg_b:
        return 0.0
    inter = len(bg_a & bg_b)
    return inter / max(min(len(bg_a), len(bg_b)), 1)


def _match_fund(
    raw_name: str,
    funds_map: Dict[str, Dict[str, Any]],
) -> Tuple[Optional[str], str, str, float]:
    """Match OCR fund name to catalog code, returning (code, matched_name, share_class, score)."""
    cleaned = _clean_text(raw_name)
    # Detect explicit A/C share class suffix at end of name
    share_class = ""
    if re.search(r"([Cc]|C类)$", cleaned) and not cleaned.lower().endswith("reit"):
        share_class = "C"
    elif re.search(r"([Aa]|A类)$", cleaned):
        share_class = "A"

    # Prefer exact share class match when similarity ties
    best_code = None
    best_name = cleaned
    best_score = 0.0
    for code, f in funds_map.items():
        sim = _fund_name_similarity(cleaned, f["name"])
        fname = _clean_text(f["name"])
        if share_class == "C" and fname.endswith("C"):
            sim += 0.06
        elif share_class == "A" and fname.endswith("A"):
            sim += 0.06
        if sim > best_score:
            best_score = sim
            best_code = code
            best_name = f["name"]

    if not share_class and best_code:
        fname = _clean_text(funds_map[best_code]["name"])
        share_class = "C" if fname.endswith("C") else "A"
    elif not share_class:
        share_class = "A"

    if best_score < 0.45:
        return None, cleaned, share_class, best_score
    return best_code, best_name, share_class, min(1.0, best_score)


def _run_windows_ocr(image_path: str) -> Dict[str, Any]:
    proc = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            OCR_SCRIPT,
            "-ImagePath",
            image_path,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "Windows OCR 执行失败")
    out = proc.stdout.strip()
    if not out:
        return {"img_w": 0, "img_h": 0, "lines": []}
    data = json.loads(out)
    if isinstance(data.get("lines"), dict):
        data["lines"] = [data["lines"]]
    return data


def _run_tesseract_ocr(image_path: str) -> Dict[str, Any]:
    """Linux/cloud fallback using tesseract CLI (chi_sim+eng) TSV bounding boxes.

    Uses OMP_THREAD_LIMIT=1 and --psm 11 (sparse text) for much faster execution
    on low-vCPU cloud containers (e.g. Render free tier 0.1 vCPU).
    """
    tess = shutil.which("tesseract")
    if not tess:
        raise RuntimeError("当前 Linux 环境未安装 Tesseract OCR，请在设置中配置 Gemini/OpenAI Vision API Key")
    env = dict(os.environ)
    env["OMP_THREAD_LIMIT"] = "1"
    try:
        proc = subprocess.run(
            [tess, image_path, "stdout", "-l", "chi_sim", "--oem", "1", "--psm", "11", "tsv"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=90,
            env=env,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(
            "云端免费 OCR 超时（Render 免费版 CPU 算力极小）。建议：① 每次只传 1 张截图重试；② 在「⚙️ 设置」填入免费 Gemini Vision API Key（约 2 秒且识别率更高）。"
        )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "Tesseract OCR 执行失败")

    # Group words by (block, par, line)
    line_groups: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    max_x, max_y = 900, 1800
    for row_i, raw in enumerate(proc.stdout.splitlines()):
        if row_i == 0:
            continue
        cols = raw.split("\t")
        if len(cols) < 12 or cols[0] != "5":
            continue
        text = cols[11].strip()
        if not text:
            continue
        try:
            x, y, w, h = int(cols[6]), int(cols[7]), int(cols[8]), int(cols[9])
        except ValueError:
            continue
        max_x = max(max_x, x + w)
        max_y = max(max_y, y + h)
        key = (cols[2], cols[3], cols[4])
        grp = line_groups.setdefault(key, {"texts": [], "x": x, "y": y, "x2": x + w, "y2": y + h})
        grp["texts"].append(text)
        grp["x"] = min(grp["x"], x)
        grp["y"] = min(grp["y"], y)
        grp["x2"] = max(grp["x2"], x + w)
        grp["y2"] = max(grp["y2"], y + h)

    lines = [
        {"text": " ".join(g["texts"]), "x": g["x"], "y": g["y"], "w": g["x2"] - g["x"], "h": g["y2"] - g["y"]}
        for g in line_groups.values()
    ]
    return {"img_w": max_x, "img_h": max_y, "lines": lines}


def _run_local_ocr(image_path: str) -> Tuple[Dict[str, Any], str]:
    if sys.platform == "win32" and os.path.isfile(OCR_SCRIPT):
        return _run_windows_ocr(image_path), "windows_local_ocr"
    return _run_tesseract_ocr(image_path), "tesseract_local_ocr"


def _extract_holdings_from_ocr_lines(
    ocr_data: Dict[str, Any],
    funds_map: Dict[str, Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Spatially reconstruct Alipay / Yangjibao holding rows from OCR bounding boxes."""
    img_w = max(int(ocr_data.get("img_w", 900) or 900), 100)
    img_h = max(int(ocr_data.get("img_h", 1800) or 1800), 100)
    raw_lines = ocr_data.get("lines", [])
    if not raw_lines:
        return []

    # Filter out status bar & bottom navigation bar
    top_cut = int(img_h * 0.08)
    bot_cut = int(img_h * 0.91)

    ignore_substrings = (
        "财富号", "我的持有", "持有收益率排序", "金额/昨日", "金额/咋日", "持有收益/率",
        "当日收益", "关联板块", "基金市场", "账户汇总", "账户资产", "场内穿透",
        "公众号", "养基宝", "答题有礼", "更多产品", "蚂蚁(杭州)", "金选",
        "单日限额", "标普100", "海外基金", "深证成指", "昨日收益", "指数基金",
    )
    ignore_exact = {"偏股", "偏债", "指数", "黄金", "全部", "默认", "持有", "自选", "排行", "基金"}

    items = []
    for ln in raw_lines:
        y = int(ln.get("y", 0))
        x = int(ln.get("x", 0))
        if y < top_cut or y > bot_cut:
            continue
        raw_t = str(ln.get("text", "")).strip()
        ct = _clean_text(raw_t)
        if not ct:
            continue
        # Detect column by X ratio
        xr = x / img_w
        items.append({"raw": raw_t, "clean": ct, "x": x, "y": y, "xr": xr})

    # Find anchor amount lines in middle column (0.30 <= xr <= 0.72) or Yangjibao left-side ¥amount
    anchors: List[Dict[str, Any]] = []
    for it in items:
        num = _parse_number_token(it["clean"])
        # Alipay layout: amount in middle column (no % sign, not "0.00")
        if 0.34 <= it["xr"] <= 0.72 and num is not None and not num[1] and num[0] >= 5.0:
            anchors.append({"y": it["y"], "amount": num[0], "layout": "alipay"})
        # Yangjibao layout: ¥656.31 in left column below fund name
        elif it["xr"] < 0.32 and re.match(r"^[¥￥]?\d+(?:\.\d{1,2})$", it["clean"]) and ("¥" in it["raw"] or "￥" in it["raw"]):
            val = _parse_number_token(it["clean"])
            if val and val[0] >= 5.0:
                anchors.append({"y": it["y"] - 45, "amount": val[0], "layout": "yangjibao"})

    # Deduplicate anchors close in Y
    anchors.sort(key=lambda a: a["y"])
    dedup_anchors: List[Dict[str, Any]] = []
    for a in anchors:
        if dedup_anchors and abs(a["y"] - dedup_anchors[-1]["y"]) < img_h * 0.055:
            continue
        dedup_anchors.append(a)

    results: List[Dict[str, Any]] = []
    for idx, anc in enumerate(dedup_anchors):
        ay = anc["y"]
        y_lo = ay - img_h * 0.045 if idx == 0 else max(ay - img_h * 0.055, (dedup_anchors[idx - 1]["y"] + ay) / 2 + img_h * 0.025)
        y_hi = ay + img_h * 0.095 if idx == len(dedup_anchors) - 1 else min(ay + img_h * 0.105, (ay + dedup_anchors[idx + 1]["y"]) / 2 - img_h * 0.01)

        band = [it for it in items if y_lo <= it["y"] <= y_hi]
        # Left column text -> fund name + 定投 flag
        left_texts = [it for it in band if it["xr"] < 0.42]
        left_texts.sort(key=lambda z: (z["y"], z["x"]))
        name_parts: List[str] = []
        is_dca = False
        for lt in left_texts:
            c = lt["clean"]
            if c in ignore_exact or any(w in c for w in ignore_substrings):
                continue
            if c in ("定投", "定"):
                is_dca = True
                continue
            if re.fullmatch(r"\d{1,2}-\d{1,2}", c) or re.fullmatch(r"[¥￥]?\d+(\.\d+)?", c):
                continue
            if len(c) == 1 and c in ("0", "O", "四", "〉", ">"):
                continue
            name_parts.append(c)

        raw_name = "".join(name_parts)
        raw_name = re.sub(r"定投$", "", raw_name)
        if not raw_name or len(raw_name) < 2:
            continue

        # Right column numbers -> holding PnL & return %
        right_nums = [it for it in band if it["xr"] >= 0.68]
        right_nums.sort(key=lambda z: z["y"])
        holding_pnl = 0.0
        holding_pct = None
        for rn in right_nums:
            parsed = _parse_number_token(rn["clean"])
            if parsed is None:
                continue
            val, is_pct = parsed
            if is_pct:
                holding_pct = val
            else:
                holding_pnl = val

        code, matched_name, share_class, conf = _match_fund(raw_name, funds_map)
        # Estimate cost_nav if fund exists in catalog
        latest_nav = funds_map[code]["metrics"]["latest_nav"] if (code and code in funds_map) else 1.0
        amount = round(float(anc["amount"]), 2)
        shares = round(amount / latest_nav, 4) if latest_nav > 0 else 0.0
        cost_val = max(0.01, amount - holding_pnl)
        cost_nav = round(cost_val / shares, 6) if shares > 0 else latest_nav

        results.append(
            {
                "raw_name": raw_name,
                "code": code or "",
                "name": matched_name,
                "share_class": share_class,
                "amount": amount,
                "holding_pnl": round(holding_pnl, 2),
                "holding_pct": holding_pct,
                "shares": shares,
                "cost_nav": cost_nav,
                "hold_days": 90,
                "is_dca": is_dca,
                "confidence": round(conf, 2),
            }
        )

    return results


def _call_gemini_vision(image_bytes: bytes, mime: str, api_key: str, model: str = "gemini-2.5-flash") -> List[Dict[str, Any]]:
    b64 = base64.b64encode(image_bytes).decode("ascii")
    prompt = (
        "请识别这张支付宝/养基宝基金持仓截图中的所有基金。"
        "只输出一个 JSON 数组，不要任何额外解释。每项字段："
        '{"name":"基金全称或简称","share_class":"A或C","amount":持有金额数字,'
        '"holding_pnl":持有收益数字(亏损为负数),"holding_pct":持有收益率百分比数字,"is_dca":是否定投布尔值}'
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": mime, "data": b64}},
                ]
            }
        ]
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=25) as r:
        data = json.loads(r.read().decode("utf-8"))
    txt = data["candidates"][0]["content"]["parts"][0]["text"]
    m = re.search(r"\[.*\]", txt, re.S)
    return json.loads(m.group(0)) if m else []


def _call_openai_vision(
    image_bytes: bytes, mime: str, api_key: str, base_url: str, model: str
) -> List[Dict[str, Any]]:
    b64 = base64.b64encode(image_bytes).decode("ascii")
    endpoint = (base_url.rstrip("/") if base_url else "https://api.openai.com/v1") + "/chat/completions"
    prompt = (
        "请识别这张支付宝/养基宝基金持仓截图中的所有基金。"
        "只输出 JSON 数组，每项字段："
        '{"name":"基金名称","share_class":"A或C","amount":持有金额数字,'
        '"holding_pnl":持有收益数字,"holding_pct":收益率百分比数字,"is_dca":布尔值}'
    )
    payload = {
        "model": model or "gpt-4o-mini",
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
                ],
            }
        ],
        "temperature": 0.1,
    }
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=25) as r:
        data = json.loads(r.read().decode("utf-8"))
    txt = data["choices"][0]["message"]["content"]
    m = re.search(r"\[.*\]", txt, re.S)
    return json.loads(m.group(0)) if m else []


def parse_holding_screenshot(
    image_base64: str,
    funds_map: Dict[str, Dict[str, Any]],
    settings: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Parse an uploaded base64 screenshot and return editable holding candidates."""
    mime = "image/jpeg"
    raw_b64 = image_base64.strip()
    if raw_b64.startswith("data:"):
        head, raw_b64 = raw_b64.split(",", 1)
        m = re.match(r"data:(image/[a-zA-Z0-9+.-]+);base64", head)
        if m:
            mime = m.group(1)

    image_bytes = base64.b64decode(raw_b64)
    ext = ".png" if "png" in mime else (".webp" if "webp" in mime else ".jpg")
    cfg = settings or {}
    provider = cfg.get("vision_provider", "local_ocr")
    api_key = (cfg.get("vision_api_key") or "").strip()

    # Optional Vision LLM path
    if provider in ("gemini", "openai") and api_key:
        try:
            if provider == "gemini":
                raw_rows = _call_gemini_vision(
                    image_bytes, mime, api_key, cfg.get("vision_model") or "gemini-2.5-flash"
                )
            else:
                raw_rows = _call_openai_vision(
                    image_bytes,
                    mime,
                    api_key,
                    cfg.get("vision_base_url") or "https://api.openai.com/v1",
                    cfg.get("vision_model") or "gpt-4o-mini",
                )
            items = []
            for r in raw_rows:
                name = str(r.get("name", ""))
                code, matched_name, sc, conf = _match_fund(name, funds_map)
                sc_final = str(r.get("share_class", sc)).upper()
                if sc_final not in ("A", "C"):
                    sc_final = sc
                amount = float(r.get("amount", 0) or 0)
                pnl = float(r.get("holding_pnl", 0) or 0)
                latest_nav = funds_map[code]["metrics"]["latest_nav"] if (code and code in funds_map) else 1.0
                shares = round(amount / latest_nav, 4) if latest_nav > 0 else 0.0
                cost_nav = round(max(0.01, amount - pnl) / shares, 6) if shares > 0 else latest_nav
                items.append(
                    {
                        "raw_name": name,
                        "code": code or "",
                        "name": matched_name,
                        "share_class": sc_final,
                        "amount": round(amount, 2),
                        "holding_pnl": round(pnl, 2),
                        "holding_pct": r.get("holding_pct"),
                        "shares": shares,
                        "cost_nav": cost_nav,
                        "hold_days": 90,
                        "is_dca": bool(r.get("is_dca", False)),
                        "confidence": round(conf, 2),
                    }
                )
            return {
                "ok": True,
                "engine": f"{provider}_vision",
                "count": len(items),
                "items": items,
                "raw_lines": [],
                "message": f"已通过 {provider.upper()} 视觉模型识别出 {len(items)} 只基金，请核对后确认导入。",
            }
        except Exception as exc:
            # Fall back to local Windows OCR cleanly
            fallback_note = f"（视觉模型调用失败: {exc}，已自动回退本地 Windows OCR）"
    else:
        fallback_note = ""

    # Primary offline Windows built-in OCR path
    tmp_path = ""
    try:
        with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tf:
            tf.write(image_bytes)
            tmp_path = tf.name
        ocr_data, eng_name = _run_local_ocr(tmp_path)
        items = _extract_holdings_from_ocr_lines(ocr_data, funds_map)
        eng_label = "本地 Windows 中文 OCR" if eng_name == "windows_local_ocr" else "云端 Tesseract 中文 OCR"
        return {
            "ok": True,
            "engine": eng_name,
            "count": len(items),
            "items": items,
            "raw_lines": [ln.get("text", "") for ln in ocr_data.get("lines", [])[:60]],
            "message": (
                f"已通过{eng_label}识别出 {len(items)} 只基金{fallback_note}，请核对金额/代码/A或C份额及持有天数后确认导入。"
                if items
                else f"OCR 未自动匹配到持仓行{fallback_note}，请在下方查看原始识别文本或手动补录。"
            ),
        }
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
