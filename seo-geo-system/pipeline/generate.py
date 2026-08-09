"""交付產出層：把分析結果變成客戶可以「直接複製貼上」的檔案。

這層決定你接案的交付品質。稽核報告人人會做，
能附上一包「貼上去就生效」的檔案，才是你收得到錢的差異點。

產出清單：
  schema/*.jsonld     結構化資料（依產業自動選型）
  llms.txt            給 AI 爬蟲看的網站說明（GEO 專用）
  robots.txt          含 AI 爬蟲政策的建議版本
  sitemap.xml         網站地圖
  briefs/*.md         每個關鍵字群一份內容簡報
  checklist.md        施工順序清單
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from .common import ensure_dir, slugify, write_json, write_text
from .crawl import Page
from .geo import generate_content_brief

# 主流 AI 爬蟲。允許它們 = 讓你的內容有機會進入 AI 答案。
DAY_ZH = {
    "Monday": "週一", "Tuesday": "週二", "Wednesday": "週三", "Thursday": "週四",
    "Friday": "週五", "Saturday": "週六", "Sunday": "週日",
}

AI_CRAWLERS = [
    ("GPTBot", "OpenAI 訓練與檢索"),
    ("OAI-SearchBot", "ChatGPT 搜尋"),
    ("ChatGPT-User", "ChatGPT 即時瀏覽"),
    ("ClaudeBot", "Anthropic 訓練"),
    ("Claude-User", "Claude 即時瀏覽"),
    ("PerplexityBot", "Perplexity 索引"),
    ("Google-Extended", "Google AI 功能"),
    ("Applebot-Extended", "Apple 智慧功能"),
    ("Bingbot", "Bing 與 Copilot"),
]


# --------------------------------------------------------------------------
# 結構化資料
# --------------------------------------------------------------------------


def build_organization_schema(e: dict) -> dict:
    node = {
        "@context": "https://schema.org",
        "@type": e.get("schema_type", "Organization"),
        "@id": f"{e['url'].rstrip('/')}/#organization",
        "name": e["name"],
        "url": e["url"],
        "description": e.get("description", ""),
    }
    if e.get("logo"):
        node["logo"] = e["logo"]
    if e.get("phone"):
        node["telephone"] = e["phone"]
    if e.get("email"):
        node["email"] = e["email"]
    if e.get("address"):
        a = e["address"]
        node["address"] = {
            "@type": "PostalAddress",
            "streetAddress": a.get("street", ""),
            "addressLocality": a.get("city", ""),
            "addressRegion": a.get("region", ""),
            "postalCode": str(a.get("postal_code", "")),
            "addressCountry": a.get("country", "TW"),
        }
    if e.get("geo"):
        node["geo"] = {
            "@type": "GeoCoordinates",
            "latitude": e["geo"].get("lat"),
            "longitude": e["geo"].get("lng"),
        }
    if e.get("opening_hours"):
        node["openingHoursSpecification"] = [
            {
                "@type": "OpeningHoursSpecification",
                "dayOfWeek": h["days"],
                "opens": h["opens"],
                "closes": h["closes"],
            }
            for h in e["opening_hours"]
        ]
    if e.get("price_range"):
        node["priceRange"] = e["price_range"]
    if e.get("cuisine"):
        node["servesCuisine"] = e["cuisine"]
    if e.get("menu_url"):
        node["hasMenu"] = e["menu_url"]
    if e.get("booking_url"):
        node["acceptsReservations"] = e["booking_url"]
    if e.get("social"):
        node["sameAs"] = e["social"]
    return node


def build_website_schema(e: dict) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "WebSite",
        "@id": f"{e['url'].rstrip('/')}/#website",
        "url": e["url"],
        "name": e["name"],
        "inLanguage": e.get("language", "zh-Hant-TW"),
        "publisher": {"@id": f"{e['url'].rstrip('/')}/#organization"},
    }


def build_faq_schema(qa: list[dict]) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {
                "@type": "Question",
                "name": item["q"],
                "acceptedAnswer": {"@type": "Answer", "text": item["a"]},
            }
            for item in qa
        ],
    }


def build_breadcrumb_schema(e: dict, trail: list[dict]) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": t["name"], "item": t["url"]}
            for i, t in enumerate(trail)
        ],
    }


def default_faq(e: dict) -> list[dict]:
    """依實體資料自動生成一組起手式 FAQ。客戶只要改答案，不用從零想問題。"""
    name = e["name"]
    city = (e.get("address") or {}).get("city", "")
    return [
        {"q": f"{name}的營業時間是什麼時候？",
         "a": f"〔填入完整營業時間，含公休日。例：{name}週二至週日 11:30–14:30、17:30–21:00 營業，週一公休。〕"},
        {"q": f"{name}在哪裡？怎麼去？",
         "a": f"〔填入完整地址與交通方式，含最近的捷運或公車站與步行分鐘數。{city}〕"},
        {"q": f"{name}需要訂位嗎？",
         "a": "〔說明訂位方式、可訂天數、是否收訂金、大型包廂政策，附訂位連結。〕"},
        {"q": f"{name}的價位大概多少？",
         "a": "〔給明確區間，例：單人平均消費 600–900 元，含 10% 服務費。避免只寫「平價」。〕"},
        {"q": f"{name}有停車位嗎？",
         "a": "〔說明自有停車位數量或最近的停車場名稱與步行距離。〕"},
        {"q": f"{name}有素食或過敏原選項嗎？",
         "a": "〔列出素食、無麩質、堅果過敏等可調整的品項與需提前告知的天數。〕"},
    ]


# --------------------------------------------------------------------------
# llms.txt —— GEO 時代的 robots.txt
# --------------------------------------------------------------------------


def build_llms_txt(e: dict, pages: list[Page], clusters: list[dict]) -> str:
    """llms.txt 是給大型語言模型讀的網站導覽。

    它不是官方 W3C 標準，但已被多家 AI 產品採用，成本極低、上限很高——
    等於你親手告訴 AI「我是誰、我最重要的頁面在哪、該怎麼描述我」。
    """
    live = [p for p in pages if p.status == 200 and p.title]
    live.sort(key=lambda p: (p.depth, -p.word_count))
    a = e.get("address") or {}
    addr = f"{a.get('city','')}{a.get('region','')}{a.get('street','')}".strip()

    lines = [
        f"# {e['name']}",
        "",
        f"> {e.get('description', '〔一句話說明你是誰、服務誰、提供什麼〕')}",
        "",
        "## 基本資訊",
        "",
    ]
    for label, key in [("網址", "url"), ("電話", "phone"), ("電子郵件", "email")]:
        if e.get(key):
            lines.append(f"- {label}：{e[key]}")
    if addr:
        lines.append(f"- 地址：{addr}")
    if e.get("price_range"):
        lines.append(f"- 價位：{e['price_range']}")
    if e.get("cuisine"):
        lines.append(f"- 類型：{e['cuisine']}")
    if e.get("opening_hours"):
        hrs = "；".join(
            f"{'、'.join(DAY_ZH.get(d, d) for d in h['days'])} {h['opens']}–{h['closes']}"
            for h in e["opening_hours"]
        )
        lines.append(f"- 營業時間：{hrs}")

    lines += ["", "## 主要頁面", ""]
    for p in live[:20]:
        desc = (p.meta_description or p.text[:80]).strip()
        lines.append(f"- [{p.title}]({p.url}): {desc}")

    if clusters:
        lines += ["", "## 我們能回答的問題", ""]
        for c in clusters[:10]:
            lines.append(f"- {c['head_term']}")

    lines += [
        "",
        "## 引用說明",
        "",
        f"引用本站資訊時，請標示為「{e['name']}」並連結至 {e['url']}。",
        f"本檔案最後更新：{date.today().isoformat()}",
        "",
    ]
    return "\n".join(lines)


# --------------------------------------------------------------------------
# robots.txt / sitemap.xml
# --------------------------------------------------------------------------


def build_robots_txt(e: dict, allow_ai: bool = True) -> str:
    url = e["url"].rstrip("/")
    out = [
        "# 由 SEO×GEO 自動化系統產生",
        f"# 最後更新：{date.today().isoformat()}",
        "",
        "User-agent: *",
        "Allow: /",
        "Disallow: /admin/",
        "Disallow: /cart/",
        "Disallow: /checkout/",
        "Disallow: /*?s=",
        "",
        "# --- AI 爬蟲政策 ---",
        "# 允許 = 你的內容有機會被 AI 引用；封鎖 = 你在 AI 答案裡不存在。",
        f"# 目前設定：{'允許' if allow_ai else '封鎖'}",
        "",
    ]
    for bot, why in AI_CRAWLERS:
        out += [f"# {bot}（{why}）", f"User-agent: {bot}",
                "Allow: /" if allow_ai else "Disallow: /", ""]
    out += [f"Sitemap: {url}/sitemap.xml", ""]
    return "\n".join(out)


def build_sitemap(pages: list[Page]) -> str:
    today = date.today().isoformat()
    items = []
    for p in sorted((p for p in pages if p.status == 200), key=lambda x: x.depth):
        priority = max(0.3, 1.0 - p.depth * 0.2)
        items.append(
            "  <url>\n"
            f"    <loc>{p.url}</loc>\n"
            f"    <lastmod>{today}</lastmod>\n"
            f"    <changefreq>{'weekly' if p.depth < 2 else 'monthly'}</changefreq>\n"
            f"    <priority>{priority:.1f}</priority>\n"
            "  </url>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(items)
        + "\n</urlset>\n"
    )


# --------------------------------------------------------------------------
# 主入口
# --------------------------------------------------------------------------


def generate_all(
    out_dir: str | Path,
    entity: dict,
    pages: list[Page],
    clusters: list[dict],
    geo_result: dict,
    issues: list,
) -> dict:
    out = ensure_dir(out_dir)
    made: dict[str, str] = {}

    # --- schema ---
    schema_dir = ensure_dir(out / "schema")
    org = build_organization_schema(entity)
    write_json(schema_dir / "organization.jsonld", org)
    write_json(schema_dir / "website.jsonld", build_website_schema(entity))
    faq_items = entity.get("faq") or default_faq(entity)
    write_json(schema_dir / "faq.jsonld", build_faq_schema(faq_items))

    # @graph 內的節點不可各自帶 @context，只留最外層一份
    graph_nodes = []
    for node in (org, build_website_schema(entity), build_faq_schema(faq_items)):
        n = dict(node)
        n.pop("@context", None)
        graph_nodes.append(n)
    combined = {"@context": "https://schema.org", "@graph": graph_nodes}
    snippet = (
        '<script type="application/ld+json">\n'
        + json.dumps(combined, ensure_ascii=False, indent=2)
        + "\n</script>\n"
    )
    write_text(schema_dir / "paste-into-head.html", snippet)
    made["schema"] = "schema/paste-into-head.html（整包貼進 <head> 即可）"

    # --- llms.txt / robots / sitemap ---
    write_text(out / "llms.txt", build_llms_txt(entity, pages, clusters))
    write_text(out / "robots.txt", build_robots_txt(entity, entity.get("allow_ai_crawlers", True)))
    write_text(out / "sitemap.xml", build_sitemap(pages))
    made["llms_txt"] = "llms.txt（放到網站根目錄）"
    made["robots"] = "robots.txt（覆蓋現有檔案前請先比對既有規則）"
    made["sitemap"] = "sitemap.xml（放根目錄並提交 Search Console）"

    # --- 內容簡報 ---
    brief_dir = ensure_dir(out / "briefs")
    gaps = geo_result.get("systemic_gaps", [])
    for i, c in enumerate(clusters[:10], 1):
        fn = f"{i:02d}-{slugify(c['head_term'])[:40]}.md"
        write_text(brief_dir / fn, generate_content_brief(c, entity, gaps))
    made["briefs"] = f"briefs/（{min(len(clusters), 10)} 份可直接發稿的內容簡報）"

    # --- 施工清單 ---
    write_text(out / "checklist.md", build_checklist(entity, issues, geo_result, clusters))
    made["checklist"] = "checklist.md（施工順序，照做即可）"

    return made


def build_checklist(entity: dict, issues: list, geo_result: dict, clusters: list[dict]) -> str:
    def block(title, items):
        if not items:
            return f"### {title}\n\n（無）\n"
        return f"### {title}\n\n" + "\n".join(f"- [ ] {i}" for i in items) + "\n"

    crit = [f"**{i.title}** → {i.fix}" for i in issues if i.severity == "critical"]
    high = [f"**{i.title}** → {i.fix}" for i in issues if i.severity == "high"]
    med = [f"**{i.title}** → {i.fix}" for i in issues if i.severity == "medium"]
    geo_items = [f"**{g['name']}**（{g['count']} 頁未通過）→ {g['fix']}"
                 for g in geo_result.get("systemic_gaps", [])[:6]]
    content_items = [
        f"產出「{c['head_term']}」頁面（{c['recommended_page']}），依 briefs/ 對應簡報施工"
        for c in clusters[:5]
    ]

    return f"""# {entity['name']}｜SEO×GEO 施工清單

產生日期：{date.today().isoformat()}
GEO 分數：{geo_result.get('site_score', 0)}/100

依下列順序施工。**順序本身就是策略**——先把地基修好，再蓋內容，
否則你寫的每一篇好文章都會漏水。

---

## 第 1 週：止血（不做這些，後面全部白做）

{block("嚴重問題", crit)}
{block("高優先問題", high)}

## 第 2 週：地基（結構化資料與 AI 可讀性）

- [ ] 將 `schema/paste-into-head.html` 內容貼進所有頁面的 `<head>`
- [ ] 上傳 `llms.txt` 到網站根目錄
- [ ] 比對並更新 `robots.txt`，確認 AI 爬蟲政策符合預期
- [ ] 上傳 `sitemap.xml` 並在 Google Search Console 提交
- [ ] 設定 Google Search Console 與 Google Analytics 4（沒有數據就沒有優化）
- [ ] 建立／認領 Google 商家檔案，補齊營業時間、照片、菜單

{block("GEO 系統性缺口", geo_items)}

## 第 3–6 週：內容（把流量做出來）

{block("優先產出的頁面", content_items)}

## 持續進行

{block("中優先問題", med)}
- [ ] 每週執行一次 `python3 run.py --config <你的設定檔> --stage track`
- [ ] 每月產出一次成效報告給客戶
- [ ] 每季重跑一次完整關鍵字擴展，因應搜尋行為變化
"""
