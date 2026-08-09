"""技術 SEO 稽核層：把爬回來的事實變成「有優先順序的待辦清單」。

每個問題都有四個欄位，缺一不可：
  severity 嚴重度 / category 分類 / evidence 證據 / fix 怎麼修
沒有「怎麼修」的稽核報告，對客戶等於廢紙。
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, asdict

from .crawl import Page

SEVERITY_WEIGHT = {"critical": 10, "high": 6, "medium": 3, "low": 1}


@dataclass
class Issue:
    severity: str        # critical / high / medium / low
    category: str        # 索引 / 內容 / 結構化資料 / 效能 / 連結 / 在地
    title: str
    evidence: str
    fix: str
    affected: list[str]

    def to_dict(self) -> dict:
        return asdict(self)


def _add(issues, severity, category, title, evidence, fix, affected):
    issues.append(Issue(severity, category, title, evidence, fix, affected[:15]))


def audit_pages(pages: list[Page], robots_info: dict, cfg: dict) -> list[Issue]:
    issues: list[Issue] = []
    live = [p for p in pages if p.status == 200]
    if not live:
        _add(issues, "critical", "索引", "沒有任何頁面可被抓取",
             f"共嘗試 {len(pages)} 個網址，全部失敗",
             "先確認網站可公開存取、DNS 與 SSL 正常，再重跑稽核。",
             [p.url for p in pages])
        return issues

    # ---- 索引與可抓取性 --------------------------------------------------
    broken = [p.url for p in pages if p.status >= 400 or p.status == 0]
    if broken:
        _add(issues, "high", "索引", f"{len(broken)} 個網址無法正常回應",
             f"例如：{broken[0]}",
             "修掉死連結或設 301 導向到最相近的現存頁面，避免權重流失與體驗中斷。",
             broken)

    noindex = [p.url for p in live if "noindex" in p.robots_meta.lower()]
    if noindex:
        _add(issues, "critical", "索引", f"{len(noindex)} 個頁面被標記 noindex",
             f"例如：{noindex[0]}",
             "確認這是刻意的。若是重要商業頁面被 noindex，等於自己把店門關起來。",
             noindex)

    if robots_info.get("robots_txt") is None:
        _add(issues, "medium", "索引", "找不到 robots.txt",
             "請求 /robots.txt 沒有回應 200",
             "新增 robots.txt，明確允許主要爬蟲，並在檔案內宣告 Sitemap 位置。",
             [])
    if not robots_info.get("sitemaps"):
        _add(issues, "high", "索引", "沒有 sitemap.xml",
             "robots.txt 未宣告 sitemap，且 /sitemap.xml 不存在",
             "產生 sitemap.xml 並提交到 Google Search Console，加速新頁面被發現。",
             [])

    # ---- 標題與描述 ------------------------------------------------------
    no_title = [p.url for p in live if not p.title.strip()]
    if no_title:
        _add(issues, "critical", "內容", f"{len(no_title)} 個頁面沒有 title",
             f"例如：{no_title[0]}",
             "每頁一組獨立 title，格式建議「主要關鍵字｜次要利益點｜品牌」，全形約 15–30 字。",
             no_title)

    dup_titles = [t for t, c in Counter(p.title for p in live if p.title).items() if c > 1]
    if dup_titles:
        _add(issues, "high", "內容", f"{len(dup_titles)} 組重複的 title",
             f"例如「{dup_titles[0]}」重複出現",
             "title 重複會讓搜尋引擎不知道該排哪一頁，逐頁改成對應各自主題的獨立標題。",
             [p.url for p in live if p.title in dup_titles])

    bad_len = [p.url for p in live if p.title and not (10 <= len(p.title) <= 40)]
    if bad_len:
        _add(issues, "medium", "內容", f"{len(bad_len)} 個 title 長度不佳",
             f"例如：{bad_len[0]}",
             "太短資訊不足、太長會被截斷。中文控制在 15–30 字之間最穩。",
             bad_len)

    no_desc = [p.url for p in live if not p.meta_description.strip()]
    if no_desc:
        _add(issues, "medium", "內容", f"{len(no_desc)} 個頁面缺 meta description",
             f"例如：{no_desc[0]}",
             "描述不直接影響排名，但直接影響點擊率。寫成一句「你來這頁能得到什麼」，60–80 字。",
             no_desc)

    # ---- 標題結構 --------------------------------------------------------
    no_h1 = [p.url for p in live if not p.h1]
    if no_h1:
        _add(issues, "high", "內容", f"{len(no_h1)} 個頁面沒有 H1",
             f"例如：{no_h1[0]}",
             "每頁一個 H1，寫清楚這頁在講什麼。AI 摘要非常依賴標題階層判斷主題。",
             no_h1)

    multi_h1 = [p.url for p in live if len(p.h1) > 1]
    if multi_h1:
        _add(issues, "low", "內容", f"{len(multi_h1)} 個頁面有多個 H1",
             f"例如：{multi_h1[0]}（{len(next(p for p in live if p.url == multi_h1[0]).h1)} 個）",
             "保留最能代表頁面主題的那一個，其餘降為 H2。",
             multi_h1)

    thin = [p.url for p in live if p.word_count < cfg.get("thin_content_threshold", 300)]
    if thin:
        _add(issues, "high", "內容", f"{len(thin)} 個頁面內容過薄",
             f"例如：{thin[0]}（僅 {min(p.word_count for p in live if p.url == thin[0])} 字）",
             "薄內容既排不上，也不會被 AI 引用。補足到 800 字以上，並加入具體數字、流程、實例。",
             thin)

    # ---- 結構化資料 ------------------------------------------------------
    no_schema = [p.url for p in live if not p.schema_types]
    if no_schema:
        sev = "critical" if len(no_schema) == len(live) else "high"
        _add(issues, sev, "結構化資料", f"{len(no_schema)} 個頁面沒有 JSON-LD 結構化資料",
             f"{len(no_schema)}/{len(live)} 頁缺少 schema.org 標記",
             "這是 SEO×GEO 投報率最高的一項。用本系統產出的 schema 包直接貼上即可。",
             no_schema)

    have = set()
    for p in live:
        have.update(p.schema_types)
    for want in cfg.get("required_schema", []):
        if want not in have:
            _add(issues, "high", "結構化資料", f"缺少 {want} schema",
                 f"全站現有型別：{', '.join(sorted(have)) or '（無）'}",
                 f"補上 {want}，這是本產業讓 AI 正確辨識你是誰、賣什麼的關鍵欄位。",
                 [])

    # ---- 圖片與效能 ------------------------------------------------------
    alt_bad = [p.url for p in live if p.images_total and p.images_no_alt / p.images_total > 0.3]
    if alt_bad:
        _add(issues, "medium", "內容", f"{len(alt_bad)} 個頁面圖片缺 alt 文字",
             f"例如：{alt_bad[0]}",
             "alt 是圖片搜尋的入場券，也是無障礙合規要求。用一句話描述圖片內容，別塞關鍵字。",
             alt_bad)

    heavy = [p.url for p in live if p.html_bytes > 500_000]
    if heavy:
        _add(issues, "medium", "效能", f"{len(heavy)} 個頁面 HTML 過大（>500KB）",
             f"例如：{heavy[0]}（{max(p.html_bytes for p in live if p.url == heavy[0]) // 1024} KB）",
             "把行內 CSS/JS 抽成外部檔案並壓縮，行動端載入速度直接影響排名與跳出率。",
             heavy)

    slow = [p.url for p in live if p.ttfb_ms > 1200]
    if slow:
        _add(issues, "medium", "效能", f"{len(slow)} 個頁面回應緩慢（TTFB >1.2 秒）",
             f"例如：{slow[0]}（{max(p.ttfb_ms for p in live if p.url == slow[0])} ms）",
             "啟用 CDN 與快取。行動網速慢一秒，轉換率的損失比排名還痛。",
             slow)

    # ---- 內部連結 --------------------------------------------------------
    inbound = Counter()
    for p in live:
        for link in p.internal_links:
            inbound[link] += 1
    orphans = [p.url for p in live if p.depth > 0 and inbound.get(p.url, 0) <= 1]
    if orphans:
        _add(issues, "medium", "連結", f"{len(orphans)} 個頁面幾乎沒有內部連結指向",
             f"例如：{orphans[0]}",
             "從相關的高流量頁面加內鏈過去。孤島頁面拿不到權重，也不容易被爬到。",
             orphans)

    # ---- 語系 ------------------------------------------------------------
    no_lang = [p.url for p in live if not p.lang]
    if no_lang:
        _add(issues, "low", "索引", f"{len(no_lang)} 個頁面未宣告 lang",
             f"例如：{no_lang[0]}",
             "在 <html> 加上 lang=\"zh-Hant-TW\"，幫助搜尋引擎與 AI 判斷語系與地區。",
             no_lang)

    order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    return sorted(issues, key=lambda i: order[i.severity])


def health_score(issues: list[Issue], page_count: int) -> int:
    """0–100 的健康分數。給客戶看的單一數字，但底下永遠附明細。"""
    penalty = sum(SEVERITY_WEIGHT[i.severity] for i in issues)
    ceiling = max(30, 100 - penalty * (60 / max(page_count, 10)))
    return int(max(0, min(100, ceiling)))
