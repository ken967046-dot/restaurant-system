"""關鍵字挖掘層：從種子字擴展 → 分群 → 算「爆點分數」。

對應你團隊裡的【關鍵字策略官】。

爆點分數（Opportunity Score, 0–100）由四個因子相乘：
  需求訊號 Demand    —— 這個字有沒有人搜（自動完成建議的出現次數與位置）
  意圖價值 Intent    —— 搜這個字的人離掏錢多近（交易型 > 商業型 > 資訊型 > 導航型）
  競爭空隙 Gap       —— 競品有沒有做（沒人做 = 空隙大）
  在地加權 Local     —— 有沒有帶地區詞（在地商家的黃金地帶）

為什麼不用搜尋量？因為免費取不到誠實的搜尋量。與其用假數字騙自己，
不如用「需求訊號 × 競爭空隙」這種可驗證的代理指標排序，再靠追蹤層的真實
點擊資料逐週校正。這是這套系統跟坊間工具最大的差別。
"""

from __future__ import annotations

import re
import urllib.parse
from collections import Counter
from dataclasses import dataclass, asdict, field

from .common import Fetcher, log, tokenize
from .crawl import Page

# 意圖分類的訊號詞（繁中 + 英文）
INTENT_SIGNALS = {
    "transactional": ["訂位", "預約", "訂購", "外送", "價格", "價位", "多少錢", "菜單",
                      "優惠", "團購", "報價", "費用", "訂餐", "buy", "price", "order", "booking"],
    "commercial": ["推薦", "比較", "評價", "心得", "排行", "哪家好", "值得", "ptt", "dcard",
                   "review", "best", "vs", "top"],
    "informational": ["怎麼", "如何", "為什麼", "是什麼", "教學", "步驟", "注意事項", "差別",
                      "how", "what", "why", "guide"],
}
INTENT_VALUE = {
    "transactional": 1.0,
    "commercial": 0.8,
    "informational": 0.5,
    "navigational": 0.3,
}

# 已知的中文子字串陷阱：左邊出現時，強制歸到右邊的意圖。
# 接新產業踩到新的誤判，就往這裡加一行。
INTENT_EXCEPTIONS = {
    "無菜單": "commercial",     # 無菜單料理是一種形式，不是在找菜單價目
    "不用預約": "informational",
    "免訂位": "informational",
    "訂位教學": "informational",
}

# 擴展修飾詞：把一個種子字炸成幾十個長尾
MODIFIERS = {
    "intent": ["推薦", "評價", "價格", "菜單", "訂位", "外送", "優惠", "營業時間", "停車"],
    "compare": ["比較", "哪家好", "ptt", "dcard", "排行", "懶人包"],
    "question": ["怎麼選", "是什麼", "要多少錢", "適合誰", "注意事項"],
    "audience": ["家庭", "聚餐", "約會", "商務", "一個人", "寵物友善", "素食"],
}


@dataclass
class Keyword:
    term: str
    source: str                 # suggest / competitor / seed / site
    intent: str = "informational"
    demand: float = 0.0
    gap: float = 0.5
    local: float = 0.0
    score: float = 0.0
    cluster: str = ""
    competitor_hits: int = 0
    on_site: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


# --------------------------------------------------------------------------
# 擴展來源
# --------------------------------------------------------------------------


def google_suggest(query: str, fetcher: Fetcher, hl: str = "zh-TW", gl: str = "tw") -> list[str]:
    """Google 自動完成公開端點。這是免費、即時、且反映真實搜尋行為的需求訊號。"""
    url = (
        "https://suggestqueries.google.com/complete/search?client=firefox"
        f"&hl={hl}&gl={gl}&q={urllib.parse.quote(query)}"
    )
    data = fetcher.get_json(url, max_age_h=72)
    if isinstance(data, list) and len(data) > 1 and isinstance(data[1], list):
        return [s for s in data[1] if isinstance(s, str)]
    return []


def expand_seeds(
    seeds: list[str],
    location: str,
    fetcher: Fetcher,
    depth: int = 2,
    hl: str = "zh-TW",
    gl: str = "tw",
) -> Counter:
    """種子 → 修飾詞組合 → 自動完成 → 第二層擴展。回傳 term -> 出現次數（需求訊號）。"""
    signal: Counter = Counter()
    queries: list[str] = []

    for seed in seeds:
        base = [seed]
        if location:
            base.append(f"{location}{seed}")
        for b in base:
            queries.append(b)
            for group in MODIFIERS.values():
                queries += [f"{b} {m}" for m in group]

    seen_q: set[str] = set()
    for i, q in enumerate(queries):
        if q in seen_q:
            continue
        seen_q.add(q)
        for rank, s in enumerate(google_suggest(q, fetcher, hl, gl)):
            # 排在越前面的建議，需求訊號越強
            signal[s.strip()] += max(1.0, 10 - rank) / 10
        if (i + 1) % 20 == 0:
            log("keywords", f"已展開 {i + 1}/{len(queries)} 組查詢，累積 {len(signal)} 個字")

    if depth > 1:
        # 第二層：拿第一層最強的字再展一次，挖更深的長尾
        top = [t for t, _ in signal.most_common(25)]
        for t in top:
            for s in google_suggest(t, fetcher, hl, gl):
                signal[s.strip()] += 0.5
        log("keywords", f"第二層擴展完成，總計 {len(signal)} 個候選字")

    return signal


def mine_competitors(competitor_pages: dict[str, list[Page]], top_n: int = 200) -> Counter:
    """從競品的標題、H1、H2 挖他們正在打的主題。他們花錢驗證過的，我們白拿。"""
    c: Counter = Counter()
    for _origin, pages in competitor_pages.items():
        for p in pages:
            if p.status != 200:
                continue
            for text, weight in [(p.title, 3), (" ".join(p.h1), 3), (" ".join(p.h2), 2),
                                 (" ".join(p.h3), 1)]:
                for tok in tokenize(text, ngram=(2, 6)):
                    c[tok] += weight
    return Counter(dict(c.most_common(top_n)))


def site_coverage(pages: list[Page]) -> set[str]:
    """自己站上已經在講的詞。用來判斷「這個機會我做了沒」。"""
    covered: set[str] = set()
    for p in pages:
        if p.status != 200:
            continue
        for text in [p.title, " ".join(p.h1), " ".join(p.h2)]:
            covered.update(tokenize(text, ngram=(2, 6)))
    return covered


# --------------------------------------------------------------------------
# 評分
# --------------------------------------------------------------------------


def classify_intent(term: str) -> str:
    """用「最長匹配」判斷意圖，而不是「第一個匹配」。

    中文是連續字串，子字串誤判很常見：「無菜單」會命中「菜單」、
    「不用預約」會命中「預約」。改成比較匹配長度，長的贏；
    再加一組例外詞，把已知的複合陷阱擋掉。
    """
    t = term.lower()
    for wrong, right in INTENT_EXCEPTIONS.items():
        if wrong in t:
            return right

    best_intent, best_len = "informational", 0
    for intent, words in INTENT_SIGNALS.items():
        for w in words:
            if w in t and len(w) > best_len:
                best_intent, best_len = intent, len(w)
            elif w in t and len(w) == best_len:
                # 長度相同時，離成交越近的意圖優先
                if INTENT_VALUE[intent] > INTENT_VALUE[best_intent]:
                    best_intent = intent
    return best_intent


def _distinctive_tokens(terms: list[str], threshold: float = 0.6) -> tuple[dict, set]:
    """找出「區辨性 token」。

    種子字（例如「鐵板燒」）會出現在幾乎每個候選詞裡，
    拿它算競爭度或覆蓋率，結果會全部一樣、等於沒有訊號。
    所以先算文件頻率，把出現率超過門檻的 token 當作通用詞剔除，
    剩下的才是真正區分這個字跟那個字的部分。
    """
    cache: dict[str, set] = {}
    df: Counter = Counter()
    for t in terms:
        toks = set(tokenize(t, ngram=(2, 6)))
        cache[t] = toks
        for tk in toks:
            df[tk] += 1
    n = len(terms) or 1
    universal = {tk for tk, c in df.items() if c / n > threshold}
    return cache, universal


def build_keywords(
    signal: Counter,
    competitor_terms: Counter,
    covered: set[str],
    location: str,
    brand_terms: list[str],
    limit: int = 150,
) -> list[Keyword]:
    terms = [t for t in signal if 2 <= len(t) <= 40]
    if not terms:
        return []

    max_signal = max(signal.values()) if signal else 1.0
    tok_cache, universal = _distinctive_tokens(terms)

    # 先算每個字的競品命中數，再拿「這批字裡的最大值」當分母。
    # 用批內相對值而非競品詞的絕對頻次，空隙分數才會分散開來。
    hits_map: dict[str, float] = {}
    for term in terms:
        distinctive = tok_cache[term] - universal
        hits_map[term] = sum(competitor_terms.get(tk, 0) for tk in distinctive)
    max_hits = max(hits_map.values()) if any(hits_map.values()) else 1.0

    out: list[Keyword] = []
    for term in terms:
        raw = signal[term]
        low = term.lower()
        if any(b.lower() in low for b in brand_terms if b):
            intent = "navigational"
        else:
            intent = classify_intent(term)

        demand = min(1.0, raw / max_signal)
        # 競品做得越少 → 空隙越大；但完全沒人做也可能是沒需求，故給下限 0.15
        gap = max(0.15, 1.0 - min(1.0, hits_map[term] / max_hits))
        local = 1.0 if (location and location in term) else 0.0

        # 覆蓋率用「區辨性 token 的重疊比例」判斷，
        # 避免只因為站上提過種子字，就把所有長尾都當成已經做過。
        distinctive = tok_cache[term] - universal
        if distinctive:
            on_site = len(distinctive & covered) / len(distinctive) >= 0.5
        else:
            on_site = bool(tok_cache[term] & covered)

        score = (
            demand * 40
            + INTENT_VALUE[intent] * 30
            + gap * 20
            + local * 10
        )
        if on_site:
            score *= 0.65  # 已經做過的，優先度降低但不歸零（可能需要優化）

        out.append(
            Keyword(
                term=term,
                source="suggest",
                intent=intent,
                demand=round(demand, 3),
                gap=round(gap, 3),
                local=local,
                score=round(score, 1),
                competitor_hits=int(hits_map[term]),
                on_site=on_site,
            )
        )

    out.sort(key=lambda k: k.score, reverse=True)
    return out[:limit]


def cluster_keywords(keywords: list[Keyword], min_size: int = 2) -> dict[str, list[Keyword]]:
    """用共同 n-gram 分群。同一群 = 同一個搜尋意圖 = 應該做成同一頁。

    一個意圖做一頁，是內容規劃最重要的一條規則。
    分成兩頁會自相殘殺（keyword cannibalization），排名兩邊都上不去。
    """
    clusters: dict[str, list[Keyword]] = {}
    assigned: set[str] = set()
    total = len(keywords) or 1

    # 以出現頻率最高的 n-gram 當群心
    gram_count: Counter = Counter()
    for k in keywords:
        for g in set(tokenize(k.term, ngram=(2, 4))):
            gram_count[g] += 1

    for gram, cnt in gram_count.most_common():
        if cnt < min_size:
            break
        # 出現在超過六成關鍵字裡的 n-gram 是種子字，不是主題。
        # 拿它當群心會把所有字吸進同一群，等於沒分群。
        if cnt / total > 0.6:
            continue
        members = [
            k for k in keywords
            if k.term not in assigned and gram in k.term.lower()
        ]
        if len(members) >= min_size:
            for m in members:
                m.cluster = gram
                assigned.add(m.term)
            clusters[gram] = sorted(members, key=lambda k: k.score, reverse=True)

    # 沒被歸群的長尾字不要全丟進「其他」——那等於把最寶貴的長尾放棄掉。
    # 改依搜尋意圖分開，每一群仍然對應得到一個具體頁型。
    leftovers = [k for k in keywords if k.term not in assigned]
    if leftovers:
        intent_zh = {
            "transactional": "長尾・交易型",
            "commercial": "長尾・比較型",
            "informational": "長尾・資訊型",
            "navigational": "長尾・品牌型",
        }
        buckets: dict[str, list[Keyword]] = {}
        for k in leftovers:
            name = intent_zh[k.intent]
            k.cluster = name
            buckets.setdefault(name, []).append(k)
        for name, members in buckets.items():
            clusters[name] = sorted(members, key=lambda x: x.score, reverse=True)

    return dict(
        sorted(
            clusters.items(),
            key=lambda kv: sum(k.score for k in kv[1]),
            reverse=True,
        )
    )


def cluster_summary(clusters: dict[str, list[Keyword]], top: int = 12) -> list[dict]:
    """給報告用的群組摘要：這一群值不值得做、該做成什麼頁。"""
    rows = []
    for name, members in list(clusters.items())[:top]:
        intents = Counter(m.intent for m in members)
        dominant = intents.most_common(1)[0][0]
        page_type = {
            "transactional": "服務／產品頁（含訂位或詢價 CTA）",
            "commercial": "比較或評價頁（表格 + 真實案例）",
            "informational": "指南型文章（答案優先 + FAQ）",
            "navigational": "品牌頁（About／聯絡）",
        }[dominant]
        rows.append({
            "cluster": name,
            "size": len(members),
            "total_score": round(sum(m.score for m in members), 1),
            "top_score": round(max(m.score for m in members), 1),
            "dominant_intent": dominant,
            "recommended_page": page_type,
            "head_term": members[0].term,
            "sample_terms": [m.term for m in members[:8]],
            "gap_avg": round(sum(m.gap for m in members) / len(members), 2),
        })
    return rows
