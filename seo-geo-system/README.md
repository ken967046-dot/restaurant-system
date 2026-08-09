# SEO×GEO 自動化部署系統

把「幫一家企業做行銷診斷與部署」從三週的手工活，變成一天的自動化流程。

**完全不需要付費 API。** 只用 Python 標準庫 + PyYAML。

---

## 快速開始

```bash
# 確認系統正常（49 項離線測試）
python3 test_pipeline.py

# 建立客戶
python3 run.py init --name "大直鐵板燒" --url "https://example.com" \
  --industry restaurant --location "台北市中山區" --seeds "鐵板燒,無菜單料理"

# 編輯 clients/大直鐵板燒.yaml，補齊 entity 區塊（重要）

# 跑完整流程
python3 run.py --config clients/大直鐵板燒.yaml

# 看報告
open output/大直鐵板燒/report.html
```

---

## 七道工序

```
crawl → audit → keywords → geo → generate → track → report
```

| 階段 | 做什麼 | 產出 |
|---|---|---|
| `crawl` | 爬取本站與競品，解析成結構化資料 | `01-crawl.json` |
| `audit` | 技術 SEO 稽核，依嚴重度排序 | `02-audit.json` |
| `keywords` | 關鍵字擴展、意圖分類、爆點評分、分群 | `03-keywords.json` |
| `geo` | 十條 GEO 規則評分，找系統性缺口 | `04-geo.json` |
| `generate` | 產出可直接上線的檔案 | `deliverables/` |
| `track` | 記錄時間點快照，計算差異 | `history.json` |
| `report` | 產出客戶看得懂的 HTML 報告 | `report.html` |

每個階段都會落地 JSON，**跑到一半失敗，前面的成果不會消失**。

只跑特定階段：
```bash
python3 run.py --config clients/x.yaml --stage keywords,generate,report
```

---

## 交付物

```
output/<客戶>/deliverables/
├── checklist.md                  施工順序清單
├── llms.txt                      放網站根目錄（GEO 專用）
├── robots.txt                    含 AI 爬蟲政策
├── sitemap.xml                   放根目錄並提交 Search Console
├── schema/
│   ├── paste-into-head.html      整包貼進 <head>
│   ├── organization.jsonld
│   ├── website.jsonld
│   └── faq.jsonld
└── briefs/*.md                   可直接發稿的內容簡報
```

---

## 爆點分數怎麼算

```
機會分數 = 需求訊號 40% + 意圖價值 30% + 競爭空隙 20% + 在地加權 10%
```

- **需求訊號**：Google 自動完成建議的出現頻率與排序位置
- **意圖價值**：交易型 1.0 > 商業型 0.8 > 資訊型 0.5 > 導航型 0.3
- **競爭空隙**：競品有沒有做（用「區辨性 token」計算，排除種子字干擾）
- **在地加權**：有沒有帶地區詞

**為什麼不用搜尋量？** 因為免費管道取不到誠實的搜尋量。
與其用假數字騙自己，不如用可驗證的代理指標排序，
再靠 Google Search Console 的真實點擊資料逐月校正。

⚠️ 這是**相對排序用的代理指標，不是絕對搜尋量**。
不要包裝成「月搜尋量 1,200」去跟客戶報告。

---

## 十條 GEO 規則

| # | 規則 | 權重 |
|---|---|---|
| 1 | 實體明確度（品牌全名出現 ≥2 次） | 12 |
| 2 | **答案優先（開頭 200 字給結論）** | **14** |
| 3 | 問句式小標 | 10 |
| 4 | 具體性（帶單位的數字 ≥3 處） | 12 |
| 5 | 結構化（清單 + 表格） | 10 |
| 6 | FAQ 區塊 + FAQPage schema | 12 |
| 7 | 結構化資料（JSON-LD） | 12 |
| 8 | 新鮮度（可見的更新日期） | 8 |
| 9 | 內容深度（≥600 字） | 6 |
| 10 | 權威訊號 | 4 |

---

## 接新產業

**產業知識寫在設定檔，不寫在程式碼裡。** 這就是「通用」的實作方式。

```bash
cp config/industry-rules/generic.yaml config/industry-rules/牙醫診所.yaml
```

只改三個區塊：`required_schema`、`extra_modifiers`、`must_answer_questions`。

---

## 爬蟲倫理（不可妥協）

系統內建且**不應該關掉**的保護：

1. 遵守 `robots.txt`
2. 每次請求間隔 1.5 秒（可調高，不要調到 0）
3. 帶可辨識的 User-Agent（用 `SEOGEO_UA` 環境變數設你的聯絡方式）
4. 所有請求落地快取，重跑不會重複打人家的伺服器
5. 單頁回應上限 4MB

```bash
export SEOGEO_UA="YourAgency-SEO/1.0 (+https://your.site; contact@your.site)"
export SEOGEO_DELAY=2.0
```

抓壞別人的網站，你會從乙方變成被告。

---

## 環境需求

- Python 3.9+
- PyYAML（`pip install pyyaml`）

其餘全部使用標準庫。

---

## 測試

```bash
python3 test_pipeline.py
```

49 項離線測試，涵蓋 HTML 解析、意圖分類、關鍵字評分、分群、
技術稽核、GEO 評分、檔案產出。

**每一條斷言都對應一個曾經真實發生的 bug**，不要因為「看起來多餘」就刪掉。
改動評分或分群邏輯後，一定要跑這支。
