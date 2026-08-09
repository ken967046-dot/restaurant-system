"""爬蟲層：把「一個網站」與「競品網站」變成結構化資料。

這一層對應你團隊裡的【產業資料爬蟲工程師】。
它不做判斷，只負責誠實地把事實抓下來，判斷交給後面的稽核與策略層。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, asdict
from html.parser import HTMLParser
from typing import Iterable

from .common import (
    Fetcher,
    log,
    normalize_url,
    origin_of,
    same_site,
    text_length,
)

BLOCK_TAGS = {"script", "style", "noscript", "template", "svg", "iframe"}


class PageParser(HTMLParser):
    """把 HTML 拆成 SEO / GEO 需要的欄位。用標準庫，免裝 BeautifulSoup。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.meta: dict[str, str] = {}
        self.canonical = ""
        self.lang = ""
        self.headings: list[tuple[int, str]] = []  # (level, text)
        self.links: list[tuple[str, str]] = []     # (href, anchor text)
        self.images: list[dict[str, str]] = []
        self.jsonld: list[dict] = []
        self.text_parts: list[str] = []
        self.tables = 0
        self.lists = 0

        self._stack: list[str] = []
        self._capture: str | None = None
        self._buf: list[str] = []
        self._link_href: str = ""

    # -- helpers ----------------------------------------------------------
    def _flush(self) -> str:
        s = re.sub(r"\s+", " ", "".join(self._buf)).strip()
        self._buf = []
        return s

    # -- handlers ---------------------------------------------------------
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self._stack.append(tag)

        if tag == "html":
            self.lang = a.get("lang", "")
        elif tag == "title":
            self._capture, self._buf = "title", []
        elif tag == "meta":
            key = (a.get("name") or a.get("property") or a.get("http-equiv") or "").lower()
            if key:
                self.meta[key] = a.get("content", "")
        elif tag == "link" and "canonical" in (a.get("rel") or ""):
            self.canonical = a.get("href", "")
        elif tag in ("h1", "h2", "h3", "h4"):
            self._capture, self._buf = tag, []
        elif tag == "a" and a.get("href"):
            self._capture, self._buf, self._link_href = "a", [], a["href"]
        elif tag == "img":
            self.images.append({"src": a.get("src", ""), "alt": a.get("alt", "")})
        elif tag == "script" and a.get("type", "").lower() == "application/ld+json":
            self._capture, self._buf = "jsonld", []
        elif tag == "table":
            self.tables += 1
        elif tag in ("ul", "ol"):
            self.lists += 1

    def handle_endtag(self, tag):
        if self._stack and tag in self._stack:
            while self._stack and self._stack.pop() != tag:
                pass

        if self._capture is None:
            return
        if tag == "title" and self._capture == "title":
            self.title = self._flush()
            self._capture = None
        elif tag == self._capture and tag in ("h1", "h2", "h3", "h4"):
            txt = self._flush()
            if txt:
                self.headings.append((int(tag[1]), txt))
            self._capture = None
        elif tag == "a" and self._capture == "a":
            self.links.append((self._link_href, self._flush()))
            self._capture = None
        elif tag == "script" and self._capture == "jsonld":
            raw = "".join(self._buf).strip()
            self._buf = []
            self._capture = None
            try:
                data = json.loads(raw)
                self.jsonld.extend(data if isinstance(data, list) else [data])
            except Exception:
                pass

    def handle_data(self, data):
        if self._capture:
            self._buf.append(data)
        elif not (set(self._stack) & BLOCK_TAGS):
            s = data.strip()
            if s:
                self.text_parts.append(s)

    @property
    def body_text(self) -> str:
        return re.sub(r"\s{2,}", " ", " ".join(self.text_parts))


@dataclass
class Page:
    url: str
    status: int = 0
    error: str = ""
    title: str = ""
    meta_description: str = ""
    canonical: str = ""
    lang: str = ""
    robots_meta: str = ""
    og: dict[str, str] = field(default_factory=dict)
    h1: list[str] = field(default_factory=list)
    h2: list[str] = field(default_factory=list)
    h3: list[str] = field(default_factory=list)
    word_count: int = 0
    internal_links: list[str] = field(default_factory=list)
    external_links: list[str] = field(default_factory=list)
    images_total: int = 0
    images_no_alt: int = 0
    schema_types: list[str] = field(default_factory=list)
    jsonld: list[dict] = field(default_factory=list)
    tables: int = 0
    lists: int = 0
    html_bytes: int = 0
    ttfb_ms: int = 0
    text: str = ""          # 前 6000 字，供後續策略層取用
    depth: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


def _schema_types(blocks: Iterable[dict]) -> list[str]:
    out: list[str] = []

    def walk(node):
        if isinstance(node, dict):
            t = node.get("@type")
            if isinstance(t, str):
                out.append(t)
            elif isinstance(t, list):
                out.extend(x for x in t if isinstance(x, str))
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    for b in blocks:
        walk(b)
    return sorted(set(out))


def parse_page(url: str, html: str, status: int, ttfb_ms: int, depth: int = 0) -> Page:
    p = PageParser()
    try:
        p.feed(html)
    except Exception:
        pass  # 壞掉的 HTML 也要盡量吐出已解析的部分

    internal, external = [], []
    for href, _anchor in p.links:
        u = normalize_url(href, base=url)
        if not u:
            continue
        (internal if same_site(u, url) else external).append(u)

    return Page(
        url=url,
        status=status,
        title=p.title,
        meta_description=p.meta.get("description", ""),
        canonical=p.canonical,
        lang=p.lang,
        robots_meta=p.meta.get("robots", ""),
        og={k: v for k, v in p.meta.items() if k.startswith(("og:", "twitter:"))},
        h1=[t for lvl, t in p.headings if lvl == 1],
        h2=[t for lvl, t in p.headings if lvl == 2],
        h3=[t for lvl, t in p.headings if lvl == 3],
        word_count=text_length(p.body_text),
        internal_links=sorted(set(internal)),
        external_links=sorted(set(external)),
        images_total=len(p.images),
        images_no_alt=sum(1 for i in p.images if not i["alt"].strip()),
        schema_types=_schema_types(p.jsonld),
        jsonld=p.jsonld,
        tables=p.tables,
        lists=p.lists,
        html_bytes=len(html.encode("utf-8")),
        ttfb_ms=ttfb_ms,
        text=p.body_text[:6000],
        depth=depth,
    )


def crawl_site(
    start_url: str,
    fetcher: Fetcher,
    max_pages: int = 40,
    max_depth: int = 3,
) -> list[Page]:
    """廣度優先爬取單一網站。"""
    start = normalize_url(start_url)
    queue: list[tuple[str, int]] = [(start, 0)]
    seen: set[str] = {start}
    pages: list[Page] = []

    while queue and len(pages) < max_pages:
        url, depth = queue.pop(0)
        r = fetcher.get(url)
        if not r.ok:
            pages.append(Page(url=url, status=r.status, error=r.error, depth=depth))
            log("crawl", f"✗ {url} ({r.error or r.status})")
            continue

        ctype = r.headers.get("content-type", "")
        if "html" not in ctype and ctype:
            continue

        page = parse_page(url, r.text, r.status, r.elapsed_ms, depth)
        pages.append(page)
        log("crawl", f"✓ [{len(pages)}/{max_pages}] {url}  ({page.word_count} 字)")

        if depth < max_depth:
            for link in page.internal_links:
                if link not in seen and len(seen) < max_pages * 5:
                    seen.add(link)
                    queue.append((link, depth + 1))

    return pages


def fetch_robots_and_sitemap(base_url: str, fetcher: Fetcher) -> dict:
    """檢查 robots.txt 與 sitemap 是否存在、是否可用。"""
    origin = origin_of(normalize_url(base_url))
    out: dict = {"robots_txt": None, "sitemaps": [], "sitemap_url_count": 0}

    r = fetcher.get(f"{origin}/robots.txt")
    if r.ok:
        out["robots_txt"] = r.text[:4000]
        out["sitemaps"] = re.findall(r"(?im)^\s*sitemap:\s*(\S+)", r.text)

    candidates = out["sitemaps"] or [f"{origin}/sitemap.xml"]
    for sm in candidates[:3]:
        s = fetcher.get(sm)
        if s.ok:
            urls = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", s.text)
            out["sitemap_url_count"] += len(urls)
            if sm not in out["sitemaps"]:
                out["sitemaps"].append(sm)
    return out


def crawl_competitors(
    urls: list[str], fetcher: Fetcher, pages_each: int = 8
) -> dict[str, list[Page]]:
    """抓競品：每家只抓淺層，重點是看他們的內容結構與 schema 佈局。"""
    result: dict[str, list[Page]] = {}
    for u in urls:
        log("crawl", f"競品 → {u}")
        result[origin_of(normalize_url(u))] = crawl_site(
            u, fetcher, max_pages=pages_each, max_depth=2
        )
    return result
