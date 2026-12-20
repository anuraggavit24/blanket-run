// Small helpers shared by every page.
export const $ = (s, el = document) => el.querySelector(s);
export class Raw { constructor(s) { this.s = s; } }
export const esc = v => v instanceof Raw ? v.s : Array.isArray(v) ? v.map(esc).join("")
  : v === null || v === undefined || v === false ? ""
  : String(v).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
export const h = (strings, ...vals) => new Raw(strings.reduce((out, s, i) => out + esc(vals[i - 1]) + s));
export const on = (test, word) => new Raw(test ? word : "");          // for attributes such as checked and selected
export const n = (count, one, many = one + "s") => `${count} ${count === 1 ? one : many}`;
export const ago = secs => secs < 90 ? "just now" : secs < 5400 ? `${Math.round(secs / 60)} min ago`
  : secs < 172800 ? `${Math.round(secs / 3600)} h ago` : `${Math.round(secs / 86400)} days ago`;
export const minsLeft = (until, now) => Math.max(0, Math.ceil((until - now) / 60));
export const newId = () => crypto.randomUUID ? crypto.randomUUID()
  : "10000000-1000-4000-8000-100000000000".replace(/[018]/g, c => (c ^ crypto.getRandomValues(new Uint8Array(1))[0] & 15 >> c / 4).toString(16));
export const sum = (rows, f) => rows.reduce((s, r) => s + f(r), 0);

export const ITEMS = { blanket: "Blankets", c02: "Clothes, age 0 to 2", c37: "Clothes, age 3 to 7", c813: "Clothes, age 8 to 13",
  as: "Clothes, adult small", am: "Clothes, adult medium", al: "Clothes, adult large" };
export const SHORT = { blanket: "Blankets", c02: "0 to 2", c37: "3 to 7", c813: "8 to 13", as: "Small", am: "Medium", al: "Large" };
export const CONDITIONS = { heated: "Has a working heater", sound: "Sound building, no heater", damaged: "Broken windows or doors", roofed: "Outdoors, some cover", open: "Outdoors, no cover" };
export const items = box => {                                      // "85 blankets. Clothes: 36 for age 3 to 7, 49 medium"
  const clothes = Object.entries(box).filter(([i, q]) => q && i !== "blanket").map(([i, q]) => `${q} ${i[0] === "c" ? "for age " : ""}${SHORT[i].toLowerCase()}`);
  return [box.blanket && n(box.blanket, "blanket"), clothes.length && `${box.blanket ? "c" : "C"}lothes: ${clothes.join(", ")}`].filter(Boolean).join("; ");
};
export const lineText = x => `${x.qty} ${ITEMS[x.item].toLowerCase()}${x.item !== x.want ? ` (for ${SHORT[x.want].toLowerCase()}, which has run out)` : ""}`;
export const options = (pairs, value) => pairs.map(([k, t]) => h`<option value="${k}" ${on(k === value, "selected")}>${t}</option>`);
export const num = (name, label, value = "", more = "") => h`<label>${label}<input name="${name}" type="number" inputmode="numeric" min="0" value="${value}" ${new Raw(more)} required></label>`;
export const tick = (name, label, checked, more = "") => h`<label class="tick"><input type="checkbox" name="${name}" ${on(checked, "checked")} ${new Raw(more)}><span>${label}</span></label>`;

export const state = { me: null, data: null, ui: {} };
const API = window.BLANKET_API || "";
export async function api(method, path, body) {
  let r;
  const { me } = state, stop = new AbortController(), timer = setTimeout(() => stop.abort(), 20000);   // weak signal can hang for minutes
  try {
    r = await fetch(API + path, { method, signal: stop.signal, headers: { ...(body && { "content-type": "application/json" }), ...(me && { authorization: `Bearer ${me.token}` }) },
      body: body && JSON.stringify(body) });
  } catch { throw Object.assign(new Error("No connection. Check your network and try again."), { status: 0 }); }
  finally { clearTimeout(timer); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(data.error || (r.status === 429 ? "Too many requests. Wait a moment." : "That did not work. Try again.")), { status: r.status, data });
  return data;
}
