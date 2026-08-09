"""共用工具層：HTTP 抓取、robots.txt 遵守、限速、快取、檔案輸出。

設計原則：
1. 零第三方相依（只用 Python 標準庫 + requests，requests 不在時自動退回 urllib）。
2. 一律遵守 robots.txt，一律帶可辨識的 User-Agent，一律限速。
   —— 接案時這是保護你自己的法律底線，不要拿掉。
3. 所有外部請求都落地快取，重跑不會重複打人家的伺服器。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.parse
import urllib.request
import urllib.robotparser
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

USER_AGENT = os.environ.get(
    "SEOGEO_UA",
    "SEOGEO-Auditor/1.0 (+marketing automation; contact: set SEOGEO_UA env var)",
)
DEFAULT_DELAY = float(os.environ.get("SEOGEO_DELAY", "1.5"))  # 秒／每次請求
DEFAULT_TIMEOUT = 20


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def slugify(text: str) -> str:
    text = re.sub(r"[^\w一-鿿-]+", "-", text.strip().lower())
    return re.sub(r"-{2,}", "-", text).strip("-") or "untitled"


def ensure_dir(path: str | Path) -> Path:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


def write_json(path: str | Path, data: Any) -> Path:
    p = Path(path)
    ensure_dir(p.parent)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def read_json(path: str | Path, default: Any = None) -> Any:
    p = Path(path)
    if not p.exists():
        return default
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def write_text(path: str | Path, text: str) -> Path:
    p = Path(path)
    ensure_dir(p.parent)
    p.write_text(text, encoding="utf-8")
    return p


def log(stage: str, msg: str) -> None:
    print(f"  [{stage}] {msg}", flush=True)


# --------------------------------------------------------------------------
# 抓取器
# --------------------------------------------------------------------------


@dataclass
class Response:
    url: str
    status: int
    text: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    elapsed_ms: int = 0
    error: str = ""
    from_cache: bool = False

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300 and not self.error


class Fetcher:
    """有禮貌的抓取器：遵守 robots、限速、快取。"""

    def __init__(
        self,
        cache_dir: str | Path = "output/.cache",
        delay: float = DEFAULT_DELAY,
        timeout: int = DEFAULT_TIMEOUT,
        respect_robots: bool = True,
        user_agent: str = USER_AGENT,
    ) -> None:
        self.cache_dir = ensure_dir(cache_dir)
        self.delay = delay
        self.timeout = timeout
        self.respect_robots = respect_robots
        self.user_agent = user_agent
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
        self._last_hit: dict[str, float] = {}

    # -- robots -----------------------------------------------------------
    def _robots_for(self, url: str):
        origin = origin_of(url)
        if origin in self._robots:
            return self._robots[origin]
        rp = urllib.robotparser.RobotFileParser()
        rp.set_url(urllib.parse.urljoin(origin, "/robots.txt"))
        try:
            req = urllib.request.Request(
                urllib.parse.urljoin(origin, "/robots.txt"),
                headers={"User-Agent": self.user_agent},
            )
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                rp.parse(r.read().decode("utf-8", "replace").splitlines())
        except Exception:
            rp = None  # 取不到 robots.txt → 視為未限制，但仍限速
        self._robots[origin] = rp
        return rp

    def allowed(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        rp = self._robots_for(url)
        if rp is None:
            return True
        try:
            return rp.can_fetch(self.user_agent, url)
        except Exception:
            return True

    # -- 限速 --------------------------------------------------------------
    def _throttle(self, url: str) -> None:
        origin = origin_of(url)
        last = self._last_hit.get(origin, 0.0)
        wait = self.delay - (time.time() - last)
        if wait > 0:
            time.sleep(wait)
        self._last_hit[origin] = time.time()

    # -- 快取 --------------------------------------------------------------
    def _cache_path(self, url: str) -> Path:
        key = hashlib.sha256(url.encode("utf-8")).hexdigest()[:24]
        return self.cache_dir / f"{key}.json"

    # -- 主要入口 ----------------------------------------------------------
    def get(self, url: str, use_cache: bool = True, max_age_h: float = 24.0) -> Response:
        cp = self._cache_path(url)
        if use_cache and cp.exists():
            age_h = (time.time() - cp.stat().st_mtime) / 3600
            if age_h < max_age_h:
                cached = read_json(cp, {})
                if cached:
                    return Response(from_cache=True, **cached)

        if not self.allowed(url):
            return Response(url=url, status=0, error="robots.txt 不允許抓取")

        self._throttle(url)
        started = time.time()
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": self.user_agent,
                    "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
                    "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.8",
                },
            )
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                raw = r.read(4_000_000)  # 4MB 上限，防呆
                charset = r.headers.get_content_charset() or "utf-8"
                resp = Response(
                    url=r.geturl(),
                    status=r.status,
                    text=raw.decode(charset, "replace"),
                    headers={k.lower(): v for k, v in r.headers.items()},
                    elapsed_ms=int((time.time() - started) * 1000),
                )
        except urllib.error.HTTPError as e:
            resp = Response(
                url=url,
                status=e.code,
                headers={k.lower(): v for k, v in (e.headers or {}).items()},
                elapsed_ms=int((time.time() - started) * 1000),
                error=f"HTTP {e.code}",
            )
        except Exception as e:  # 連線失敗、逾時、DNS
            resp = Response(
                url=url,
                status=0,
                elapsed_ms=int((time.time() - started) * 1000),
                error=f"{type(e).__name__}: {e}",
            )

        payload = asdict(resp)
        payload.pop("from_cache", None)
        write_json(cp, payload)
        return resp

    def get_json(self, url: str, **kw) -> Any:
        r = self.get(url, **kw)
        if not r.ok:
            return None
        try:
            return json.loads(r.text)
        except json.JSONDecodeError:
            return None


# --------------------------------------------------------------------------
# URL 工具
# --------------------------------------------------------------------------


def origin_of(url: str) -> str:
    p = urllib.parse.urlparse(url)
    return f"{p.scheme}://{p.netloc}"


def normalize_url(url: str, base: str = "") -> str:
    """絕對化、去掉 fragment 與常見追蹤參數、去掉結尾斜線差異。"""
    if base:
        url = urllib.parse.urljoin(base, url)
    p = urllib.parse.urlparse(url)
    if p.scheme not in ("http", "https"):
        return ""
    q = [
        (k, v)
        for k, v in urllib.parse.parse_qsl(p.query)
        if not k.lower().startswith(("utm_", "fbclid", "gclid", "msclkid", "ref"))
    ]
    path = p.path or "/"
    if len(path) > 1 and path.endswith("/"):
        path = path[:-1]
    return urllib.parse.urlunparse(
        (p.scheme, p.netloc.lower(), path, "", urllib.parse.urlencode(q), "")
    )


def same_site(a: str, b: str) -> bool:
    ha = urllib.parse.urlparse(a).netloc.lower().removeprefix("www.")
    hb = urllib.parse.urlparse(b).netloc.lower().removeprefix("www.")
    return ha == hb


# --------------------------------------------------------------------------
# 中文友善的文字處理
# --------------------------------------------------------------------------

CJK_RE = re.compile(r"[一-鿿]")
STOPWORDS = {
    "的", "了", "是", "在", "我", "有", "和", "就", "不", "人", "都", "一", "一個",
    "上", "也", "很", "到", "說", "要", "去", "你", "會", "著", "沒有", "看", "好",
    "自己", "這", "那", "與", "及", "或", "但", "而", "這個", "可以", "我們", "他們",
    "the", "a", "an", "and", "or", "of", "to", "in", "for", "on", "is", "are",
    "with", "your", "you", "we", "it", "this", "that", "at", "by", "from",
}


def text_length(text: str) -> int:
    """中文算字數、英文算詞數，混合內容也不會失真。"""
    cjk = len(CJK_RE.findall(text))
    latin = len(re.findall(r"[A-Za-z]{2,}", text))
    return cjk + latin


def tokenize(text: str, ngram: tuple[int, int] = (2, 4)) -> list[str]:
    """中文用 n-gram 切詞（免裝 jieba），英文用單字。"""
    tokens: list[str] = []
    tokens += [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9'-]{1,}", text)]
    for chunk in re.findall(r"[一-鿿]{2,}", text):
        for n in range(ngram[0], ngram[1] + 1):
            for i in range(len(chunk) - n + 1):
                tokens.append(chunk[i : i + n])
    return [t for t in tokens if t not in STOPWORDS]
