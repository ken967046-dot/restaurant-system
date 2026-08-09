---
name: seo-geo-deploy
description: 對一個企業客戶執行完整的 SEO×GEO 自動化部署——從企業評估、爬取、技術稽核、關鍵字爆點分析、GEO 就緒度評估，到產出可直接上線的交付檔案與客戶報告。當使用者說要「幫某某公司做 SEO」「跑一次 GEO 部署」「接了新案子要評估」「產出行銷報告」，或提供一個網址要求行銷診斷時使用。也用於每週／每月的追蹤與報告更新。
---

# SEO×GEO 一鍵部署

這個 skill 驅動 `seo-geo-system/`，把一個網址變成一整包可交付的行銷資產。

## 執行前先確認四件事

缺任何一項就先問使用者，**不要自己猜**——猜錯會讓整份分析失焦：

1. **客戶名稱與網址**（必要）
2. **產業別** —— 對應 `config/industry-rules/*.yaml`，目前有 `restaurant`、`generic`
3. **主要服務地區** —— 決定在地關鍵字加權，可留空
4. **種子關鍵字 3–5 個** —— 沒有的話，先看首頁標題和 Google 商家類別自己提議，再跟使用者確認

## 標準流程

### 新客戶：完整部署

```bash
cd seo-geo-system

# 1. 建立設定檔（非互動）
python3 run.py init --name "客戶名稱" --url "https://example.com" \
  --industry restaurant --location "台北市中山區" \
  --seeds "鐵板燒,無菜單料理" --competitors ""

# 2. 補齊 entity 區塊 —— 這一步直接決定 schema 品質，不要跳過
#    用 Edit 工具編輯 clients/<客戶>.yaml，填入電話、地址、營業時間、價位等

# 3. 跑完整流程
python3 run.py --config clients/<客戶>.yaml
```

### 既有客戶：週追蹤

```bash
cd seo-geo-system
python3 run.py --config clients/<客戶>.yaml --stage crawl,audit,geo,track,report
```

### 只重跑某階段

```bash
python3 run.py --config clients/<客戶>.yaml --stage keywords,generate,report
```
可用階段：`crawl` `audit` `keywords` `geo` `generate` `track` `report`

## 交付物在哪

```
output/<客戶>/
├── report.html                     ← 給客戶看的主報告，先打開這個
├── history.json                    ← 歷次快照，趨勢的來源
└── deliverables/
    ├── checklist.md                ← 施工順序清單
    ├── llms.txt                    ← 放網站根目錄
    ├── robots.txt                  ← 含 AI 爬蟲政策
    ├── sitemap.xml                 ← 放根目錄並提交 Search Console
    ├── schema/paste-into-head.html ← 整包貼進 <head>
    └── briefs/*.md                 ← 可直接發稿的內容簡報
```

## 跑完之後你要做的事（機器做不到的部分）

系統產出的是骨架，**沒有這一步就只是一份漂亮的垃圾**：

1. **打開 `report.html`，讀一遍**，確認結論合理。
   分數異常低通常代表爬蟲被擋或內容需 JS 渲染，那是另一個問題，要先講清楚。
2. **覆核關鍵字分群**，中文意圖誤判很常見（「無菜單」不是在找菜單）。
   發現新的誤判，加進 `pipeline/keywords.py` 的 `INTENT_EXCEPTIONS`。
3. **補上商業判斷**：為什麼這個主題優先？季節性因素有沒有納入？
4. **檢查 `deliverables/` 裡的佔位符** —— 所有 `〔…〕` 都必須換成真實資訊。
   帶著佔位符交付出去，是這套流程最容易犯的低級錯誤。

## 常見狀況

| 狀況 | 意義與處置 |
|---|---|
| 大量頁面字數為 0 | 內容是 JS 渲染。**這是最嚴重的技術問題**，要先解決 SSR/預渲染，否則 GEO 全部無效 |
| 關鍵字數為 0 | 網路不通或自動完成端點被擋。檢查連線；離線環境下此階段本來就跑不出來 |
| 爬蟲只抓到 1 頁 | 首頁沒有內部連結，或 robots.txt 擋住。這本身就是重大發現 |
| 健康分數很低 | 好消息，代表改善空間大、成效容易做出來，提案時這樣講 |
| robots.txt 不允許抓取 | 停止，回報客戶。他們正在主動阻止搜尋引擎收錄 |

## 接新產業怎麼辦

複製 `config/industry-rules/generic.yaml`，改名為 `<產業>.yaml`，
調整 `required_schema`、`extra_modifiers`、`must_answer_questions` 三個區塊。
這就是這套系統「任何企業都通用」的實作方式——**產業知識寫在設定檔，不寫在程式碼裡。**

## 改動邏輯後一定要跑測試

```bash
cd seo-geo-system && python3 test_pipeline.py
```
49 項離線測試，每一條都對應一個曾經真實發生的 bug。
