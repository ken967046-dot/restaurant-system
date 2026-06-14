import 'dotenv/config';
import express from 'express';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import { store } from './lib/store.js';
import { startScheduler } from './lib/scheduler.js';
import * as threads from './lib/threads.js';

const __dirname = dirname(fileURLToPath(import.meta.url));
const ROOT = join(__dirname, '..');
const PORT = process.env.PORT || 8787;

const app = express();
app.use(express.json({ limit: '1mb' }));
app.use(express.static(ROOT)); // 提供 threads.html 等前端檔案

// OAuth state（CSRF 防護）暫存於記憶體
const pendingStates = new Set();

const isConfigured = () => !!(process.env.THREADS_APP_ID && process.env.THREADS_APP_SECRET && process.env.THREADS_REDIRECT_URI);

/* ---------- 健康檢查 / 帳號 ---------- */
app.get('/api/health', (req, res) => {
  const db = store.read();
  res.json({
    ok: true,
    configured: isConfigured(),
    connected: !!db.token,
    account: db.account
      ? { username: db.account.username, picture: db.account.picture, expiresAt: db.account.expiresAt }
      : null
  });
});

/* ---------- OAuth 流程 ---------- */
app.get('/auth/threads', (req, res) => {
  if (!isConfigured()) return res.status(400).send('尚未設定 Threads App 憑證，請填寫 server/.env');
  const state = crypto.randomBytes(16).toString('hex');
  pendingStates.add(state);
  setTimeout(() => pendingStates.delete(state), 10 * 60 * 1000);
  res.redirect(threads.getAuthUrl(state));
});

app.get('/auth/callback', async (req, res) => {
  const { code, state, error, error_description } = req.query;
  if (error) return res.redirect('/threads.html?auth=error&msg=' + encodeURIComponent(error_description || error));
  if (!code || !state || !pendingStates.has(state)) return res.redirect('/threads.html?auth=error&msg=invalid_state');
  pendingStates.delete(state);
  try {
    const short = await threads.exchangeCode(String(code));
    const long = await threads.getLongLivedToken(short.access_token);
    const profile = await threads.getProfile(long.access_token);
    store.update(db => {
      db.token = long.access_token;
      db.account = {
        userId: profile.id,
        username: profile.username,
        picture: profile.threads_profile_picture_url || null,
        tokenType: long.token_type,
        expiresAt: Date.now() + (long.expires_in || 0) * 1000
      };
    });
    store.log('auth', `已連結帳號 @${profile.username}`);
    res.redirect('/threads.html?auth=ok');
  } catch (e) {
    res.redirect('/threads.html?auth=error&msg=' + encodeURIComponent(e.message));
  }
});

app.post('/auth/logout', (req, res) => {
  store.update(db => { db.token = null; db.account = null; });
  res.json({ ok: true });
});

/* ---------- 守門：需已連線 ---------- */
function requireAuth(req, res, next) {
  const db = store.read();
  if (!db.token || !db.account) return res.status(401).json({ error: '尚未連結 Threads 帳號' });
  req.db = db;
  next();
}

/* ---------- 排程佇列 ---------- */
app.get('/api/queue', (req, res) => res.json(store.read().queue));

app.post('/api/queue', requireAuth, (req, res) => {
  const { text, scheduledAt, imageUrl } = req.body || {};
  if (!text || !text.trim()) return res.status(400).json({ error: '內文不可為空' });
  if (text.length > 500) return res.status(400).json({ error: '超過 500 字上限' });
  if (!scheduledAt) return res.status(400).json({ error: '缺少排程時間' });
  const post = {
    id: crypto.randomBytes(5).toString('hex'),
    text: text.trim(),
    imageUrl: imageUrl || null,
    scheduledAt,
    status: 'pending',
    createdAt: new Date().toISOString()
  };
  store.update(db => db.queue.push(post));
  store.log('schedule', `已排程：「${post.text.slice(0, 24)}…」 @ ${scheduledAt}`);
  res.json(post);
});

app.delete('/api/queue/:id', requireAuth, (req, res) => {
  store.update(db => { db.queue = db.queue.filter(p => p.id !== req.params.id); });
  res.json({ ok: true });
});

/* ---------- 立即發布 ---------- */
app.post('/api/publish', requireAuth, async (req, res) => {
  const { text, imageUrl } = req.body || {};
  if (!text || !text.trim()) return res.status(400).json({ error: '內文不可為空' });
  try {
    const mediaId = await threads.publishPost(req.db.account.userId, req.db.token, { text: text.trim(), imageUrl });
    store.log('publish', `已即時發布：「${text.slice(0, 24)}…」`);
    res.json({ ok: true, mediaId });
  } catch (e) {
    res.status(502).json({ error: e.message, detail: e.detail });
  }
});

/* ---------- 海巡：關鍵字搜尋 ---------- */
app.get('/api/search', requireAuth, async (req, res) => {
  const { q, type } = req.query;
  if (!q) return res.status(400).json({ error: '缺少關鍵字 q' });
  try {
    const r = await threads.keywordSearch(req.db.token, String(q), type === 'top' ? 'TOP' : 'RECENT');
    res.json(r.data || []);
  } catch (e) {
    res.status(502).json({ error: e.message, detail: e.detail });
  }
});

/* ---------- 海巡：回覆 ---------- */
app.post('/api/reply', requireAuth, async (req, res) => {
  const { replyToId, text } = req.body || {};
  if (!replyToId || !text) return res.status(400).json({ error: '缺少 replyToId 或內文' });
  try {
    const mediaId = await threads.publishPost(req.db.account.userId, req.db.token, { text: text.trim(), replyToId });
    store.log('reply', `已回覆貼文 ${replyToId}`);
    res.json({ ok: true, mediaId });
  } catch (e) {
    res.status(502).json({ error: e.message, detail: e.detail });
  }
});

/* ---------- 軌跡 ---------- */
app.get('/api/log', (req, res) => res.json(store.read().log));

app.listen(PORT, () => {
  console.log(`\n  潮汐 TIDAL 後端已啟動  →  http://localhost:${PORT}/threads.html`);
  console.log(`  Threads 憑證：${isConfigured() ? '已設定 ✓' : '未設定（僅原型模式）'}\n`);
  startScheduler();
});
