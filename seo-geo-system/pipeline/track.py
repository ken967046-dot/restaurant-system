"""追蹤層：把每次執行變成一個時間點的快照，並算出「跟上次比，變好還是變壞」。

對應你團隊裡的【成效追蹤分析師】。

沒有追蹤的行銷等於賭博。這一層刻意做得很輕——JSON Lines 存檔、無資料庫，
因為接案時你要的是「換一個客戶就跑一次」，不是維運一套資料庫。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path

from .common import ensure_dir, now_iso, read_json, write_json


def snapshot_path(client_dir: str | Path) -> Path:
    return ensure_dir(client_dir) / "history.json"


def record_snapshot(client_dir: str | Path, data: dict) -> dict:
    """寫入一筆快照，並回傳與上一筆的差異。"""
    p = snapshot_path(client_dir)
    history: list[dict] = read_json(p, []) or []

    snap = {
        "timestamp": now_iso(),
        "date": date.today().isoformat(),
        "health_score": data.get("health_score", 0),
        "geo_score": data.get("geo_score", 0),
        "pages_crawled": data.get("pages_crawled", 0),
        "issues_critical": data.get("issues_critical", 0),
        "issues_high": data.get("issues_high", 0),
        "issues_total": data.get("issues_total", 0),
        "keywords_found": data.get("keywords_found", 0),
        "clusters": data.get("clusters", 0),
        "quotable_blocks": data.get("quotable_blocks", 0),
        "schema_coverage": data.get("schema_coverage", 0.0),
    }

    previous = history[-1] if history else None
    history.append(snap)
    write_json(p, history[-52:])  # 保留一年（週更）

    return {"current": snap, "previous": previous, "delta": _delta(snap, previous),
            "history": history[-52:]}


def _delta(cur: dict, prev: dict | None) -> dict:
    if not prev:
        return {}
    out = {}
    for k, v in cur.items():
        if isinstance(v, (int, float)) and isinstance(prev.get(k), (int, float)):
            out[k] = round(v - prev[k], 2)
    return out


def trend_series(history: list[dict], key: str) -> list[tuple[str, float]]:
    return [(h["date"], float(h.get(key, 0) or 0)) for h in history]


# --------------------------------------------------------------------------
# 白話翻譯層：把指標變成人話
# --------------------------------------------------------------------------

PLAIN = {
    "health_score": ("技術健康分數", "網站的地基穩不穩。低於 70 分代表搜尋引擎抓你的網站會卡住。"),
    "geo_score": ("AI 引用就緒度", "你的內容有多容易被 ChatGPT、Google AI 這類工具引用。"),
    "issues_critical": ("嚴重問題數", "會直接讓你在搜尋結果消失的問題，必須立刻修。"),
    "issues_high": ("高優先問題數", "明顯拖累排名的問題，兩週內處理完。"),
    "keywords_found": ("機會關鍵字數", "系統挖到、你目前還沒吃到的搜尋需求。"),
    "clusters": ("內容主題群", "這些機會可以合併成幾個頁面來做。"),
    "quotable_blocks": ("可被引用段落數", "站上寫得夠具體、AI 願意整段抄走的段落數量。"),
    "schema_coverage": ("結構化資料覆蓋率", "有多少比例的頁面有告訴機器「這頁在講什麼」。"),
    "pages_crawled": ("已分析頁面數", "這次掃描實際檢查的頁面數量。"),
}


def explain(key: str) -> tuple[str, str]:
    return PLAIN.get(key, (key, ""))


def interpret_delta(key: str, delta: float) -> str:
    """把「+8」翻譯成「進步了，因為…」。報告好不好懂，全看這一層。"""
    if delta == 0:
        return "持平"
    bad_when_up = key.startswith("issues_")
    improving = (delta < 0) if bad_when_up else (delta > 0)
    arrow = "▲" if delta > 0 else "▼"
    verdict = "進步" if improving else "退步"
    return f"{arrow} {abs(delta):g}（{verdict}）"
