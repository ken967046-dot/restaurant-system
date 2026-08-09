#!/usr/bin/env python3
"""SEO×GEO 一鍵部署系統 —— 主控台。

用法：
    # 1. 建立客戶設定檔（互動式，不用會寫 YAML）
    python3 run.py init --name "大直鐵板燒" --url https://example.com

    # 2. 一鍵跑完全部流程
    python3 run.py --config clients/大直鐵板燒.yaml

    # 3. 只跑某幾個階段
    python3 run.py --config clients/大直鐵板燒.yaml --stage crawl,audit,report

    # 4. 每週追蹤（跳過重爬，只更新快照與報告）
    python3 run.py --config clients/大直鐵板燒.yaml --stage track,report

設計原則：跑到一半失敗，前面的成果不會遺失（每個階段都落地 JSON）。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from pipeline.common import (  # noqa: E402
    Fetcher, ensure_dir, log, read_json, slugify, write_json,
)
from pipeline import audit as audit_mod  # noqa: E402
from pipeline import crawl as crawl_mod  # noqa: E402
from pipeline import generate as gen_mod  # noqa: E402
from pipeline import geo as geo_mod  # noqa: E402
from pipeline import keywords as kw_mod  # noqa: E402
from pipeline import report as report_mod  # noqa: E402
from pipeline import track as track_mod  # noqa: E402

ROOT = Path(__file__).resolve().parent
ALL_STAGES = ["crawl", "audit", "keywords", "geo", "generate", "track", "report"]


# --------------------------------------------------------------------------
# 設定載入
# --------------------------------------------------------------------------


def load_config(path: str) -> dict:
    p = Path(path)
    if not p.is_absolute():
        p = ROOT / path
    if not p.exists():
        sys.exit(f"找不到設定檔：{p}\n先執行 `python3 run.py init` 建立一份。")

    text = p.read_text(encoding="utf-8")
    if p.suffix in (".yaml", ".yml"):
        try:
            import yaml
        except ImportError:
            sys.exit("需要 PyYAML：pip install pyyaml（或改用 .json 設定檔）")
        cfg = yaml.safe_load(text)
    else:
        import json
        cfg = json.loads(text)

    # 套用產業規則
    industry = cfg.get("industry", "generic")
    rules_path = ROOT / "config" / "industry-rules" / f"{industry}.yaml"
    if rules_path.exists():
        import yaml
        rules = yaml.safe_load(rules_path.read_text(encoding="utf-8")) or {}
        for k, v in rules.items():
            cfg.setdefault(k, v)
        log("config", f"已套用產業規則：{industry}")
    else:
        log("config", f"找不到產業規則 {industry}，使用通用設定")

    cfg.setdefault("entity", {})
    cfg["entity"].setdefault("name", cfg.get("name", "未命名客戶"))
    cfg["entity"].setdefault("url", cfg["url"])
    return cfg


def client_dir(cfg: dict) -> Path:
    return ensure_dir(ROOT / "output" / slugify(cfg["entity"]["name"]))


# --------------------------------------------------------------------------
# 各階段
# --------------------------------------------------------------------------


def stage_crawl(cfg: dict, out: Path, fetcher: Fetcher) -> dict:
    print("\n▸ 階段 1／7：爬取網站")
    pages = crawl_mod.crawl_site(
        cfg["url"], fetcher,
        max_pages=cfg.get("max_pages", 40),
        max_depth=cfg.get("max_depth", 3),
    )
    robots = crawl_mod.fetch_robots_and_sitemap(cfg["url"], fetcher)

    competitors = {}
    if cfg.get("competitors"):
        print(f"\n  抓取 {len(cfg['competitors'])} 家競品")
        competitors = crawl_mod.crawl_competitors(
            cfg["competitors"], fetcher, pages_each=cfg.get("competitor_pages", 8)
        )

    data = {
        "pages": [p.to_dict() for p in pages],
        "robots": robots,
        "competitors": {k: [p.to_dict() for p in v] for k, v in competitors.items()},
    }
    write_json(out / "01-crawl.json", data)
    live = sum(1 for p in pages if p.status == 200)
    log("crawl", f"完成：本站成功 {live} 頁／嘗試 {len(pages)} 頁，"
                 f"競品 {sum(len(v) for v in competitors.values())} 頁")
    return data


def stage_audit(cfg: dict, out: Path, crawl_data: dict) -> dict:
    print("\n▸ 階段 2／7：技術 SEO 稽核")
    pages = [crawl_mod.Page(**p) for p in crawl_data["pages"]]
    issues = audit_mod.audit_pages(pages, crawl_data["robots"], cfg)
    score = audit_mod.health_score(issues, len(pages))
    data = {"issues": [i.to_dict() for i in issues], "health_score": score}
    write_json(out / "02-audit.json", data)

    by_sev = {}
    for i in issues:
        by_sev[i.severity] = by_sev.get(i.severity, 0) + 1
    log("audit", f"健康分數 {score}/100，問題 {len(issues)} 項 "
                 f"（嚴重 {by_sev.get('critical', 0)}、高 {by_sev.get('high', 0)}）")
    return data


def stage_keywords(cfg: dict, out: Path, crawl_data: dict, fetcher: Fetcher) -> dict:
    print("\n▸ 階段 3／7：關鍵字擴展與爆點分析")
    seeds = cfg.get("seed_keywords") or []
    if not seeds:
        log("keywords", "設定檔沒有 seed_keywords，改用網站標題自動推導")
        seeds = [p["title"].split("｜")[0].split("|")[0].strip()
                 for p in crawl_data["pages"][:3] if p.get("title")][:3]
    location = cfg.get("location", "")

    signal = kw_mod.expand_seeds(
        seeds, location, fetcher,
        depth=cfg.get("expansion_depth", 2),
        hl=cfg.get("hl", "zh-TW"), gl=cfg.get("gl", "tw"),
    )
    comp_pages = {k: [crawl_mod.Page(**p) for p in v]
                  for k, v in crawl_data.get("competitors", {}).items()}
    comp_terms = kw_mod.mine_competitors(comp_pages)
    covered = kw_mod.site_coverage([crawl_mod.Page(**p) for p in crawl_data["pages"]])

    keywords = kw_mod.build_keywords(
        signal, comp_terms, covered, location,
        brand_terms=[cfg["entity"]["name"]] + cfg.get("brand_aliases", []),
        limit=cfg.get("keyword_limit", 150),
    )
    clusters = kw_mod.cluster_keywords(keywords)
    summary = kw_mod.cluster_summary(clusters, top=cfg.get("cluster_limit", 12))

    data = {
        "keywords": [k.to_dict() for k in keywords],
        "clusters": summary,
        "seeds_used": seeds,
    }
    write_json(out / "03-keywords.json", data)
    log("keywords", f"完成：{len(keywords)} 個機會關鍵字，分為 {len(summary)} 個主題群")
    if summary:
        log("keywords", f"最高分主題：「{summary[0]['head_term']}」（{summary[0]['top_score']} 分）")
    return data


def stage_geo(cfg: dict, out: Path, crawl_data: dict) -> dict:
    print("\n▸ 階段 4／7：GEO（AI 引用就緒度）評估")
    pages = [crawl_mod.Page(**p) for p in crawl_data["pages"]]
    result = geo_mod.evaluate_site(pages, cfg["entity"])
    write_json(out / "04-geo.json", result)
    log("geo", f"AI 引用就緒度 {result['site_score']}/100，"
               f"可引用段落 {result['quotable_total']} 段")
    for g in result["systemic_gaps"][:3]:
        log("geo", f"主要缺口：{g['name']}（{g['count']} 頁未通過）")
    return result


def stage_generate(cfg: dict, out: Path, crawl_data: dict, audit_data: dict,
                   kw_data: dict, geo_data: dict) -> dict:
    print("\n▸ 階段 5／7：產出交付檔案")
    pages = [crawl_mod.Page(**p) for p in crawl_data["pages"]]
    issues = [audit_mod.Issue(**i) for i in audit_data["issues"]]
    made = gen_mod.generate_all(
        out / "deliverables", cfg["entity"], pages,
        kw_data.get("clusters", []), geo_data, issues,
    )
    write_json(out / "05-generated.json", made)
    for _k, v in made.items():
        log("generate", f"✓ {v}")
    return made


def stage_track(cfg: dict, out: Path, crawl_data: dict, audit_data: dict,
                kw_data: dict, geo_data: dict) -> dict:
    print("\n▸ 階段 6／7：記錄成效快照")
    pages = crawl_data["pages"]
    live = [p for p in pages if p.get("status") == 200]
    with_schema = [p for p in live if p.get("schema_types")]
    issues = audit_data["issues"]

    tracking = track_mod.record_snapshot(out, {
        "health_score": audit_data["health_score"],
        "geo_score": geo_data.get("site_score", 0),
        "pages_crawled": len(pages),
        "issues_critical": sum(1 for i in issues if i["severity"] == "critical"),
        "issues_high": sum(1 for i in issues if i["severity"] == "high"),
        "issues_total": len(issues),
        "keywords_found": len(kw_data.get("keywords", [])),
        "clusters": len(kw_data.get("clusters", [])),
        "quotable_blocks": geo_data.get("quotable_total", 0),
        "schema_coverage": round(len(with_schema) / len(live) * 100, 1) if live else 0.0,
    })
    write_json(out / "06-tracking.json", tracking)
    if tracking.get("previous"):
        log("track", f"與 {tracking['previous']['date']} 相比：" + "、".join(
            f"{track_mod.explain(k)[0]} {track_mod.interpret_delta(k, v)}"
            for k, v in list(tracking["delta"].items())[:4] if v
        ) or "無明顯變化")
    else:
        log("track", "這是第一次量測，已建立基準線")
    return tracking


def stage_report(cfg: dict, out: Path, crawl_data: dict, audit_data: dict,
                 kw_data: dict, geo_data: dict, tracking: dict, made: dict) -> Path:
    print("\n▸ 階段 7／7：產出報告")
    issues = [audit_mod.Issue(**i) for i in audit_data["issues"]]
    path = report_mod.render_report(
        out, cfg["entity"],
        summary={
            "health_score": audit_data["health_score"],
            "pages_crawled": len(crawl_data["pages"]),
            "issues_critical": sum(1 for i in issues if i.severity == "critical"),
        },
        issues=issues, geo_result=geo_data,
        clusters=kw_data.get("clusters", []),
        keywords=kw_data.get("keywords", []),
        tracking=tracking, generated=made,
    )
    log("report", f"✓ {path}")
    return path


# --------------------------------------------------------------------------
# init：互動式建立設定檔
# --------------------------------------------------------------------------


def cmd_init(args) -> None:
    import yaml

    name = args.name or input("客戶名稱（品牌全名）：").strip()
    url = args.url or input("網站網址（含 https://）：").strip()
    industry = args.industry or (input("產業［restaurant／generic］：").strip() or "restaurant")
    location = args.location or input("主要服務地區（例：台北市中山區，可留空）：").strip()
    seeds_raw = args.seeds or input("種子關鍵字（逗號分隔，例：鐵板燒,無菜單料理）：").strip()
    seeds = [s.strip() for s in seeds_raw.split(",") if s.strip()]
    comps_raw = args.competitors or input("競品網址（逗號分隔，可留空）：").strip()
    comps = [c.strip() for c in comps_raw.split(",") if c.strip()]

    cfg = {
        "name": name,
        "url": url,
        "industry": industry,
        "location": location,
        "seed_keywords": seeds,
        "competitors": comps,
        "max_pages": 40,
        "max_depth": 3,
        "keyword_limit": 150,
        "entity": {
            "name": name,
            "url": url,
            "description": "〔一句話說明：你服務誰、提供什麼、和別人有什麼不同〕",
            "phone": "",
            "email": "",
            "address": {"street": "", "city": "", "region": "", "postal_code": "", "country": "TW"},
            "social": [],
            "allow_ai_crawlers": True,
        },
    }
    path = ensure_dir(ROOT / "clients") / f"{slugify(name)}.yaml"
    path.write_text(
        yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    print(f"\n✓ 已建立設定檔：{path}")
    print("  請打開補齊 entity 區塊（電話、地址、營業時間等），這些直接決定 schema 品質。")
    print(f"\n接著執行：\n  python3 run.py --config clients/{path.name}")


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------


def main() -> None:
    ap = argparse.ArgumentParser(
        description="SEO×GEO 一鍵部署系統",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = ap.add_subparsers(dest="cmd")
    ip = sub.add_parser("init", help="互動式建立客戶設定檔")
    ip.add_argument("--name"); ip.add_argument("--url")
    ip.add_argument("--industry"); ip.add_argument("--location")
    ip.add_argument("--seeds"); ip.add_argument("--competitors")

    ap.add_argument("--config", "-c", help="客戶設定檔路徑（.yaml 或 .json）")
    ap.add_argument("--stage", "-s", default="all",
                    help=f"要執行的階段，逗號分隔。可用：{','.join(ALL_STAGES)}")
    ap.add_argument("--delay", type=float, default=None, help="每次請求間隔秒數（預設 1.5）")
    ap.add_argument("--no-cache", action="store_true", help="忽略快取，強制重抓")

    args = ap.parse_args()

    if args.cmd == "init":
        cmd_init(args)
        return
    if not args.config:
        ap.print_help()
        sys.exit("\n請用 --config 指定設定檔，或先執行 `python3 run.py init`。")

    cfg = load_config(args.config)
    out = client_dir(cfg)
    stages = ALL_STAGES if args.stage == "all" else [s.strip() for s in args.stage.split(",")]
    bad = [s for s in stages if s not in ALL_STAGES]
    if bad:
        sys.exit(f"未知階段：{', '.join(bad)}")

    fetcher = Fetcher(
        cache_dir=out / ".cache",
        delay=args.delay if args.delay is not None else cfg.get("delay", 1.5),
    )

    print(f"\n{'=' * 62}")
    print(f"  SEO×GEO 自動化部署　│　{cfg['entity']['name']}")
    print(f"  {cfg['url']}　│　產業：{cfg.get('industry')}　│　階段：{', '.join(stages)}")
    print(f"{'=' * 62}")

    # 已存在的階段結果可被重用，讓部分執行也能拿到完整報告
    crawl_data = read_json(out / "01-crawl.json", {"pages": [], "robots": {}, "competitors": {}})
    audit_data = read_json(out / "02-audit.json", {"issues": [], "health_score": 0})
    kw_data = read_json(out / "03-keywords.json", {"keywords": [], "clusters": []})
    geo_data = read_json(out / "04-geo.json", {"site_score": 0, "pages": [], "systemic_gaps": []})
    made = read_json(out / "05-generated.json", {})
    tracking = read_json(out / "06-tracking.json", {"current": {}, "delta": {}, "history": []})

    if "crawl" in stages:
        crawl_data = stage_crawl(cfg, out, fetcher)
    if not crawl_data["pages"]:
        sys.exit("\n沒有爬取資料，無法繼續。請先執行 crawl 階段。")

    if "audit" in stages:
        audit_data = stage_audit(cfg, out, crawl_data)
    if "keywords" in stages:
        kw_data = stage_keywords(cfg, out, crawl_data, fetcher)
    if "geo" in stages:
        geo_data = stage_geo(cfg, out, crawl_data)
    if "generate" in stages:
        made = stage_generate(cfg, out, crawl_data, audit_data, kw_data, geo_data)
    if "track" in stages:
        tracking = stage_track(cfg, out, crawl_data, audit_data, kw_data, geo_data)
    if "report" in stages:
        path = stage_report(cfg, out, crawl_data, audit_data, kw_data, geo_data, tracking, made)
        print(f"\n{'=' * 62}")
        print(f"  完成。報告：{path}")
        print(f"  交付檔案：{out / 'deliverables'}")
        print(f"{'=' * 62}\n")


if __name__ == "__main__":
    main()
