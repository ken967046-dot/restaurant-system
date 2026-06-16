# CHANGELOG — 已交付增量

## Cycle 2 — 2026-06-16 — 溫度量測記錄 + 營運模式篩選
- 新增「今日溫度量測記錄」：冷藏(≤7°C)/冷凍(≤-18°C)輸入即時判定合格/超標，
  以日期為鍵存於 `loopData[date]._temp_fridge/_temp_freezer`。
- 新增「營運模式篩選器」(全部/內用/外帶/外送/私廚)：依 `STATE.loopMode`
  動態顯示「營運模式」對應檢查項（保留原始索引，不影響勾選紀錄）。
- `STATE.loopMode` 持久化於 localStorage；mode 項目加 `modes` 標籤。
- `scripts/verify.sh` 新增 5 項斷言鎖定 setLoopTemp/setLoopMode 與量測門檻。
- Verify：PASS（20 項斷言全通過，exit 0）。

## Cycle 1 — 2026-06-16 — 每日合規迴圈模組
- 新增側邊欄入口「每日合規迴圈」(`compliance_loop`)。
- 新增 `renderComplianceLoop()`：四大領域（食安法規/設備/裝潢場所/營運模式）每日勾選清單。
- 法定溫度速查卡（冷藏≤7°C、冷凍≤-18°C、熱存≥60°C、複熱≥70°C、危險帶7–60°C、室溫≤2hr）。
- 進度條與「通過驗證(100%)即可交付」狀態。
- `STATE.loopData` 以日期為鍵持久化於 localStorage。
- 新增 `scripts/verify.sh`、迴圈框架（`.claude/`）與每日排程（GitHub Actions）。
- Verify：`scripts/verify.sh` PASS。
