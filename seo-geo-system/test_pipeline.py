#!/usr/bin/env python3
"""回歸測試：改動評分或分群邏輯後，跑這支確認沒有壞掉。

    python3 test_pipeline.py

這些測試全部離線執行，不需要網路。
每一條斷言都對應一個曾經真實發生過的 bug —— 不要因為「看起來多餘」就刪掉。
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from pipeline import audit, generate, geo, keywords as kw  # noqa: E402
from pipeline.crawl import Page, parse_page  # noqa: E402

PASS, FAIL = "✓", "✗"
failures: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {PASS if cond else FAIL} {name}" + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        failures.append(name)


# --------------------------------------------------------------------------
print("\n【HTML 解析】")
SAMPLE = """<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">
<title>大直鐵板燒｜無菜單料理</title><meta name="description" content="台北中山區">
<link rel="canonical" href="https://x.tw/">
<script type="application/ld+json">{"@type":"Restaurant","name":"大直鐵板燒"}</script>
</head><body><h1>大直鐵板燒</h1><h2>營業時間是什麼時候？</h2>
<p>大直鐵板燒位於台北市中山區，人均消費 1200 元，共 18 席。</p>
<ul><li>A</li></ul><table><tr><td>x</td></tr></table>
<a href="/menu">菜單</a><a href="https://other.com/">外站</a>
<img src="a.jpg" alt="門面"><img src="b.jpg"></body></html>"""

p = parse_page("https://x.tw/", SAMPLE, 200, 120)
check("title 解析", p.title == "大直鐵板燒｜無菜單料理", p.title)
check("canonical 解析", p.canonical == "https://x.tw/", p.canonical)
check("lang 解析", p.lang == "zh-Hant", p.lang)
check("H1 解析", p.h1 == ["大直鐵板燒"], str(p.h1))
check("H2 解析", p.h2 == ["營業時間是什麼時候？"], str(p.h2))
check("JSON-LD 型別擷取", p.schema_types == ["Restaurant"], str(p.schema_types))
check("內外部連結分流", len(p.internal_links) == 1 and len(p.external_links) == 1,
      f"內{len(p.internal_links)}/外{len(p.external_links)}")
check("缺 alt 圖片計數", p.images_total == 2 and p.images_no_alt == 1,
      f"{p.images_no_alt}/{p.images_total}")
check("清單與表格計數", p.lists == 1 and p.tables == 1, f"{p.lists}/{p.tables}")
check("中文字數統計非零", p.word_count > 10, str(p.word_count))

broken = parse_page("https://x.tw/b", "<html><body><p>沒關標籤<div>", 200, 50)
check("壞掉的 HTML 不會爆掉", broken.status == 200)

# --------------------------------------------------------------------------
print("\n【意圖分類】曾發生：「無菜單」被子字串「菜單」誤判為交易型")
for term, want in [
    ("無菜單鐵板燒 ptt", "commercial"),
    ("鐵板燒 訂位", "transactional"),
    ("鐵板燒菜單", "transactional"),
    ("鐵板燒 怎麼選", "informational"),
    ("鐵板燒 推薦", "commercial"),
    ("鐵板燒免訂位", "informational"),
]:
    got = kw.classify_intent(term)
    check(f"{term} → {want}", got == want, f"實得 {got}")

# --------------------------------------------------------------------------
print("\n【關鍵字評分】曾發生：種子字污染，導致空隙與覆蓋率全部同值")
pages = [
    Page(url="http://x/", status=200, title="大直鐵板燒｜無菜單料理", h1=["大直鐵板燒"]),
    Page(url="http://x/menu", status=200, title="鐵板燒菜單與價格", h1=["鐵板燒菜單"]),
]
covered = kw.site_coverage(pages)
signal = Counter({
    "台北市中山區鐵板燒推薦": 9.0, "鐵板燒 訂位": 7.5, "鐵板燒價格": 6.0,
    "無菜單鐵板燒 ptt": 5.5, "鐵板燒菜單": 5.0, "台北市中山區鐵板燒 約會": 4.5,
    "鐵板燒 怎麼選": 3.0, "大直鐵板燒": 8.0, "鐵板燒 包廂": 3.5,
    "鐵板燒 停車": 2.5, "鐵板燒 素食": 2.0, "鐵板燒吃到飽推薦": 4.0,
    "鐵板燒 尾牙包場": 3.8, "鐵板燒 慶生": 2.2,
})
comp = Counter({"鐵板燒": 30, "推薦": 18, "菜單": 9, "訂位": 6})
ks = kw.build_keywords(signal, comp, covered, "台北市中山區", ["大直鐵板燒"], limit=50)

check("有產出關鍵字", len(ks) == 14, str(len(ks)))
check("分數由高到低排序", all(ks[i].score >= ks[i + 1].score for i in range(len(ks) - 1)))
check("空隙分數有分散（非全部觸底）", len({k.gap for k in ks}) > 1,
      str(sorted({k.gap for k in ks})))
on = {k.term for k in ks if k.on_site}
check("站上已有：偵測到菜單頁", "鐵板燒菜單" in on, str(on))
check("站上已有：未誤判停車", "鐵板燒 停車" not in on, str(on))
check("站上已有：非全真也非全假", 0 < len(on) < len(ks), f"{len(on)}/{len(ks)}")
check("在地加權生效", any(k.local == 1.0 for k in ks))
check("品牌字歸為導航型", next(k.intent for k in ks if k.term == "大直鐵板燒") == "navigational")

# --------------------------------------------------------------------------
print("\n【分群】曾發生：種子字當群心，14 個字全被吸進同一群")
rows = kw.cluster_summary(kw.cluster_keywords(ks), top=10)
check("分出多群", len(rows) >= 4, str(len(rows)))
check("沒有單一群吃掉全部", max(r["size"] for r in rows) < len(ks))
check("沒有『其他』黑洞", not any(r["cluster"] == "其他" for r in rows))
check("每群都有建議頁型", all(r["recommended_page"] for r in rows))

# --------------------------------------------------------------------------
print("\n【技術稽核】")
bad_pages = [
    Page(url="http://x/", status=200, title="", h1=[], word_count=50, lang=""),
    Page(url="http://x/a", status=200, title="重複標題", h1=["A"], word_count=900,
         schema_types=["Restaurant"], depth=1),
    Page(url="http://x/b", status=200, title="重複標題", h1=["B"], word_count=900, depth=1),
    Page(url="http://x/c", status=404, depth=1),
]
issues = audit.audit_pages(bad_pages, {"robots_txt": None, "sitemaps": []},
                           {"required_schema": ["Restaurant", "FAQPage"]})
titles = {i.title for i in issues}
check("抓到缺 title", any("沒有 title" in t for t in titles), str(titles))
check("抓到重複 title", any("重複的 title" in t for t in titles))
check("抓到 404", any("無法正常回應" in t for t in titles))
check("抓到缺 sitemap", any("sitemap" in t for t in titles))
check("抓到缺 FAQPage schema", any("FAQPage" in t for t in titles))
check("嚴重度排序正確", issues[0].severity in ("critical", "high"), issues[0].severity)
check("每個問題都有修法", all(i.fix.strip() for i in issues))
check("健康分數在 0–100", 0 <= audit.health_score(issues, len(bad_pages)) <= 100)

# --------------------------------------------------------------------------
print("\n【GEO 評分】")
entity = {"name": "大直鐵板燒", "url": "http://x/"}
good = Page(
    url="http://x/good", status=200, title="t", word_count=900,
    h2=["營業時間是什麼時候？", "需要訂位嗎？", "價位多少？"],
    schema_types=["Restaurant", "FAQPage"], lists=3, tables=1,
    external_links=["http://a", "http://b"],
    text=("大直鐵板燒位於台北市中山區，人均消費 1200 元，共 18 席座位，"
          "營業時間 17:30 至 21:30。大直鐵板燒自 2019 年起連續 3 年獲得推薦，"
          "平均候位 25 分鐘。最後更新 2026-01-01。"),
)
poor = Page(url="http://x/poor", status=200, title="t", word_count=80, text="我們提供優質服務。")
res = geo.evaluate_site([good, poor], entity)
check("好頁分數高於差頁",
      res["pages"][0]["score"] > res["pages"][1]["score"],
      f"{res['pages'][0]['score']} vs {res['pages'][1]['score']}")
check("站台分數在 0–100", 0 <= res["site_score"] <= 100)
check("有列出系統性缺口", len(res["systemic_gaps"]) > 0)
check("缺口帶修法", all(g["fix"] for g in res["systemic_gaps"]))
check("偵測到可引用段落", res["quotable_total"] > 0, str(res["quotable_total"]))

# --------------------------------------------------------------------------
print("\n【產出檔案】")
ent = {
    "name": "大直鐵板燒", "url": "https://x.tw", "schema_type": "Restaurant",
    "description": "台北鐵板燒", "phone": "+886-2-1234-5678",
    "address": {"street": "中山北路", "city": "台北市", "region": "中山區",
                "postal_code": "104", "country": "TW"},
    "opening_hours": [{"days": ["Tuesday"], "opens": "17:30", "closes": "21:30"}],
}
org = generate.build_organization_schema(ent)
check("schema 型別正確", org["@type"] == "Restaurant")
check("schema 含地址", org["address"]["addressLocality"] == "台北市")
check("schema 含營業時間", "openingHoursSpecification" in org)
faq = generate.build_faq_schema(generate.default_faq(ent))
check("FAQ schema 結構正確",
      faq["@type"] == "FAQPage" and len(faq["mainEntity"]) >= 5)

llms = generate.build_llms_txt(ent, [good], [])
check("llms.txt 含品牌名", "大直鐵板燒" in llms)
check("llms.txt 星期已中文化", "週二" in llms and "Tuesday" not in llms)

robots = generate.build_robots_txt(ent, allow_ai=True)
check("robots.txt 含 AI 爬蟲", "GPTBot" in robots and "ClaudeBot" in robots)
check("robots.txt 含 sitemap", "Sitemap: https://x.tw/sitemap.xml" in robots)
blocked = generate.build_robots_txt(ent, allow_ai=False)
check("robots.txt 可切換封鎖 AI", "Disallow: /" in blocked)

sm = generate.build_sitemap([good, poor])
check("sitemap 含所有存活頁", sm.count("<loc>") == 2, str(sm.count("<loc>")))

# --------------------------------------------------------------------------
print("\n" + "=" * 50)
if failures:
    print(f"✗ {len(failures)} 項失敗：")
    for f in failures:
        print(f"   - {f}")
    sys.exit(1)
print("✓ 全部測試通過")
