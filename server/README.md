# 潮汐 TIDAL — 後端（官方 Threads API 串接）

讓 `threads.html` 從「設計原型」升級為**真正能發文**的工具：OAuth 連結帳號、排程到期自動發布、海巡關鍵字搜尋與回覆，皆透過官方 [Threads Graph API](https://developers.facebook.com/docs/threads)。

## 為什麼需要後端？
Threads API 採 OAuth，**App Secret 與長期權杖必須留在伺服器端**，不能放進瀏覽器。所以發文／搜尋一律由此後端代理；前端只負責介面。

## 快速開始
```bash
cd server
npm install
cp .env.example .env      # 填入你的 Threads App 憑證
npm start                 # http://localhost:8787/threads.html
```
未填憑證時，前端會自動以「原型模式」運作（資料存本機），不會壞掉。

## 設定 Threads App
1. 到 <https://developers.facebook.com/> 建立 App，加入 **Threads** 使用案例。
2. 取得 **App ID / App Secret**，填入 `.env`。
3. 在「Threads → 設定 → Redirect Callback URLs」加入：
   `http://localhost:8787/auth/callback`（須與 `.env` 的 `THREADS_REDIRECT_URI` 完全一致）。
4. 將要測試的帳號加入 App 的測試者並接受邀請。
5. 啟動後端，開啟前端，點側欄「連結帳號」完成授權。

權限範圍：`threads_basic`、`threads_content_publish`、`threads_manage_replies`、`threads_manage_insights`、`threads_keyword_search`。

## API
| 方法 | 路徑 | 說明 |
|---|---|---|
| GET | `/api/health` | 連線/設定狀態 |
| GET | `/auth/threads` → `/auth/callback` | OAuth 授權與回呼 |
| GET / POST / DELETE | `/api/queue[/:id]` | 排程佇列 |
| POST | `/api/publish` | 立即發文 |
| GET | `/api/search?q=` | 海巡關鍵字搜尋 |
| POST | `/api/reply` | 對指定貼文回覆 |
| GET | `/api/log` | 自動化軌跡 |

排程器每 30 秒檢查到期貼文並發布，長期權杖在到期前 7 天自動刷新。

## 注意
- `data.json`、`.env` 已在 `.gitignore`，**請勿提交權杖**。
- 原型用 JSON 檔儲存；正式環境請改用資料庫並加密權杖。
- 海巡回覆保留人工核可關卡，請遵循 Threads 平台規範，避免機械式洗版。
