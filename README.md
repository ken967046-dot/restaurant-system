# restaurant-system

餐飲管理系統 ＋ SEO×GEO 行銷自動化部署系統

---

## 這個 Repo 有兩個東西

### 1. 餐飲管理系統
`index.html.html` —— 單檔的餐飲業全店管理系統前端。

### 2. SEO×GEO 行銷自動化部署系統
把「幫一家企業做行銷診斷與部署」從三週的手工活，變成一天的自動化流程。
接案用，任何產業都適用。

---

## 從哪裡開始

**完全沒有行銷經驗** → 從 [`docs/00-總覽.md`](docs/00-總覽.md) 開始讀，
五份文件，用餐飲的邏輯解釋整套架構。

**想直接跑起來：**
```bash
cd seo-geo-system
python3 test_pipeline.py                       # 確認系統正常（49 項測試）
python3 run.py init --name "客戶" --url "https://..."
python3 run.py --config clients/客戶.yaml
open output/客戶/report.html
```

---

## 目錄

```
docs/                        教學文件（從零開始）
├── 00-總覽.md
├── 01-SEO基礎.md
├── 02-GEO基礎.md
├── 03-整合架構.md
├── 04-接案SOP.md
└── 05-指標與報告.md

.claude/
├── agents/                  行銷部門（8 個子代理）
└── skills/seo-geo-deploy/   一鍵部署技能

seo-geo-system/              自動化系統本體
├── run.py                   主控台
├── test_pipeline.py         回歸測試
├── pipeline/                七道工序
├── config/industry-rules/   產業知識（不寫在程式碼裡）
├── clients/                 客戶設定檔
└── output/                  分析結果與交付檔案
```

---

## 行銷部門的八個崗位

| 子代理 | 職責 |
|---|---|
| `client-intake-auditor` | 接案評估與報價。守門員，決定案子該不該接 |
| `industry-crawler` | 產業資料爬蟲。只負責事實，不做判斷 |
| `keyword-strategist` | 關鍵字策略。決定「做什麼主題、順序是什麼」 |
| `geo-architect` | GEO 內容架構。決定「怎麼寫才會被 AI 引用」 |
| `conversion-copywriter` | 轉換文案。把流量變成訂位與來電 |
| `technical-seo-engineer` | 技術實作。把建議真的裝上去 |
| `local-seo-specialist` | 在地 SEO 與 Google 商家檔案。餐飲業的主戰場 |
| `marketing-analyst` | 成效追蹤與報告。客戶唯一會看的產出 |

詳細分工見 [`docs/00-總覽.md`](docs/00-總覽.md)。

---

## 技術需求

- Python 3.9+
- PyYAML

不需要任何付費 API。
