// 極簡 JSON 檔案儲存層。原型用途，正式環境請換成資料庫。
import { readFileSync, writeFileSync, existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const __dirname = dirname(fileURLToPath(import.meta.url));
const FILE = join(__dirname, '..', 'data.json');

const DEFAULTS = {
  account: null,          // { userId, username, picture, tokenType, expiresAt }
  token: null,            // 長期存取權杖（僅存後端，不外流）
  queue: [],              // 排程貼文 [{ id, text, scheduledAt, status, mediaId, error, imageUrl }]
  log: []                 // 自動化軌跡
};

function read() {
  if (!existsSync(FILE)) return structuredClone(DEFAULTS);
  try {
    return { ...structuredClone(DEFAULTS), ...JSON.parse(readFileSync(FILE, 'utf8')) };
  } catch {
    return structuredClone(DEFAULTS);
  }
}

function write(db) {
  writeFileSync(FILE, JSON.stringify(db, null, 2));
}

export const store = {
  read,
  write,
  update(fn) {
    const db = read();
    fn(db);
    write(db);
    return db;
  },
  log(type, message) {
    return this.update(db => {
      db.log.unshift({ id: Math.random().toString(36).slice(2, 9), type, message, at: new Date().toISOString() });
      db.log = db.log.slice(0, 200);
    });
  }
};
