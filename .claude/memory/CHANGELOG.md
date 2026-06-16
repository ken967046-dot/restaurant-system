# CHANGELOG — 已交付增量

## Cycle 1 — 2026-06-16 — 每日合規迴圈模組
- 新增側邊欄入口「每日合規迴圈」(`compliance_loop`)。
- 新增 `renderComplianceLoop()`：四大領域（食安法規/設備/裝潢場所/營運模式）每日勾選清單。
- 法定溫度速查卡（冷藏≤7°C、冷凍≤-18°C、熱存≥60°C、複熱≥70°C、危險帶7–60°C、室溫≤2hr）。
- 進度條與「通過驗證(100%)即可交付」狀態。
- `STATE.loopData` 以日期為鍵持久化於 localStorage。
- 新增 `scripts/verify.sh`、迴圈框架（`.claude/`）與每日排程（GitHub Actions）。
- Verify：`scripts/verify.sh` PASS。
