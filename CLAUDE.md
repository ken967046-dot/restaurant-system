# restaurant-system — 專案說明 (CLAUDE.md)

餐飲品牌管理 App，單檔架構：`index.html.html`（HTML + 內嵌 CSS/JS，localStorage 持久化，
**無建置工具**）。直接用瀏覽器開啟即可執行。

## 架構慣例（新增功能務必沿用）
- 全域狀態：`const STATE = {...}`，每欄位以 `localStorage.getItem/setItem` 持久化。
- 路由：`STATE.currentPage` → `renderPage()` switch → `render*()` 回傳 HTML 字串 → `render()` 寫入 DOM。
- 導覽：`navItems` 陣列定義側邊欄入口。
- 樣式：用既有 class（`.card/.page-head/.btn/.toolbar`）與 CSS 變數（`var(--accent)` 等），勿引入外部框架。

## 食安合規迴圈機器人（DPEVI）
每日對 App 迭代「合規能力」的自動化迴圈：探索→規劃→執行→驗證→迭代，通過驗證才交付。

- 啟動一輪：slash command **`/loop-compliance [領域]`**（`.claude/commands/`）。
- 子代理：`compliance-discover / -plan / -execute / -verify`（`.claude/agents/`）。
- 記憶：`.claude/memory/`
  - `GOAL.md`（北極星，取代不存在的 /goal）、`LOOP_STATE.md`（輪次/狀態）、
    `BACKLOG.md`（需求佇列）、`KNOWLEDGE.md`（已查證法規事實）、`CHANGELOG.md`（交付紀錄）。
- 驗證：**`bash scripts/verify.sh`**（語法 + 接線 + 法定數值斷言）；exit 0 = 通過＝可交付。
- 每日排程：`.github/workflows/daily-compliance-loop.yml`（cron；需設 `ANTHROPIC_API_KEY`）。
- 連線期間想定時重跑：可用 `/loop 10m /loop-compliance`。

## 規則
- 法規數值一律查證（衛福部/食藥署/全國法規資料庫優先）並記入 `KNOWLEDGE.md`；不臆測。
- 開發分支：`claude/food-safety-compliance-bot-vpwf8o`。除非明確要求，不建立 PR。
- 改動 `index.html.html` 後必跑 `scripts/verify.sh`。
