// 官方 Threads Graph API 用戶端。
// 文件：https://developers.facebook.com/docs/threads
const GRAPH = 'https://graph.threads.net';
const AUTH = 'https://threads.net';
const API_VERSION = 'v1.0';

// 申請發文與海巡所需的權限範圍
export const SCOPES = [
  'threads_basic',
  'threads_content_publish',
  'threads_manage_replies',
  'threads_manage_insights',
  'threads_keyword_search'
].join(',');

function need(name, value) {
  if (!value) throw new Error(`缺少設定：${name}（請填入 server/.env）`);
  return value;
}

async function call(url, init) {
  const res = await fetch(url, init);
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const msg = body?.error?.message || body?.error_message || res.statusText;
    const err = new Error(`Threads API ${res.status}：${msg}`);
    err.detail = body;
    throw err;
  }
  return body;
}

/* ---------- OAuth ---------- */
export function getAuthUrl(state) {
  const p = new URLSearchParams({
    client_id: need('THREADS_APP_ID', process.env.THREADS_APP_ID),
    redirect_uri: need('THREADS_REDIRECT_URI', process.env.THREADS_REDIRECT_URI),
    scope: SCOPES,
    response_type: 'code',
    state
  });
  return `${AUTH}/oauth/authorize?${p}`;
}

// 用授權碼換短期權杖
export async function exchangeCode(code) {
  const form = new URLSearchParams({
    client_id: need('THREADS_APP_ID', process.env.THREADS_APP_ID),
    client_secret: need('THREADS_APP_SECRET', process.env.THREADS_APP_SECRET),
    grant_type: 'authorization_code',
    redirect_uri: need('THREADS_REDIRECT_URI', process.env.THREADS_REDIRECT_URI),
    code
  });
  // Threads 回傳的 redirect_uri 可能帶 #_，需去除
  return call(`${GRAPH}/oauth/access_token`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: form
  });
}

// 短期權杖換 60 天長期權杖
export async function getLongLivedToken(shortToken) {
  const p = new URLSearchParams({
    grant_type: 'th_exchange_token',
    client_secret: need('THREADS_APP_SECRET', process.env.THREADS_APP_SECRET),
    access_token: shortToken
  });
  return call(`${GRAPH}/access_token?${p}`);
}

// 刷新長期權杖（到期前呼叫）
export async function refreshToken(longToken) {
  const p = new URLSearchParams({ grant_type: 'th_refresh_token', access_token: longToken });
  return call(`${GRAPH}/refresh_access_token?${p}`);
}

/* ---------- 帳號 ---------- */
export async function getProfile(token) {
  const p = new URLSearchParams({
    fields: 'id,username,threads_profile_picture_url,threads_biography',
    access_token: token
  });
  return call(`${GRAPH}/${API_VERSION}/me?${p}`);
}

/* ---------- 發文（兩步驟：建立容器 → 發布）---------- */
export async function createContainer(userId, token, { text, imageUrl, replyToId }) {
  const form = new URLSearchParams({ access_token: token });
  if (imageUrl) {
    form.set('media_type', 'IMAGE');
    form.set('image_url', imageUrl);
    if (text) form.set('text', text);
  } else {
    form.set('media_type', 'TEXT');
    form.set('text', text || '');
  }
  if (replyToId) form.set('reply_to_id', replyToId);
  const r = await call(`${GRAPH}/${API_VERSION}/${userId}/threads`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: form
  });
  return r.id; // creation_id
}

export async function publishContainer(userId, token, creationId) {
  const form = new URLSearchParams({ creation_id: creationId, access_token: token });
  const r = await call(`${GRAPH}/${API_VERSION}/${userId}/threads_publish`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: form
  });
  return r.id; // media_id
}

// 高階：發一則文（圖片建議等容器就緒再發布）
export async function publishPost(userId, token, payload) {
  const creationId = await createContainer(userId, token, payload);
  if (payload.imageUrl) await new Promise(r => setTimeout(r, 30000)); // 媒體處理緩衝
  return publishContainer(userId, token, creationId);
}

/* ---------- 海巡：關鍵字搜尋 ---------- */
export async function keywordSearch(token, q, searchType = 'RECENT') {
  const p = new URLSearchParams({
    q,
    search_type: searchType, // TOP | RECENT
    fields: 'id,text,username,permalink,timestamp',
    access_token: token
  });
  return call(`${GRAPH}/${API_VERSION}/keyword_search?${p}`);
}

/* ---------- 成效 ---------- */
export async function getMediaInsights(mediaId, token) {
  const p = new URLSearchParams({ metric: 'views,likes,replies,reposts,quotes', access_token: token });
  return call(`${GRAPH}/${API_VERSION}/${mediaId}/insights?${p}`);
}
