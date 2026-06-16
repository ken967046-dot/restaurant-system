#!/usr/bin/env bash
# ============================================================
# verify.sh — DPEVI 迴圈的「驗證(Verify)」階段
# 對單檔 App (index.html.html) 做可重複的自動化檢查。
# 全部通過 → exit 0（通過驗證，可交付）
# 任一失敗   → exit 1（未通過，迴圈需再跑一次）
# ============================================================
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP="$ROOT/index.html.html"
FAIL=0
pass() { printf '  \033[32m✓\033[0m %s\n' "$1"; }
fail() { printf '  \033[31m✗\033[0m %s\n' "$1"; FAIL=1; }

echo "▶ Verify: 食安合規迴圈 App"

# 1) 檔案存在
if [[ -f "$APP" ]]; then pass "index.html.html 存在"; else fail "找不到 index.html.html"; echo "FAIL"; exit 1; fi

# 2) 抽出主要內嵌 <script> 並做 JS 語法檢查 (node --check)
TMPJS="$(mktemp /tmp/app-XXXXXX.js)"
awk '/^<script>$/{f=1;next} /^<\/script>$/{f=0} f{print}' "$APP" > "$TMPJS"
if [[ -s "$TMPJS" ]] && node --check "$TMPJS" 2>/tmp/nodeerr; then
  pass "內嵌 JavaScript 語法正確 (node --check)"
else
  fail "內嵌 JavaScript 語法錯誤：$(cat /tmp/nodeerr 2>/dev/null | head -3)"
fi
rm -f "$TMPJS"

# 3) 接線斷言：每日合規迴圈模組已正確掛載
assert_grep() { if grep -q "$1" "$APP"; then pass "$2"; else fail "$2（找不到：$1）"; fi; }
assert_grep "function renderComplianceLoop"          "renderComplianceLoop() 已定義"
assert_grep "case 'compliance_loop': return renderComplianceLoop()" "renderPage 已接線 compliance_loop"
assert_grep "id: 'compliance_loop'"                  "側邊欄 navItems 已加入入口"
assert_grep "loopData: JSON.parse(localStorage"      "STATE.loopData 已持久化"
assert_grep "const LOOP_DOMAINS"                     "四大領域資料 LOOP_DOMAINS 已定義"

# 4) 四大領域齊全
for d in foodsafety equipment decor mode; do
  assert_grep "id: '$d'" "領域已涵蓋：$d"
done

# 4b) Cycle 2：溫度量測記錄 + 營運模式篩選
assert_grep "function setLoopTemp"   "每日溫度量測 setLoopTemp() 已定義"
assert_grep "function setLoopMode"   "營運模式篩選 setLoopMode() 已定義"
assert_grep "loopMode: localStorage" "STATE.loopMode 已持久化"
assert_grep "Number(fridge) <= 7"    "冷藏量測合格判定 ≤7°C 正確"
assert_grep "Number(freezer) <= -18" "冷凍量測合格判定 ≤-18°C 正確"

# 5) 法定溫度事實正確（避免迭代中被改錯）
assert_grep "≤ 7°C"   "冷藏溫度基準 ≤7°C 正確"
assert_grep "≤ -18°C" "冷凍溫度基準 ≤-18°C 正確"
assert_grep "≥ 60°C"  "熱存溫度基準 ≥60°C 正確"
assert_grep "7 – 60°C" "危險溫度帶 7–60°C 正確"

echo "------------------------------------------------------------"
if [[ $FAIL -eq 0 ]]; then echo -e "\033[32m✓ PASS — 通過驗證，可交付\033[0m"; exit 0
else echo -e "\033[31m✗ FAIL — 未通過驗證，迴圈需再跑一次\033[0m"; exit 1; fi
