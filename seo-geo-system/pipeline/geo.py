"""GEO 引擎（Generative Engine Optimization / 生成式引擎最佳化）。

對應你團隊裡的【GEO 內容架構師】。

先講清楚 GEO 跟 SEO 的差別，這決定了底下每一條規則為什麼長這樣：

  SEO 的目標是「被排上去」——爭的是十個藍色連結裡的一個位置。
  GEO 的目標是「被引用」——爭的是 AI 回答裡那一句「根據 X 家的資料…」。

排名靠的是頁面權威；引用靠的是「這段文字好不好抄」。
語言模型在生成答案時，會優先取用：
  1. 自成一體的段落（不用讀上下文就看得懂）
  2. 有明確主詞的句子（「我們」不算主詞，「大直鐵板燒 XX」才算）
  3. 帶具體數字、日期、單位的陳述
  4. 結構化的清單與表格
  5. 有出處、有作者、有更新時間的內容

所以 GEO 不是玄學，它是可稽核的。底下十條規則每一條都能打分。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, asdict, field

from .common import text_length
from .crawl import Page

# 可被引用的句子必備的具體性訊號
NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?\s*(?:%|％|元|人|分鐘|小時|天|年|月|坪|席|道|份|公尺|公里|kg|g|ml)")
DATE_RE = re.compile(r"(20\d{2}\s*[年/-]\s*\d{1,2}|更新於|最後更新|Last updated)")
# 中文問句的辨識。「嗎」「呢」幾乎只作疑問語尾助詞，可以直接當訊號，
# 不必要求後面有問號——實務上很多標題根本不加標點。
QUESTION_RE = re.compile(
    r"(什麼|怎麼|如何|為何|為什麼|哪些|哪家|哪間|哪個|哪裡|多少|幾點|幾個|"
    r"能不能|可不可以|要不要|有沒有|是否|嗎|呢[？?]|[？?])"
)


@dataclass
class GeoRule:
    key: str
    name: str
    weight: int
    passed: bool = False
    detail: str = ""
    fix: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class GeoPageScore:
    url: str
    score: int
    rules: list[dict] = field(default_factory=list)
    quotable_blocks: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


# --------------------------------------------------------------------------
# 十條 GEO 規則
# --------------------------------------------------------------------------


def evaluate_page(page: Page, entity: dict) -> GeoPageScore:
    """對單一頁面跑完十條規則。"""
    text = page.text or ""
    heads = page.h2 + page.h3
    rules: list[GeoRule] = []

    def rule(key, name, weight, passed, detail, fix):
        rules.append(GeoRule(key, name, weight, passed, detail, fix))

    # 1. 實體明確度 —— AI 必須知道「你是誰」
    brand = entity.get("name", "")
    brand_mentions = text.count(brand) if brand else 0
    rule(
        "entity_clarity", "實體明確度（品牌名在正文中被完整寫出）", 12,
        brand_mentions >= 2,
        f"「{brand}」在正文出現 {brand_mentions} 次",
        "不要通篇「我們」。每 300 字至少完整寫一次品牌全名，AI 才能把事實掛在你的實體上。",
    )

    # 2. 答案優先 —— 第一段就給結論
    first = text[:220]
    answer_first = bool(first) and (
        bool(NUMBER_RE.search(first)) or len(first) > 80
    ) and not first.startswith(("歡迎", "您好", "本公司成立"))
    rule(
        "answer_first", "答案優先（開頭 200 字內直接給結論）", 14,
        answer_first,
        f"開頭：「{first[:60]}…」",
        "把結論寫在最前面，40–60 字一句話講完，後面才展開。AI 幾乎只抄開頭那段。",
    )

    # 3. 問句式標題 —— 對齊使用者的提問方式
    q_heads = [h for h in heads if QUESTION_RE.search(h)]
    rule(
        "question_headings", "問句式小標（H2/H3 用使用者的問法）", 10,
        len(q_heads) >= 2,
        f"{len(q_heads)}/{len(heads)} 個小標是問句",
        "把「服務項目」改成「你們提供哪些服務？」。標題越接近使用者輸入，越容易被匹配。",
    )

    # 4. 具體數字
    numbers = NUMBER_RE.findall(text)
    rule(
        "specificity", "具體性（數字、單位、量化陳述）", 12,
        len(numbers) >= 3,
        f"偵測到 {len(numbers)} 處量化陳述",
        "「品質很好」不會被引用，「連續 3 年米其林必比登推薦、平均候位 25 分鐘」會。",
    )

    # 5. 結構化區塊
    rule(
        "structure", "結構化（清單與表格）", 10,
        (page.lists + page.tables) >= 2,
        f"清單 {page.lists} 個、表格 {page.tables} 個",
        "把可比較的資訊做成表格、可列舉的做成清單。這是 AI 最容易整段取用的格式。",
    )

    # 6. FAQ 區塊
    has_faq = "FAQPage" in page.schema_types or len(q_heads) >= 3
    rule(
        "faq", "FAQ 區塊（含 FAQPage schema）", 12,
        has_faq,
        "已偵測到 FAQ 結構" if has_faq else "未偵測到 FAQ",
        "每個重要頁面加 5–8 組問答，並掛 FAQPage schema。這是被 AI 引用性價比最高的一招。",
    )

    # 7. 結構化資料
    rule(
        "schema", "結構化資料（JSON-LD）", 12,
        bool(page.schema_types),
        f"型別：{', '.join(page.schema_types) or '（無）'}",
        "沒有 schema，AI 只能靠猜。用系統產出的 JSON-LD 直接貼進 <head>。",
    )

    # 8. 新鮮度
    fresh = bool(DATE_RE.search(text)) or "dateModified" in str(page.jsonld)
    rule(
        "freshness", "新鮮度訊號（可見的更新日期）", 8,
        fresh,
        "找到日期訊號" if fresh else "頁面上沒有任何日期",
        "在頁面顯示「最後更新：YYYY-MM-DD」，並在 schema 填 dateModified。AI 偏好新資料。",
    )

    # 9. 內容深度
    rule(
        "depth", "內容深度（足以支撐一個完整答案）", 6,
        page.word_count >= 600,
        f"{page.word_count} 字",
        "低於 600 字很難涵蓋一個完整意圖。目標 800–1500 字，但不要灌水。",
    )

    # 10. 權威訊號
    authority = len(page.external_links) >= 2 or any(
        t in page.schema_types for t in ("Author", "Person", "Review", "AggregateRating")
    )
    rule(
        "authority", "權威訊號（作者、評價、外部佐證）", 4,
        authority,
        f"外部連結 {len(page.external_links)} 個、schema {', '.join(page.schema_types) or '無'}",
        "標示作者與經歷、引用官方資料來源、露出真實評價。E-E-A-T 對 AI 引用同樣有效。",
    )

    total_w = sum(r.weight for r in rules)
    got = sum(r.weight for r in rules if r.passed)
    return GeoPageScore(
        url=page.url,
        score=int(round(got / total_w * 100)) if total_w else 0,
        rules=[r.to_dict() for r in rules],
        quotable_blocks=count_quotable_blocks(text),
    )


def count_quotable_blocks(text: str) -> int:
    """數出「可獨立被引用」的句子：夠長、有主詞、帶具體資訊。"""
    n = 0
    for sent in re.split(r"[。！？!?\n]", text):
        s = sent.strip()
        if 25 <= text_length(s) <= 120 and (NUMBER_RE.search(s) or "、" in s):
            n += 1
    return n


def evaluate_site(pages: list[Page], entity: dict) -> dict:
    live = [p for p in pages if p.status == 200]
    scores = [evaluate_page(p, entity) for p in live]
    avg = int(sum(s.score for s in scores) / len(scores)) if scores else 0

    # 全站層級的規則失敗統計 → 找出系統性問題
    fail_counter: dict[str, dict] = {}
    for s in scores:
        for r in s.rules:
            if not r["passed"]:
                slot = fail_counter.setdefault(
                    r["key"], {"name": r["name"], "fix": r["fix"], "count": 0, "weight": r["weight"]}
                )
                slot["count"] += 1
    systemic = sorted(
        fail_counter.values(), key=lambda x: x["count"] * x["weight"], reverse=True
    )

    return {
        "site_score": avg,
        "pages": [s.to_dict() for s in scores],
        "systemic_gaps": systemic,
        "quotable_total": sum(s.quotable_blocks for s in scores),
    }


# --------------------------------------------------------------------------
# GEO 內容生成規則
# --------------------------------------------------------------------------


def answer_block_template(question: str, entity: dict) -> str:
    """產生一個「可被引用」的答案區塊骨架。

    這個格式不是隨便設計的：
      第 1 行 = 直接答案（AI 抄這一句）
      第 2–4 行 = 支撐證據（AI 抄這幾句當佐證）
      最後 = 出處與時間（讓 AI 敢引用）
    """
    name = entity.get("name", "【品牌全名】")
    return f"""### {question}

**{name}的答案：**〔用 40–60 字直接回答，句子裡必須出現「{name}」與至少一個具體數字。〕

支撐資訊：
- 〔數據或事實 1，帶單位〕
- 〔數據或事實 2，帶時間〕
- 〔數據或事實 3，帶對象或條件〕

> 資料來源：{name}官方資訊，最後更新〔YYYY-MM-DD〕
"""


# 通用問句樣板。順序刻意排過：越前面的越接近成交，
# 因為 AI 引用時偏好取用前面的區塊，而前面的區塊也是讀者最先看到的。
QUESTION_TEMPLATES = [
    "{head}要多少錢？",
    "{head}需要預約嗎？怎麼預約？",
    "{head}在哪裡？怎麼過去？",
    "{head}適合什麼樣的人？",
    "{head}和其他選擇有什麼不同？",
    "{head}要注意什麼？",
    "{head}的流程是什麼？",
]


def derive_questions(head: str, terms: list[str], n: int = 5) -> list[str]:
    """為一個主題群產出 n 個**互不重複**的問句。

    優先用關鍵字裡本來就是問句的（那是使用者真實的問法），
    不夠的才用樣板補。樣板一定要輪替，不能重複同一句——
    重複的佔位符會讓文案不知道要寫什麼，最後五個區塊都被跳過。
    """
    def norm(s: str) -> str:
        # 去掉標點與空白再比對，避免「要多少錢」和「要多少錢？」被當成兩題
        return re.sub(r"[\s？?。，,、！!]+", "", s)

    out: list[str] = []
    seen: set[str] = set()

    def add(q: str) -> None:
        key = norm(q)
        if key and key not in seen:
            seen.add(key)
            out.append(q)

    for t in terms:
        if QUESTION_RE.search(t):
            add(t)
        if len(out) >= n:
            return out[:n]

    for tpl in QUESTION_TEMPLATES:
        add(tpl.format(head=head))
        if len(out) >= n:
            break
    return out[:n]


def generate_content_brief(cluster: dict, entity: dict, geo_gaps: list[dict]) -> str:
    """把一個關鍵字群變成一份可以直接發稿的內容簡報。"""
    name = entity.get("name", "【品牌】")
    head = cluster["head_term"]
    terms = cluster["sample_terms"]
    questions = derive_questions(head, terms, n=5)

    gap_lines = "\n".join(
        f"- {g['name']}：全站有 {g['count']} 頁沒過 → {g['fix']}" for g in geo_gaps[:4]
    ) or "- （無系統性缺口）"

    answers = "\n".join(answer_block_template(q, entity) for q in questions[:5])

    return f"""# 內容簡報：{head}

## 一、基本設定
| 項目 | 內容 |
|---|---|
| 主關鍵字 | {head} |
| 搜尋意圖 | {cluster['dominant_intent']} |
| 建議頁型 | {cluster['recommended_page']} |
| 機會分數 | {cluster['top_score']}（群組總分 {cluster['total_score']}） |
| 競爭空隙 | {cluster['gap_avg']}（越接近 1 表示競品做得越少） |
| 目標字數 | 1,000–1,500 字 |

## 二、必須涵蓋的關鍵字
{chr(10).join(f'- {t}' for t in terms)}

> 寫作規則：主關鍵字放在 title、H1、開頭 100 字內、以及至少一個 H2。
> 其餘關鍵字自然分佈，**不要硬塞**。塞關鍵字在現在的演算法下是扣分項。

## 三、SEO 結構
- **Title（15–30 字）**：{head}｜〔利益點〕｜{name}
- **Meta description（60–80 字）**：一句話說明讀者能得到什麼，含主關鍵字。
- **H1**：與 title 同義但不完全相同。
- **URL**：/〔英文或拼音短 slug〕/，不超過 3 層。

## 四、GEO 結構（決定會不會被 AI 引用）
本頁必須包含以下五組「答案優先」區塊：

{answers}

## 五、本站系統性 GEO 缺口（寫這頁時一併補掉）
{gap_lines}

## 六、結構化資料
於 <head> 置入本系統產出的 JSON-LD：`schema/faq.jsonld` 與對應頁型的 schema。

## 七、發布前檢查清單
- [ ] 開頭 200 字內出現結論與品牌全名
- [ ] 至少 3 處具體數字（帶單位）
- [ ] 至少 1 個表格或 2 個清單
- [ ] 5 組以上 FAQ 並掛 FAQPage schema
- [ ] 頁面顯示「最後更新」日期
- [ ] 從既有的高流量頁面加 2 條內鏈指向本頁
- [ ] 圖片全部有 alt
"""
