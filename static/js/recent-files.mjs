const DB_NAME = 'scriber-recent-files';
const STORE = 'recent';
const PREF = 'remember';
export const RECENT_LIMIT = 5;
export const RECENT_BYTES = 100 * 1024 * 1024;
let connection;

function openDatabase() {
  if (!connection) {
    connection = new Promise((resolve, reject) => {
      const request = indexedDB.open(DB_NAME, 1);
      request.onupgradeneeded = () => request.result.createObjectStore(STORE, {keyPath:'key'});
      request.onerror = () => reject(request.error);
      request.onblocked = () => reject(new Error('The recent files store is busy in another tab.'));
      request.onsuccess = () => {
        const database = request.result;
        database.onversionchange = database.onclose = () => { database.close(); connection = undefined; };
        resolve(database);
      };
    }).catch(error => { connection = undefined; throw error; });
  }
  return connection;
}

async function transaction(mode, update) {
  const database = await openDatabase();
  return new Promise((resolve, reject) => {
    const tx = database.transaction(STORE, mode), store = tx.objectStore(STORE), read = store.getAll();
    let result, failure;
    tx.oncomplete = () => resolve(result);
    tx.onabort = () => reject(failure || tx.error || new Error('The recent files store could not be updated.'));
    read.onsuccess = () => {
      const records = read.result;
      const remember = records.some(entry => entry.key === PREF && entry.enabled === true);
      const files = records.filter(entry => entry.key !== PREF).sort((a,b) => b.at - a.at);
      try { result = update({remember, files}, store); }
      catch (error) { failure = error; tx.abort(); }
    };
  });
}

export function listRecentFiles() {
  return transaction('readonly', state => state);
}

export function setRememberRecent(enabled) {
  return transaction('readwrite', ({files}, store) => {
    if (!enabled) store.clear();
    store.put({key:PREF, enabled});
    return {remember:enabled, files:enabled ? files : []};
  });
}

export function clearRecentFiles(onlyKey) {
  return transaction('readwrite', ({remember, files}, store) => {
    const remaining = onlyKey === undefined ? [] : files.filter(item => item.key !== onlyKey);
    if (onlyKey !== undefined) store.delete(onlyKey);
    else for (const item of files) store.delete(item.key);
    return {remember, files:remaining};
  });
}

export function recentSelection(previous, incoming, now = Date.now()) {
  const byKey = new Map(previous.map(file => [file.key, file]));
  let stamp = Math.max(now, (previous[0]?.at ?? 0) + 1);
  for (const file of incoming) {
    if (!file.size || file.size > RECENT_BYTES) continue;
    const {name, size, lastModified, type} = file;
    const key = JSON.stringify([name, size, lastModified]);
    byKey.set(key, {key, name, size, lastModified, type, at:stamp++, blob:file});
  }
  const files = [];
  let remaining = RECENT_BYTES;
  for (const entry of [...byKey.values()].sort((a,b) => b.at - a.at)) {
    if (files.length === RECENT_LIMIT || entry.size > remaining) break;
    files.push(entry);
    remaining -= entry.size;
  }
  return files;
}

export function rememberRecentFiles(incoming) {
  return transaction('readwrite', (state, store) => {
    if (!state.remember) return state;
    const files = recentSelection(state.files, incoming);
    const kept = new Set(files.map(entry => entry.key));
    for (const item of state.files) if (!kept.has(item.key)) store.delete(item.key);
    const timestamps = new Map(state.files.map(item => [item.key, item.at]));
    for (const item of files) if (timestamps.get(item.key) !== item.at) store.put(item);
    return {remember:true, files};
  });
}

export function reopenRecentFile(entry) {
  return new File([entry.blob], entry.name, {type:entry.type, lastModified:entry.lastModified});
}
