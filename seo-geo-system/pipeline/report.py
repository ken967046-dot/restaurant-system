"""報告層：產出一份客戶看得懂、你也拿得出手的 HTML 報告。

寫報告的三條鐵律（這一層的程式碼全都在服務這三條）：
  1. 先講結論，再講證據。老闆只看前 30 秒。
  2. 每個數字旁邊都要有「這是什麼意思」。
  3. 每個問題旁邊都要有「所以我要做什麼」。沒有行動項的報告是在浪費客戶的時間。
"""

from __future__ import annotations

import html
from datetime import date
from pathlib import Path

from .common import ensure_dir, write_text
from .track import explain, interpret_delta

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"


def sparkline(points: list[float], width: int = 160, height: int = 40,
              color: str = "#C9A84C") -> str:
    """純 SVG 折線圖。不依賴任何圖表庫，報告可離線開啟、可寄 email。"""
    if len(points) < 2:
        return '<span class="muted">資料不足</span>'
    lo, hi = min(points), max(points)
    span = (hi - lo) or 1
    step = width / (len(points) - 1)
    coords = " ".join(
        f"{i * step:.1f},{height - (v - lo) / span * (height - 6) - 3:.1f}"
        for i, v in enumerate(points)
    )
    last_x = width
    last_y = height - (points[-1] - lo) / span * (height - 6) - 3
    return (
        f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        f'role="img" aria-label="趨勢圖">'
        f'<polyline points="{coords}" fill="none" stroke="{color}" stroke-width="2" '
        f'stroke-linejoin="round" stroke-linecap="round"/>'
        f'<circle cx="{last_x - 1:.1f}" cy="{last_y:.1f}" r="3" fill="{color}"/>'
        f"</svg>"
    )


def score_verdict(score: int) -> tuple[str, str]:
    if score >= 85:
        return "優秀", "good"
    if score >= 70:
        return "及格", "ok"
    if score >= 50:
        return "需改善", "warn"
    return "危險", "bad"


def render_report(
    out_dir: str | Path,
    entity: dict,
    summary: dict,
    issues: list,
    geo_result: dict,
    clusters: list[dict],
    keywords: list,
    tracking: dict,
    generated: dict,
) -> Path:
    e = html.escape
    health = summary["health_score"]
    geo = geo_result.get("site_score", 0)
    hv, hc = score_verdict(health)
    gv, gc = score_verdict(geo)
    delta = tracking.get("delta", {})
    history = tracking.get("history", [])

    # --- 一句話結論 ---
    crit = summary["issues_critical"]
    if crit:
        headline = (f"目前有 {crit} 個嚴重問題正在讓你的網站在搜尋結果中失分，"
                    f"必須優先處理。")
    elif health < 70:
        headline = "沒有致命問題，但技術地基不夠穩，會限制內容的成效上限。"
    elif geo < 60:
        headline = ("技術面體質良好，但內容還不容易被 AI 引用——"
                    "這是目前最大的成長空間。")
    else:
        headline = "體質良好。接下來的重點是持續產出內容，把機會關鍵字逐一吃下來。"

    # --- 指標卡 ---
    metric_cards = []
    for key in ["health_score", "geo_score", "issues_critical", "keywords_found",
                "clusters", "quotable_blocks"]:
        name, desc = explain(key)
        val = tracking["current"].get(key, 0)
        d = delta.get(key)
        d_html = (f'<span class="delta">{e(interpret_delta(key, d))}</span>'
                  if d is not None else '<span class="delta muted">首次量測</span>')
        series = [float(h.get(key, 0) or 0) for h in history]
        metric_cards.append(f"""
        <div class="card">
          <div class="card-label">{e(name)}</div>
          <div class="card-value">{val}</div>
          {d_html}
          <div class="card-spark">{sparkline(series)}</div>
          <p class="card-desc">{e(desc)}</p>
        </div>""")

    # --- 問題表 ---
    sev_label = {"critical": ("嚴重", "bad"), "high": ("高", "warn"),
                 "medium": ("中", "ok"), "low": ("低", "muted")}
    issue_rows = []
    for i in issues[:30]:
        label, cls = sev_label[i.severity]
        affected = ""
        if i.affected:
            shown = "<br>".join(e(u) for u in i.affected[:3])
            more = f"<br><span class='muted'>…另外 {len(i.affected) - 3} 個</span>" if len(i.affected) > 3 else ""
            affected = f"<details><summary>受影響頁面</summary><div class='urls'>{shown}{more}</div></details>"
        issue_rows.append(f"""
        <tr>
          <td><span class="pill {cls}">{label}</span></td>
          <td>{e(i.category)}</td>
          <td><strong>{e(i.title)}</strong><div class="muted small">{e(i.evidence)}</div>{affected}</td>
          <td class="fix">{e(i.fix)}</td>
        </tr>""")

    # --- GEO 缺口 ---
    gap_rows = "".join(
        f"""<tr><td><strong>{e(g['name'])}</strong></td>
            <td class="num">{g['count']} 頁</td>
            <td class="fix">{e(g['fix'])}</td></tr>"""
        for g in geo_result.get("systemic_gaps", [])[:8]
    ) or '<tr><td colspan="3" class="muted">沒有系統性缺口，很好。</td></tr>'

    # --- 關鍵字機會 ---
    intent_zh = {"transactional": "交易型", "commercial": "商業比較型",
                 "informational": "資訊型", "navigational": "品牌導航型"}
    kw_rows = "".join(
        f"""<tr>
              <td><strong>{e(c['head_term'])}</strong>
                  <div class="muted small">{e('、'.join(c['sample_terms'][:5]))}</div></td>
              <td class="num">{c['top_score']}</td>
              <td>{e(intent_zh.get(c['dominant_intent'], c['dominant_intent']))}</td>
              <td>{e(c['recommended_page'])}</td>
              <td class="num">{c['size']}</td>
            </tr>"""
        for c in clusters[:15]
    ) or '<tr><td colspan="5" class="muted">沒有取得關鍵字資料。</td></tr>'

    deliverables = "".join(f"<li><code>{e(k)}</code> — {e(v)}</li>"
                           for k, v in generated.items())

    doc = f"""<!doctype html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(entity['name'])}｜SEO×GEO 成效報告 {date.today().isoformat()}</title>
<style>
  :root {{
    --bg:#0E0E10; --surface:#161618; --surface2:#1F1F22; --line:rgba(245,241,232,.10);
    --text:#F5F1E8; --muted:#A8A29A; --accent:#C9A84C;
    --good:#6B9A7A; --ok:#7E9AB8; --warn:#D4A05A; --bad:#C45A4D;
  }}
  @media (prefers-color-scheme: light) {{
    :root {{ --bg:#FBFAF7; --surface:#FFF; --surface2:#F4F2ED; --line:rgba(20,18,14,.12);
            --text:#1A1815; --muted:#6B665F; }}
  }}
  * {{ box-sizing:border-box; margin:0; padding:0; }}
  body {{ background:var(--bg); color:var(--text); line-height:1.7;
    font-family:"Noto Sans TC","PingFang TC","Microsoft JhengHei",system-ui,sans-serif;
    font-weight:300; padding:32px 20px; }}
  .wrap {{ max-width:1080px; margin:0 auto; }}
  header {{ border-bottom:1px solid var(--line); padding-bottom:24px; margin-bottom:32px; }}
  .eyebrow {{ color:var(--accent); letter-spacing:.18em; font-size:12px; text-transform:uppercase; }}
  h1 {{ font-size:30px; font-weight:500; margin:8px 0 4px; }}
  h2 {{ font-size:20px; font-weight:500; margin:40px 0 14px;
       padding-left:12px; border-left:3px solid var(--accent); }}
  .headline {{ background:var(--surface); border:1px solid var(--line);
       border-left:4px solid var(--accent); padding:18px 20px; border-radius:8px;
       font-size:17px; margin-bottom:8px; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(220px,1fr)); gap:14px; }}
  .card {{ background:var(--surface); border:1px solid var(--line); border-radius:10px; padding:18px; }}
  .card-label {{ color:var(--muted); font-size:13px; }}
  .card-value {{ font-size:38px; font-weight:500; line-height:1.2; margin:2px 0; }}
  .card-spark {{ margin:8px 0 6px; }}
  .card-desc {{ color:var(--muted); font-size:13px; }}
  .delta {{ font-size:13px; color:var(--accent); }}
  table {{ width:100%; border-collapse:collapse; background:var(--surface);
     border:1px solid var(--line); border-radius:10px; overflow:hidden; font-size:14px; }}
  th {{ text-align:left; background:var(--surface2); padding:12px; font-weight:500;
     color:var(--muted); font-size:13px; }}
  td {{ padding:12px; border-top:1px solid var(--line); vertical-align:top; }}
  td.num {{ text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap; }}
  td.fix {{ color:var(--muted); }}
  .pill {{ display:inline-block; padding:2px 10px; border-radius:99px; font-size:12px;
     border:1px solid currentColor; white-space:nowrap; }}
  .pill.bad{{color:var(--bad)}} .pill.warn{{color:var(--warn)}}
  .pill.ok{{color:var(--ok)}} .pill.good{{color:var(--good)}} .pill.muted{{color:var(--muted)}}
  .muted {{ color:var(--muted); }} .small {{ font-size:12.5px; }}
  details summary {{ cursor:pointer; color:var(--muted); font-size:12.5px; margin-top:6px; }}
  .urls {{ font-family:ui-monospace,monospace; font-size:11.5px; color:var(--muted);
     word-break:break-all; margin-top:4px; }}
  ol.steps li {{ margin:10px 0 10px 20px; }}
  code {{ background:var(--surface2); padding:2px 6px; border-radius:4px;
     font-size:12.5px; font-family:ui-monospace,monospace; }}
  footer {{ margin-top:48px; padding-top:20px; border-top:1px solid var(--line);
     color:var(--muted); font-size:13px; }}
  .scroll {{ overflow-x:auto; }}
</style>
</head>
<body><div class="wrap">

<header>
  <div class="eyebrow">SEO × GEO 成效報告</div>
  <h1>{e(entity['name'])}</h1>
  <div class="muted">{e(entity['url'])}　·　產出日期 {date.today().isoformat()}</div>
</header>

<div class="headline"><strong>結論：</strong>{e(headline)}</div>
<p class="muted small">技術健康分數 {health}/100（{hv}）　·　AI 引用就緒度 {geo}/100（{gv}）</p>

<h2>一、關鍵指標</h2>
<div class="grid">{''.join(metric_cards)}</div>

<h2>二、現在該做什麼（依順序）</h2>
<ol class="steps">
  <li><strong>本週：</strong>處理下方標示「嚴重」的問題。這些會直接讓頁面從搜尋結果消失。</li>
  <li><strong>下週：</strong>把 <code>schema/paste-into-head.html</code> 貼進網站 <code>&lt;head&gt;</code>，
      上傳 <code>llms.txt</code>、<code>sitemap.xml</code>、<code>robots.txt</code>。這一步成本最低、效果最快。</li>
  <li><strong>第 3–6 週：</strong>依 <code>briefs/</code> 的內容簡報，把第四節列出的高分主題逐一做成頁面。</li>
  <li><strong>持續：</strong>每週重跑一次追蹤，每月看一次這份報告的趨勢線。</li>
</ol>

<h2>三、技術問題清單</h2>
<div class="scroll"><table>
  <thead><tr><th>嚴重度</th><th>分類</th><th>問題</th><th>怎麼修</th></tr></thead>
  <tbody>{''.join(issue_rows) or '<tr><td colspan="4" class="muted">沒有發現問題。</td></tr>'}</tbody>
</table></div>

<h2>四、關鍵字機會（爆點排序）</h2>
<p class="muted small">機會分數 = 需求訊號 40% + 意圖價值 30% + 競爭空隙 20% + 在地加權 10%。
分數越高，代表「有人在搜、離成交近、而且對手還沒做」。</p>
<div class="scroll"><table>
  <thead><tr><th>主題群</th><th>機會分數</th><th>搜尋意圖</th><th>建議頁型</th><th>字數</th></tr></thead>
  <tbody>{kw_rows}</tbody>
</table></div>

<h2>五、AI 引用就緒度缺口</h2>
<p class="muted small">這些是「內容寫得不夠好抄」的具體原因。修掉它們，你的內容才會出現在 AI 的回答裡。</p>
<div class="scroll"><table>
  <thead><tr><th>缺口</th><th>影響範圍</th><th>怎麼修</th></tr></thead>
  <tbody>{gap_rows}</tbody>
</table></div>

<h2>六、本次交付檔案</h2>
<ul class="muted">{deliverables}</ul>

<footer>
  本報告由 SEO×GEO 自動化系統產出。所有數據來自對 {summary['pages_crawled']} 個頁面的實際抓取，
  以及公開搜尋建議端點。機會分數為相對排序用的代理指標，非絕對搜尋量；
  上線後請以 Google Search Console 的實際點擊資料逐月校正。
</footer>

</div></body></html>
"""
    out = ensure_dir(out_dir)
    path = out / "report.html"
    write_text(path, doc)
    return path
