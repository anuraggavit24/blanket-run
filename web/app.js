import { $, h, n, sum, api, state, newId, ITEMS } from "./core.js";
import { admin, hub, safety } from "./staff.js";
import { volunteer, load } from "./field.js";
import { shelter } from "./shelter.js";

const main = $("#main");
const fresh = () => ({ zone: "all", vehicle: "bike", runId: newId(), hindi: state.ui.hindi });
let lastText = "", busy = null, toastTimer;

try { state.me = JSON.parse(sessionStorage.getItem("me")); } catch { /* storage can be blocked */ }
const remember = v => { state.me = v; try { v ? sessionStorage.setItem("me", JSON.stringify(v)) : sessionStorage.removeItem("me"); } catch { /* fine */ } };
state.ui = fresh();

function toast(text, bad) {
  const t = $("#toast");
  t.textContent = text; t.className = bad ? "on bad" : "on";
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.className = "", 5000);
}

// ---------- demo accounts ----------
const PEOPLE = {
  "demo-admin": { role: "admin", name: "Meera", as: "admin", title: "Admin", text: "See every hub on the map, send stock where it is short, and check what does not add up." },
  "demo-hub": { role: "hub", name: "Kashmere Gate", as: "hub", title: "Hub", text: "Hand over runs, take donations, wash what comes back, and see what every other hub has." },
  "demo-asha": { role: "volunteer", name: "Asha", as: "volunteer", title: "Volunteer, Asha", text: "Claim a run, find someone a bed for the night, or help with a safety check." },
  "demo-ravi": { role: "volunteer", name: "Ravi", as: "volunteer", title: "Volunteer, Ravi", text: "Open on a second phone. Tap Claim on the top run at the same moment as Asha. Only one of you gets it." },
  "demo-shelter": { role: "shelter", name: "Lantern House", as: "shelter", title: "Full shelter", text: "Lantern House has no beds left. Move Kanta to a women-only shelter, or Geeta's family together. Also in Hindi." },
  "demo-shelter-2": { role: "shelter", name: "Marigold House", as: "women's shelter", title: "Shelter with beds", text: "Marigold House is for women. Say yes to Lantern House, then record who arrived." },
  "demo-safety": { role: "safety", name: "Farida", as: "safety person", title: "Safety person", text: "The only one at a hub who can open a person's card, and only while a check is open." },
};
async function signIn(user) {
  const { token } = await api("POST", "/demo-login", { user });
  remember({ user, token, role: PEOPLE[user].role, name: PEOPLE[user].name, as: PEOPLE[user].as });
  state.ui = fresh(); state.data = null; draw(); window.scrollTo(0, 0); main.focus({ preventScroll: true });
}                                                               // act() loads the page next
function signOut() { remember(null); state.ui = fresh(); state.data = null; refresh(); }

// ---------- loading and drawing ----------
async function refresh(force) {
  const asked = state.me;
  try {
    const d = await api("GET", asked ? `/${asked.role}` : "/stats");
    if (asked !== state.me) return;
    state.data = d;
    if (asked?.role === "admin") await loadPlaces();
  } catch (e) {
    if (e.status === 401 && state.me) { toast("You were signed out. Choose a role to continue.", true); return signOut(); }
    if (!state.data) { main.innerHTML = h`<p class="wait err">${e.message}</p>`.s; lastText = ""; }
    return;
  }
  // Never redraw under someone's fingers.
  const typing = main.contains(document.activeElement) && document.activeElement.matches("input,select,textarea");
  if (force || !(typing || $("form[data-dirty]", main))) draw();
}
async function loadPlaces() {
  const { ui, data } = state;
  if (!ui.hub) { admin(); }                                    // picks the emptiest hub
  const hub = ui.hub, { places } = await api("GET", `/admin/hub/${hub}`);
  if (ui.hub === hub && state.data === data) ui.places = { hub, list: places };
}
function draw() {
  const { me, data } = state;
  $("#top").innerHTML = h`<div class="bar"><a class="brand" href="#" data-do="home">Blanket Run</a>${me
    ? h`<span>${me.name}, ${me.as}</span><button data-do="out">Switch role</button>` : ""}</div><div class="weave"></div>
    <div class="note">Demo. Street counts are from a 2024 survey. Every shelter, person and stock number is made up by a program. Never enter a real person.</div>`.s;
  if (!data) return;
  const text = ({ admin, volunteer, hub, shelter, safety }[me?.role] || landing)().s;
  if (text === lastText) return;
  const open = [...main.querySelectorAll("details")].map(d => d.open), keep = document.activeElement?.closest?.("[data-hub]")?.dataset.hub;
  lastText = text; main.innerHTML = text;
  main.querySelectorAll("details").forEach((d, i) => { if (open[i]) d.open = true; });
  if (keep) $(`svg [data-hub="${keep}"]`)?.focus({ preventScroll: true });
}

// ---------- landing ----------
function landing() {
  const { data } = state, left = sum(data.zones, z => z.people - z.covered);
  return h`<section class="hero"><div>
      <h1>A clean blanket, a safe bed, and someone who notices if you don't come back</h1>
      <p>Blanket Run sends blankets and warm clothes to the people in Delhi who need them most tonight, finds free beds that suit them, and checks on anyone who goes missing in between.</p>
      <p><b class="num">${left.toLocaleString("en-IN")}</b> people still need a blanket. <b class="num">${data.delivered}</b> items delivered so far.</p>
    </div>
    <div class="blanket" role="img" aria-label="${data.zones.map(z => `${z.name}: ${z.covered} of ${z.people} people have a blanket`).join(". ")}">
      ${data.zones.map(z => { const full = z.people ? Math.floor(20 * z.covered / z.people) : 20;
        return h`<div class="stripe"><b>${z.name}</b><div class="threads">${Array.from({ length: 20 }, (_, i) => h`<i class="${i < full ? "" : "gap"}"></i>`)}</div><span class="num">${z.people - z.covered} without</span></div>`; })}
      <p class="key">Woven means covered. Each thread is 5% of the people around that hub.</p>
    </div></section>
  <section class="enter"><h2>Try it as</h2><ul class="roles">
    ${Object.entries(PEOPLE).map(([u, p]) => h`<li><h3>${p.title}</h3><p>${p.text}</p><button data-do="in" data-user="${u}">Open as ${p.name}</button></li>`)}
  </ul></section>
  <section class="how">
    <div><h3>Who goes first</h3><p>People without a blanket, weighted for children, seniors, and how cold the place is. It decides the share, never who gets nothing.</p></div>
    <div><h3>Nothing used goes out unwashed</h3><p>Anything that comes back used waits in washing. The app will not offer it again until the hub says it is clean.</p></div>
    <div><h3>People stay private</h3><p>A card says what someone needs, never an illness. Volunteers, hubs and admins never see a name, and every time a card is opened it is written down.</p></div>
  </section>`;
}

// ---------- actions ----------
async function act(button, work) {
  if (button?.disabled) return;                                // the same button, tapped twice
  if (button) button.disabled = true;
  while (busy) await busy;                                      // a tap during a refresh waits its turn
  let done; busy = new Promise(r => done = r);
  const tidy = () => main.querySelectorAll("form[data-dirty]").forEach(f => delete f.dataset.dirty);
  try {
    const said = await work();
    tidy(); document.activeElement?.blur?.();
    if (said) toast(said);
    await refresh(true);
  } catch (e) {
    if (e.status === 401 && state.me) { toast("You were signed out. Choose a role to continue.", true); signOut(); }
    else toast(e.message, true);
    if (e.status === 409 && state.me) { tidy(); await refresh(true); }
  } finally { busy = null; done(); if (button) button.disabled = false; }
}
async function claim(offer) {
  const { ui, data } = state;
  try {
    const r = await api("POST", "/runs", { run_id: ui.runId, drop_id: offer.drop_id, hub_id: offer.hub_id, vehicle: ui.vehicle, lines: load(offer.lines, data.vehicles[ui.vehicle]) });
    ui.next = null; ui.runId = newId(); window.scrollTo(0, 0);
    return r.total < r.asked ? `${n(r.total, "item")} held for you. Others took the rest while you were looking.` : `${n(r.total, "item")} held for you`;
  } catch (e) {
    if (e.status === 409 && e.data && "next_offer" in e.data) { ui.next = { message: e.message, offer: e.data.next_offer }; window.scrollTo(0, 0); }
    throw e;
  }
}
// Each thing sent gets a key. If the reply is lost, sending it again uses the same key, so it is never counted twice.
const sending = {};
async function post(path, body = {}) {
  const old = sending[path], mine = sending[path] = old && Date.now() - old.at < 600000 ? old : { key: newId(), at: Date.now() };
  try {
    const r = await api("POST", path, { ...body, key: mine.key });
    delete sending[path];
    if (r.repeated) setTimeout(() => toast("This had already been saved, so it was not counted twice."), 50);
    return r;
  } catch (e) {
    if (e.status && e.status < 500) delete sending[path];         // a clear no. Otherwise it may have gone through
    else if (!e.status) e.message = "The connection dropped. Press the same button again. It will not be counted twice.";
    throw e;
  }
}
async function planTrip(places) {
  const { ui } = state, hub = ui.plan?.hub_id || (ui.zone === "all" ? null : ui.zone);
  ui.plan = await post("/trips/plan", { hub_id: hub, vehicle: ui.vehicle, places });
}
const list = (v, prefix, count) => Array.from({ length: count }, (_, i) => v[prefix + i]);
const ticked = (v, prefix) => Object.keys(v).filter(k => k.startsWith(prefix) && v[k]).map(k => k.slice(prefix.length));
const said = (text, work) => async (v, f) => { await work(v, f); return text; };
const FORMS = {
  deliver: async (v, f) => { const c = +f.dataset.lines, r = await post(`/runs/${f.dataset.run}/deliver`, { ...v, given: list(v, "g", c), lost: list(v, "l", c) }); return r.to_return ? `Recorded. Bring ${r.to_return} back.` : "Delivery recorded. Thank you."; },
  spot: async v => { const d = await post("/spots", v); state.ui.spot = false; state.ui.zone = d.hub_id; return `${d.shown} added`; },
  "could-not": async (v, f) => { const r = await post(`/runs/${f.dataset.run}/could-not`, v); return `Thank you for telling us. Bring ${n(r.to_return, "item")} back.`; },
  handover: said("Handover confirmed", (v, f) => post(`/runs/${f.dataset.run}/handover`, { qty: list(v, "q", Object.keys(v).length) })),
  return: said("Return confirmed", (v, f) => post(`/runs/${f.dataset.run}/return`, { unused: list(v, "c", +f.dataset.lines), used: list(v, "w", +f.dataset.lines) })),
  transfer: said("Count confirmed", (v, f) => post(`/hub/received/${f.dataset.run}`, { items: v })),
  "take-in": async v => { await post("/hub/take-in", { ...v, used: v.used === "yes" }); return v.used === "yes" ? `${v.qty} added to washing` : `${v.qty} added to the shelf`; },
  washed: said("Washing updated", v => post("/hub/washed", v)),
  received: said("Count confirmed", (v, f) => post(`/runs/${f.dataset.run}/received`, { received: list(v, "r", +f.dataset.lines) })),
  tonight: said("Numbers saved", v => post("/shelter/tonight", v)),
  adjust: said("Correction added", v => post("/admin/adjust", v)),
  beds: async v => {
    const { ui, me } = state, people = ticked(v, "p:"), chosen = (state.data.people || []).filter(p => people.includes(p.person_id));
    ui.party = { near: v.near, men: v.men, women: v.women, children: v.children, people, near_hospital: v.near_hospital, agreed: v.agreed };
    const women = chosen.filter(p => p.stays === "women").length;
    ui.beds = await post("/beds", { near: v.near, near_hospital: v.near_hospital || chosen.some(p => p.needs.includes("near_hospital")),
      men: v.men + (me.role === "shelter" ? chosen.length - women : 0), women: v.women + women, children: v.children + sum(chosen, p => p.children) });
    setTimeout(() => $("#beds")?.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth" }), 60);
  },
  "said-no": said("Reason saved", v => post("/beds/said-no", v)),
  arrived: async (v, f) => { const r = await post(`/moves/${f.dataset.id}/arrived`, { ...v, people: ticked(v, "p:") }); return r.missing ? `Saved. A safety check has started for ${n(r.missing, "person", "people")}.` : "Arrivals saved"; },
  "check-in": async v => { const r = await post("/people/check-in", v); return `${r.name || "They"} checked in`; },
  card: async (v, f) => {
    const body = { ...v, needs: ticked(v, "n:"), child_ages: (v.child_ages.match(/\d+/g) || []).map(Number), leave_by: v.leave_by ? Math.floor(Date.parse(v.leave_by + "T18:00:00+05:30") / 1000) : 0 };
    const r = await post(f.dataset.id ? `/people/${f.dataset.id}/edit` : "/people", body);
    state.ui.card = null;
    return f.dataset.id ? "Card saved" : `Card made. Write this number on their card: ${r.person_id}`;
  },
  ask: said("Volunteers have been asked", (v, f) => post(`/checks/${f.dataset.id}/ask`, v)),
  brief: said("Saved. The volunteer can report back now.", (v, f) => post(`/checks/${f.dataset.id}/brief`, v)),
  report: said("The hub has been told. Thank you.", (v, f) => post(`/checks/${f.dataset.id}/report`, v)),
  "close-check": async (v, f) => { await post(`/checks/${f.dataset.id}/close`, v); state.ui.card = null; return "Check closed"; },
};
const top = () => { draw(); window.scrollTo(0, 0); };
const tap = (text, work) => b => act(b, async () => { await work(b); return text; });
const CLICKS = {
  jump: b => { const el = $(b.dataset.to); if (el.tagName === "DETAILS") el.open = true; el.scrollIntoView({ block: "start" }); el.querySelector("input,select,button")?.focus({ preventScroll: true }); },
  plan: b => act(b, () => planTrip([])),
  "plan-less": b => act(b, () => planTrip(state.ui.plan.stops.map(s => s.drop_id).filter(i => i !== b.dataset.drop))),
  "plan-off": () => { state.ui.plan = null; draw(); },
  "plan-claim": b => act(b, async () => {
    const p = state.ui.plan;
    try {
      const r = await post("/trips", { hub_id: p.hub_id, vehicle: p.vehicle, places: p.stops.map(s => s.drop_id) });
      state.ui.plan = null; window.scrollTo(0, 0);
      return r.gone ? `${n(r.stops, "stop")} held for you. Someone else took ${r.gone}.` : `${n(r.stops, "stop")} held for you`;
    } catch (e) { if (e.status === 409) state.ui.plan = null; throw e; }        // a dropped connection keeps the plan, to send again
  }),
  "trip-cancel": tap("Trip cancelled", b => post(`/trips/${b.dataset.id}/cancel`)),
  "trip-handover": tap("Handover confirmed", b => post(`/trips/${b.dataset.id}/handover`)),
  stop: b => { state.ui.stop = b.dataset.run; draw(); $(".steps")?.scrollIntoView({ block: "center" }); },
  home: () => state.me ? signOut() : refresh(true),
  out: signOut,
  in: b => act(b, () => signIn(b.dataset.user)),
  tab: b => { Object.assign(state.ui, { tab: b.dataset.tab, card: null, beds: null, party: null, spot: false }); top(); },
  lang: () => { state.ui.hindi = !state.ui.hindi; document.activeElement?.blur?.(); draw(); },
  hub: async b => { const { ui, me } = state; ui.hub = b.dataset.hub; ui.allPlaces = false; draw(); if (me.role === "admin") { try { await loadPlaces(); } catch (e) { toast(e.message, true); } draw(); } },
  "all-places": () => { state.ui.allPlaces = !state.ui.allPlaces; draw(); },
  approve: tap("Sent. The other hub counts it in.", b => post("/admin/approve", { id: b.dataset.id })),
  claim: b => act(b, () => claim(state.data.offers.find(o => o.drop_id === b.dataset.drop))),
  "claim-next": b => act(b, () => claim(state.ui.next.offer)),
  "write-off": b => { if (b.dataset.sure) return act(b, async () => { const r = await post(`/runs/${b.dataset.run}/write-off`); return `${n(r.missing, "item")} recorded as missing`; }); b.dataset.sure = 1; b.textContent = "Sure? Press again"; },
  reassign: tap("Volunteers have been asked again", b => post(`/checks/${b.dataset.id}/reassign`)),
  cancel: tap("Run cancelled", b => post(`/runs/${b.dataset.run}/cancel`)),
  "next-off": () => { state.ui.next = null; draw(); },
  "spot-on": () => { state.ui.spot = true; top(); },
  "spot-off": () => { state.ui.spot = false; draw(); },
  same: tap("Thank you. Your count is up to date.", () => post("/shelter/tonight", { same: true })),
  answer: b => act(b, async () => { await post(`/moves/${b.dataset.id}/answer`, { yes: !!b.dataset.yes }); return b.dataset.yes ? "Told them yes" : "Told them no"; }),
  "ask-beds": b => act(b, async () => { const { ui } = state; await post("/moves", { ...ui.party, to: b.dataset.id }); ui.beds = ui.party = null; window.scrollTo(0, 0); return "Beds held while the shelter answers"; }),
  "move-cancel": tap("Cancelled", b => post(`/moves/${b.dataset.id}/cancel`)),
  "turned-away": tap("Thank you. That shelter's count is now marked as unsure.", b => post(`/moves/${b.dataset.id}/turned-away`)),
  person: b => act(b, async () => { await post(`/people/${b.dataset.id}/${b.dataset.what}`); return b.dataset.what === "seen" ? "Marked as seen" : "Marked as left"; }),
  "start-check": b => act(b, async () => { await post(`/people/${b.dataset.id}/check`, { reason: b.dataset.why }); Object.assign(state.ui, { card: null, tab: "tonight" }); return "A safety check has started"; }),
  "card-new": () => { state.ui.card = {}; top(); },
  "card-open": b => act(b, async () => { state.ui.card = (await post(`/people/${b.dataset.id}/open`)).card; window.scrollTo(0, 0); }),
  "card-off": () => { state.ui.card = null; draw(); },
  "card-remove": b => { if (b.dataset.sure) return act(b, async () => { await post(`/people/${b.dataset.id}/remove`); state.ui.card = null; return "Card removed"; }); b.dataset.sure = 1; b.textContent = state.ui.hindi ? "पक्का? फिर दबाएँ" : "Sure? Press again to remove"; },
  "check-card": b => act(b, async () => { state.ui.card = await post(`/checks/${b.dataset.id}/card`); }),
  "check-accept": tap("Thank you. Please visit the hub.", b => post(`/checks/${b.dataset.id}/accept`)),
  "check-back": tap("No problem. Someone else can take it.", b => post(`/checks/${b.dataset.id}/hand-back`)),
};
document.addEventListener("click", e => {
  const b = e.target.closest("[data-do]");
  if (b) { e.preventDefault(); CLICKS[b.dataset.do](b); }
});
document.addEventListener("keydown", e => {                       // hubs on the map work from the keyboard too
  const b = (e.key === "Enter" || e.key === " ") && e.target.closest?.("svg [data-do]");
  if (b) { e.preventDefault(); CLICKS[b.dataset.do](b); }
});
document.addEventListener("submit", e => {
  e.preventDefault();
  const f = e.target, v = {};
  for (const el of f.elements) if (el.name) v[el.name] = el.type === "checkbox" ? el.checked : el.type === "number" || "n" in el.dataset ? Number(el.value) : el.value;
  act($("button:not([type=button])", f), () => FORMS[f.dataset.form](v, f));
});
main.addEventListener("input", e => {
  const change = e.target.dataset.change;
  if (change && "live" in e.target.dataset) {                     // a search box keeps its cursor while the list changes
    state.ui[change] = e.target.value; draw();
    const box = $(`[data-change="${change}"]`); box.focus(); box.setSelectionRange(box.value.length, box.value.length); return;
  }
  if (e.target.dataset.family && e.target.checked) main.querySelectorAll(`[data-family="${e.target.dataset.family}"]`).forEach(x => { x.checked = true; });
  if (change === "more") {
    const add = e.target.value;
    if (add) { e.target.blur(); act(null, () => planTrip([...state.ui.plan.stops.map(s => s.drop_id), add])); }
    return;
  }
  if (change) {
    state.ui.plan = null;                                         // another hub or vehicle means another trip
    state.ui[change] = e.target.value; e.target.blur(); draw(); return; }
  const f = e.target.closest("form"); if (f) f.dataset.dirty = "1";
});

draw(); refresh();
setInterval(() => { if (!document.hidden && !busy && !state.ui.card) refresh(); }, 6000);
