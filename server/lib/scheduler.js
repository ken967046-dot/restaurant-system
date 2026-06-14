// 排程器：每 30 秒檢查到期的貼文並透過官方 API 發布。
import { store } from './store.js';
import { publishPost, refreshToken } from './threads.js';

const TICK_MS = 30_000;

async function tick() {
  const db = store.read();
  if (!db.token || !db.account) return;

  // 權杖快到期（剩 7 天內）就刷新
  if (db.account.expiresAt && db.account.expiresAt - Date.now() < 7 * 864e5) {
    try {
      const r = await refreshToken(db.token);
      store.update(d => {
        d.token = r.access_token;
        d.account.expiresAt = Date.now() + (r.expires_in || 0) * 1000;
      });
      store.log('token', '已自動刷新長期權杖');
    } catch (e) {
      store.log('error', '權杖刷新失敗：' + e.message);
    }
  }

  const now = Date.now();
  const due = db.queue.filter(p => p.status === 'pending' && new Date(p.scheduledAt).getTime() <= now);
  for (const post of due) {
    // 先標記發布中，避免重複送出
    store.update(d => { const x = d.queue.find(q => q.id === post.id); if (x) x.status = 'publishing'; });
    try {
      const fresh = store.read();
      const mediaId = await publishPost(fresh.account.userId, fresh.token, {
        text: post.text, imageUrl: post.imageUrl
      });
      store.update(d => {
        const x = d.queue.find(q => q.id === post.id);
        if (x) { x.status = 'published'; x.mediaId = mediaId; x.publishedAt = new Date().toISOString(); }
      });
      store.log('publish', `已發布：「${post.text.slice(0, 24)}…」`);
    } catch (e) {
      store.update(d => {
        const x = d.queue.find(q => q.id === post.id);
        if (x) { x.status = 'error'; x.error = e.message; }
      });
      store.log('error', `發布失敗：${e.message}`);
    }
  }
}

export function startScheduler() {
  tick().catch(() => {});
  return setInterval(() => tick().catch(() => {}), TICK_MS);
}
