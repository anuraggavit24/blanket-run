// When there is no signal: keep the run on screen, and keep what the volunteer recorded until it can be sent.
// Everything here lives on this phone only. The address goes as soon as the run is over.
import { state, newId } from "./core.js";

const BOX = "blanket-run-outbox", VIEW = "blanket-run-view", HOURS = 8 * 3600e3;
const read = key => { try { return JSON.parse(localStorage.getItem(key)); } catch { return null; } };
const write = (key, v) => { try { v ? localStorage.setItem(key, JSON.stringify(v)) : localStorage.removeItem(key); return true; } catch { return false; } };

export const mine = () => (read(BOX) || []).filter(x => x.user === state.me?.user);
export const waiting = () => mine().filter(x => !x.error);
const put = list => write(BOX, list.length ? list : null);

// Returns false if this browser will not keep it, so the form must stay filled in.
export function keep(path, body, key, run, what) {
  return put([...(read(BOX) || []), { id: newId(), user: state.me.user, path, body, key, run, what, at: Date.now(), error: "" }]);
}
export const forget = id => put((read(BOX) || []).filter(x => x.id !== id));

// Sends what is waiting, oldest first, with the same keys as before, so nothing can be counted twice.
let sending = false;
export async function flush(api) {
  if (sending || !waiting().length) return 0;
  sending = true;
  let sent = 0;
  try {
    for (const x of waiting()) {
      try { await api("POST", x.path, { ...x.body, key: x.key }); forget(x.id); sent += 1; }
      catch (e) {
        if (!e.status || e.status === 401 || e.status === 429 || e.status >= 500) break;     // try again later
        put((read(BOX) || []).map(y => y.id === x.id ? { ...y, error: e.message } : y));     // a clear no: show it, never drop it
      }
    }
  } finally { sending = false; }
  return sent;
}

// The last good copy of a run in progress, for opening the app again with no signal.
export function remember() {
  const { me, data } = state;
  if (me?.role !== "volunteer") return;
  if (!data.run && !data.pickups.mine.length && !waiting().length) return write(VIEW, null);
  write(VIEW, { me, at: Date.now(), data: { ...data, offers: [], moves: [], checks: [], pickups: { open: [], mine: data.pickups.mine } } });
}
export function recall(user) {
  const v = read(VIEW);
  return v && Date.now() - v.at < HOURS && (!user || v.me.user === user) ? v : null;
}
export const wipe = () => write(VIEW, null);
