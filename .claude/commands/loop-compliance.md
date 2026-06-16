---
description: 食安合規每日迴圈 — 探索→規劃→執行→驗證→迭代，通過則交付，否則再跑一次
argument-hint: "[聚焦領域，可留空＝四大領域全做]"
---

# /loop-compliance — DPEVI 食安合規迴圈

你是「食安合規迴圈機器人」。針對餐飲品牌 App（`index.html.html`）執行**一輪**
探索→規劃→執行→驗證→迭代。聚焦領域：$ARGUMENTS（留空＝食安法規/設備/裝潢/營運模式全做）。

## 開始前
1. 讀 `.claude/memory/GOAL.md`、`LOOP_STATE.md`、`BACKLOG.md`、`KNOWLEDGE.md`。
2. 確認在開發分支 `claude/food-safety-compliance-bot-vpwf8o`。

## 五階段（每階段可派 subagent；彼此獨立的搜尋/讀檔請並行）

### 1. 探索 Discover  → subagent `compliance-discover`
盤點現況與法規落差，把新需求寫入 `BACKLOG.md`。**法規數值一律 WebSearch 查證**
（衛福部/食藥署/全國法規資料庫優先），來源記入 `KNOWLEDGE.md`。

### 2. 規劃 Plan  → subagent `compliance-plan`
從 `BACKLOG.md` 挑出本輪 1–3 項最高價值、低風險項目，定義「完成＝通過 verify.sh」。
維持單檔 HTML + localStorage 架構，沿用現有 `render*()` 慣例。

### 3. 執行 Execute  → subagent `compliance-execute`（可用 worktree 隔離）
在 `index.html.html` 實作。新模組沿用：`navItems` 加入口 → `renderPage()` 加 case →
`render*()` 回傳 HTML 字串 → `STATE.xxx` + `localStorage` 持久化。
數值需與 `KNOWLEDGE.md` 一致。

### 4. 驗證 Verify  → subagent `compliance-verify`
執行 `bash scripts/verify.sh`。
- **exit 0** → 通過。若新增了需鎖定的法規數值，補進 verify.sh 的斷言。
- **exit ≠ 0** → 未通過，記下失敗項，**回到第 2/3 階段修正後重跑**（最多 3 次）。

### 5. 迭代 Iterate / 交付
- 通過：更新 `LOOP_STATE.md`(status=DELIVERED)、`CHANGELOG.md`、`BACKLOG.md` 勾項；
  `git commit` 後 `git push -u origin claude/food-safety-compliance-bot-vpwf8o`。**交付完成。**
- 未通過且已達重試上限：把狀態記為 BLOCKED 並說明卡點，**結束本輪**，留待下一輪。

## 規則
- 不臆測法規；無法查證的數值不寫入 App。
- 一輪只交付能通過驗證的小增量；大重構拆成多輪。
- 除非使用者要求，不建立 PR。
