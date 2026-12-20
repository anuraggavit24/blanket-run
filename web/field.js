// The volunteer's pages.
import { h, n, ago, sum, minsLeft, state, ITEMS, CONDITIONS, items, lineText, options, num, tick } from "./core.js";
import { tabs, OUTCOME, SAID_NO } from "./staff.js";
import { bedList, partyFields } from "./shelter.js";
import { when, giftLine } from "./public.js";
import { mine, waiting, forget } from "./offline.js";

const VEHICLE = { bike: "Bike or scooter, up to 10", car: "Car, up to 40", tempo: "Tempo, up to 300" };
export function load(lines, limit) {                        // blankets first, then clothes, until the vehicle is full
  const out = [];
  for (const x of lines) { const q = Math.min(limit, x.qty); if (q) { out.push({ item: x.item, want: x.want, qty: q }); limit -= q; } }
  return out;
}
const people = (p = {}) => h`<div class="row">${num("children", "Under 18", p.children)}${num("adults", "18 to 59", p.adults)}${num("seniors", "60 and over", p.seniors)}</div>`;
const cover = keys => options(keys.map(k => [k, CONDITIONS[k]]));
const danger = h`<section class="danger"><h2>Someone in danger right now?</h2><p>Call first, before anything in this app.</p><p class="calls"><a href="tel:112">112 <span>Emergency</span></a><a href="tel:1098">1098 <span>A child alone</span></a><a href="tel:181">181 <span>Women's help</span></a></p></section>`;

function offerCard(o, first) {
  const lines = load(o.lines, state.data.vehicles[state.ui.vehicle]), total = sum(lines, x => x.qty), box = {};
  for (const x of lines) box[x.item] = (box[x.item] || 0) + x.qty;
  return h`<li class="offer ${first && "first"}"><div class="top"><div><h3>${o.name}</h3><p class="small">${o.reason}</p></div><div class="big num">${total}<small>to take</small></div></div>
    <p class="small"><b>${items(box)}</b>${lines.some(x => x.item !== x.want) && ". Some are one size up, because the right size has run out"}</p>
    <button class="${first && "main"}" data-do="claim" data-drop="${o.drop_id}">Claim this run from ${o.hub_name} hub</button></li>`;
}

export function volunteer() {
  const { data, ui } = state, tab = ui.tab || "runs", busy = data.checks.filter(c => c.status !== "ASKED").length;
  const top = tabs([["runs", "Runs"], ["bed", "Find a bed"], ["pickups", `Pickups${data.pickups.open.length + data.pickups.mine.length ? ` (${data.pickups.open.length + data.pickups.mine.length})` : ""}`], ["checks", `Safety checks${data.checks.length ? ` (${data.checks.length})` : ""}`]], tab);
  const stuck = mine().filter(x => x.error), sent = new Set(waiting().map(x => x.run));
  const run = data.run && sent.has(data.run.run_id) && !data.trip?.length ? { ...data.run, status: "SENDING" } : data.run;
  return h`${top}<div class="phone">${stuck.map(x => h`<div class="next"><h3>This could not be saved: ${x.what}</h3><p>${x.error}</p><p class="soft">Tell the hub what you gave out, so their count is right.</p><button class="quiet" data-do="unsent" data-id="${x.id}">I have told them</button></div>`)}
    ${tab === "bed" ? bed() : tab === "checks" ? checks() : tab === "pickups" ? pickups() : data.trip?.length ? trip(sent) : run ? currentRun(run, data.now) : ui.spot ? newSpot() : runs()}${danger}</div>`;
}

// A sketch of the route: the hub as a square, stops as numbers. Not a road map.
function sketch(hub, stops) {
  if (stops.length < 2 || stops.some(s => !s.at)) return "";
  const pts = [hub, ...stops.map(s => s.at)].map(([lat, lng]) => [lng * .877, -lat]), xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);
  const [x0, y0] = [Math.min(...xs), Math.min(...ys)], size = Math.max(Math.max(...xs) - x0, Math.max(...ys) - y0) || 1, scale = 190 / size;
  const at = pts.map(([x, y]) => [22 + (x - x0) * scale, 22 + (y - y0) * scale]);
  for (let k = 0; k < 60; k++) for (let i = 0; i < at.length; i++) for (let j = 0; j < i; j++) {     // push numbers apart so none is hidden
    const dx = at[i][0] - at[j][0] || .1, dy = at[i][1] - at[j][1], d = Math.hypot(dx, dy), push = (29 - d) / 2 / d;
    if (d < 29) { at[i][0] += dx * push; at[i][1] += dy * push; at[j][0] -= dx * push; at[j][1] -= dy * push; }
  }
  for (const axis of [0, 1]) { const low = Math.min(...at.map(p => p[axis])); at.forEach(p => { p[axis] = Math.round((p[axis] - low + 22) * 10) / 10; }); }
  const w = Math.max(...at.map(p => p[0])) + 22, t = Math.max(...at.map(p => p[1])) + 22;
  return h`<svg class="route" viewBox="0 0 ${w} ${t}" role="img" aria-label="Sketch of the route: the hub, then ${stops.map(s => s.name || s.drop_name).join(", then ")}, then back">
    <path d="M${at.map(p => p.join(" ")).join("L")}Z"/>${at.slice(1).map(([x, y], i) => h`<circle class="${stops[i].open === false && "done"}" cx="${x}" cy="${y}" r="13"/><text x="${x}" y="${y + 5.5}">${stops[i].stop || i + 1}</text>`)}<rect x="${at[0][0] - 10}" y="${at[0][1] - 10}" width="20" height="20"/></svg>`;
}

const finishable = (o, room) => o.total === o.need && o.total <= room;
function planner() {
  const { data, ui } = state, p = ui.plan;
  if (!p) return h`<section class="offer"><h2>Have room for more?</h2><p>Visit up to 5 small places in one trip. The app picks places near each other and works out the shortest order.</p><button data-do="plan">Plan a trip for me</button></section>`;
  if (!p.stops.length) return h`<section class="offer"><h2>No trip to plan right now</h2><p>There are no small places you can finish from this hub by ${p.vehicle}. Try another hub, or pick a single run below.</p><button class="quiet" data-do="plan-off">Close</button></section>`;
  const limit = data.vehicles[p.vehicle], total = sum(p.stops, s => s.total), ids = p.stops.map(s => s.drop_id);
  const more = p.stops.length < 5 ? data.offers.filter(o => o.hub_id === p.hub_id && !ids.includes(o.drop_id) && finishable(o, limit - total)) : [];
  return h`<section class="offer first"><div class="top"><div><h2>Your trip from ${p.hub_name}</h2><p>${n(p.stops.length, "stop")}, about ${p.km} km there and back${p.stops.length > 1 ? `. One by one it would be ${p.apart_km} km` : ""}.</p></div><div class="big num">${total}<small>of ${limit}</small></div></div>
    ${p.gone ? h`<p class="err">${n(p.gone, "place")} could not be included. Someone may have just taken it.</p>` : ""}
    ${sketch(p.hub_at, p.stops)}
    <ol class="stops">${p.stops.map((s, i) => h`<li data-n="${i + 1}"><div><b>${s.name}</b><p class="small">${s.total} items. ${s.reason}</p></div>${p.stops.length > 1 ? h`<button class="link" data-do="plan-less" data-drop="${s.drop_id}" aria-label="Remove ${s.name}">Remove</button>` : ""}</li>`)}</ol>
    ${more.length ? h`<label>Add another place<select data-change="more"><option value="">Choose</option>${options(more.map(o => [o.drop_id, `${o.name}, ${o.total} items`]))}</select></label>` : ""}
    <button class="main" data-do="plan-claim">Claim all ${n(p.stops.length, "stop")}</button><button class="quiet" data-do="plan-off">Not now</button><p class="small soft">${p.by_road ? "Distances are by road." : "Distances are straight lines. Roads are longer."}</p></section>`;
}

const STOP = { CLAIMED: "To collect", PICKED_UP: "To deliver", DELIVERED: "Delivered", CLOSED: "Done", CANCELLED: "Dropped", SENDING: "Saved on this phone, not sent yet", EXPIRED: "Ran out of time" };
function stopText(r) {
  return r.written_off ? "Written off" : r.status === "DELIVERED" && r.open ? `${r.to_return} to take back` : r.undelivered ? "Not delivered, taken back" : STOP[r.status];
}
function trip(sent) {
  const { data, ui } = state, all = data.trip.map(r => sent.has(r.run_id) ? { ...r, status: "SENDING", open: false } : r), waiting = all.filter(r => r.status === "CLAIMED"), live = all.filter(r => !["CANCELLED", "EXPIRED"].includes(r.status));
  if (waiting.length) return h`<h1>Your trip: ${n(live.length, "stop")}, ${sum(live, r => r.total)} items</h1>
    <div class="offer first"><h3>Go to ${waiting[0].hub_name} hub</h3><p>Collect one bag for each stop. The hub counts them out and confirms on their screen.</p><p><b>${n(minsLeft(waiting[0].expires_at, data.now), "minute")} left.</b> After that someone else can claim them.</p></div>
    ${sketch(data.hub_at, live)}
    <ol class="stops offer">${live.map(r => h`<li data-n="${r.stop}"><div><b>${r.drop_name}</b><p class="small">${items(box(r.lines))}</p></div>${r.status === "CLAIMED" && waiting.length > 1 ? h`<button class="link" data-do="cancel" data-run="${r.run_id}" aria-label="Drop ${r.drop_name}">Drop</button>` : h`<span class="small">${r.status === "CLAIMED" ? "" : stopText(r)}</span>`}</li>`)}</ol>
    <button class="quiet wide" data-do="trip-cancel" data-id="${waiting[0].trip_id}">Cancel the whole trip</button>`;
  const now = all.find(r => r.run_id === ui.stop && r.open) || all.filter(r => r.open).sort((a, b) => (a.status === "DELIVERED") - (b.status === "DELIVERED") || a.stop - b.stop)[0], left = live.filter(r => r.status === "PICKED_UP").length;
  return h`<section class="offer"><h2>${left ? `${n(left, "stop")} to go` : now ? "Last thing: back to the hub" : "All stops recorded"}</h2>${sketch(data.hub_at, live)}
    <ol class="stops">${live.map(r => h`<li data-n="${r.stop}" class="${r.run_id === now?.run_id ? "on" : r.open ? "" : "done"}"><div><b>${r.drop_name}</b><p class="small">${stopText(r)}</p></div>${r.open && r.run_id !== now?.run_id ? h`<button class="link" data-do="stop" data-run="${r.run_id}" aria-label="Go to ${r.drop_name}">Open</button>` : ""}</li>`)}</ol></section>
    ${now ? currentRun(now, data.now) : h`<p>Your last deliveries are saved on this phone. Keep this page open, or open it again when you have signal, and they will be sent.</p>`}`;
}
const box = lines => lines.reduce((b, x) => ({ ...b, [x.item]: (b[x.item] || 0) + x.qty }), {});

function runs() {
  const { data, ui } = state, here = data.offers.filter(o => ui.zone === "all" || o.hub_id === ui.zone);
  const small = ui.vehicle === "tempo" ? [] : here.filter(o => o.total === o.need && o.need <= data.vehicles[ui.vehicle]).sort((a, b) => b.urgency - a.urgency || b.need - a.need || (a.drop_id < b.drop_id ? -1 : 1)).slice(0, 5);
  const big = here.filter(o => !small.includes(o)).slice(0, 8);
  return h`<h1>Where you are needed</h1>
    ${ui.next && h`<div class="next"><div><h3>${ui.next.message}</h3><p class="soft">Nothing was taken from stock for you.</p></div>${ui.next.offer ? h`<p>Next best: <b>${ui.next.offer.name}</b>. ${ui.next.offer.reason}.</p>
      <button data-do="claim-next">Claim ${sum(load(ui.next.offer.lines, data.vehicles[ui.vehicle]), x => x.qty)} items for ${ui.next.offer.name}</button>` : ""}<button class="quiet" data-do="next-off">See all runs</button></div>`}
    <div class="row wide"><label>Collect from<select data-change="zone"><option value="all">Any hub</option>${options(data.hubs.map(x => [x.hub_id, x.name]), ui.zone)}</select></label>
      <label>Travelling by<select data-change="vehicle">${options(Object.entries(VEHICLE), ui.vehicle)}</select></label></div>
    <button class="link" data-do="nearest">Use the hub nearest to me</button>
    ${planner()}
    ${small.length ? h`<section><h2>Small places</h2><p class="small">One trip brings everything these places need, so the first to claim gets it.</p><ul class="stack">${small.map((o, i) => offerCard(o, i === 0))}</ul></section>` : ""}
    ${big.length ? h`<section><h2>Biggest need</h2><p class="small">Several volunteers can help here.</p><ul class="stack">${big.map((o, i) => offerCard(o, !small.length && i === 0))}</ul></section>` : ""}
    ${here.length ? "" : h`<p>No runs from this hub right now. Try any hub, or check back when more stock arrives.</p>`}
    <button class="quiet wide" data-do="spot-on">Add a place you found</button>`;
}

const loading = h`<p data-areas>Loading</p>`;
function newSpot() {
  if (!state.areas) return loading;
  return h`<h1>Add a place you found</h1><p>Count people without waking or photographing anyone. Do not write names.</p>
    <form data-form="spot"><label>Nearest area<select name="near">${options(state.areas.map(a => [a.drop_id, a.name]))}</select></label>
      <label>Kind of place<select name="type"><option value="street">People sleep here most nights</option><option value="transit">Station or bus stand, people move on</option></select></label>
      <label>Where exactly<input name="place" minlength="5" maxlength="200" placeholder="Under the flyover, east side" required></label>${people()}${num("covered", "Already have a blanket", 0)}
      <label>Cover<select name="condition">${cover(["roofed", "open"])}</select></label><button class="main">Add this place</button><button type="button" class="quiet" data-do="spot-off">Go back</button></form>`;
}

function currentRun(r, now) {
  if (r.status === "SENDING") return h`<h1>${n(r.total, "item")} for ${r.drop_name}</h1><div class="offer first"><h3>Saved on this phone</h3><p>It will be sent by itself when you have signal. You do not need to do it again.</p><p>If you have anything left over, bring it back to ${r.hub_name} hub.</p></div>`;
  const at = { CLAIMED: 0, PICKED_UP: 1, DELIVERED: 2 }[r.status], indoors = ["shelter", "home"].includes(r.drop_type), left = minsLeft(r.expires_at, now);
  return h`<h1>${n(r.total, "item")} for ${r.drop_name}</h1>
    <ol class="steps">${["Collect", "Deliver", "Return spares"].map((t, i) => h`<li class="${i < at ? "done" : i === at ? "on" : ""}">${t}</li>`)}</ol>
    ${at === 0 ? h`<div class="offer"><h3>Go to ${r.hub_name} hub</h3><ul class="plain">${r.lines.map(x => h`<li>${lineText(x)}</li>`)}</ul><p>The hub counts these out and confirms on their screen.</p><p><b>${n(left, "minute")} left.</b> After that someone else can claim them.</p></div>
        <div class="offer"><h3>Then take them to</h3><p class="place">${r.place}</p><p class="small">Only you can see this place. Please do not share it.</p></div><button class="quiet wide" data-do="cancel" data-run="${r.run_id}">Cancel this run</button>`
    : at === 1 ? h`${now - r.picked_up_at > (r.allow - 30) * 60 || r.let_go ? h`<div class="offer first" role="status"><h3>Did you deliver these?</h3><p>You collected them ${ago(now - r.picked_up_at)}. ${r.let_go ? "Other volunteers can now go to this place, so please tell us." : "Please tell us, so people are not left waiting."}</p>
        <div class="row"><button class="main" data-do="jump" data-to="#record">Yes, record it</button><button class="quiet" data-do="jump" data-to="#could-not">No, I couldn't</button></div></div>` : ""}<div class="offer"><h3>Take them to</h3><p class="place">${r.place}</p>${!indoors && h`<p>One blanket per person, handed over directly. Let people sleep, and do not take photos.</p><p>If someone would like a bed tonight, use <b>Find a bed</b>. It is their choice.</p>`}</div>
        <div class="offer" id="record"><h3>Record the delivery</h3><form data-form="deliver" data-run="${r.run_id}" data-lines="${r.lines.length}">
        ${r.lines.map((x, i) => h`<div class="row">${num(`g${i}`, `${ITEMS[x.item]}, delivered`, x.qty, `max="${x.qty}"`)}${num(`l${i}`, "Lost or damaged", 0, `max="${x.qty}"`)}</div>`)}
        ${indoors ? h`<label>Building, as you saw it<select name="condition">${options(["heated", "sound", "damaged"].map(k => [k, CONDITIONS[k]]), r.condition)}</select></label>`
          : h`<p>How many people are here now? Last count: ${r.people.children} under 18, ${r.people.adults} adults, ${r.people.seniors} seniors.</p>${people()}${num("covered", "Had a blanket before you came", 0)}<label>Cover<select name="condition">${options(["roofed", "open"].map(k => [k, CONDITIONS[k]]), r.condition)}</select></label>`}
        <button class="main">Record delivery</button></form></div>
        <details class="offer" id="could-not"><summary>I couldn't deliver, bringing everything back</summary><form data-form="could-not" data-run="${r.run_id}"><label>What happened<select name="why">${options(Object.entries({ nobody_there: "Nobody was there", closed: "Closed, or I could not reach it", unsafe: "It did not feel safe", own_reason: "I could not go" }))}</select></label>
        <p class="small">That's all right. Someone else can go now. Bring all ${r.total} to ${r.hub_name} hub.</p><button>Bring everything back</button></form></details>`
    : h`<div class="offer"><h3>Bring ${n(r.to_return, "item")} back to ${r.hub_name} hub</h3><p>Your run closes when the hub counts them in.</p></div>`}`;
}

const MOVE = { REQUESTED: "Waiting for the shelter to answer", ACCEPTED: "Yes, they are expected", DECLINED: "The shelter said no. Look for another.", EXPIRED: "No answer, so the beds were released", ARRIVED: "Arrived", NO_SHOW: "Did not arrive", CANCELLED: "Cancelled" };
function bed() {
  const { data, ui } = state;
  if (!state.areas) return loading;
  return h`<h1>Find a bed for someone</h1>${data.moves.length ? h`<ul class="stack">${data.moves.map(m => h`<li class="offer"><h3>${n(m.size, "person", "people")} to ${m.to_name}</h3><p>${MOVE[m.status]}</p>${m.place && h`<p class="place">${m.place}</p>`}
      ${["REQUESTED", "ACCEPTED"].includes(m.status) ? h`<button class="quiet" data-do="move-cancel" data-id="${m.move_id}">Cancel</button>` : ""}
      ${["ACCEPTED", "NO_SHOW"].includes(m.status) && !m.turned_away ? h`<button class="quiet" data-do="turned-away" data-id="${m.move_id}">We were told there was no bed</button>` : ""}</li>`)}</ul>` : ""}
    <section class="offer"><form data-form="beds"><label>Where they are now<select name="near">${options(state.areas.map(a => [a.drop_id, a.name]), ui.party?.near)}</select></label>${partyFields(ui.party)}
      ${tick("near_hospital", "Must stay near here, for a hospital", ui.party?.near_hospital)}${tick("agreed", "I asked, and they would like a bed", ui.party?.agreed, "required")}<button class="main">Find a bed</button></form></section>
    ${bedList()}${ui.beds?.beds.length ? h`<section class="offer"><h3>They said no to a shelter?</h3><p class="small">That is their choice. The reason helps shelters improve.</p><form data-form="said-no"><label>Shelter<select name="shelter">${options(ui.beds.beds.map(b => [b.drop_id, b.name]))}</select></label><label>Why<select name="why">${options(Object.entries(SAID_NO))}</select></label><button class="quiet">Save the reason</button></form></section>` : ""}`;
}

function pickups() {
  const { open, mine } = state.data.pickups, what = p => h`<p class="small"><b>${items(p.items)}</b>${p.used ? ". Used, so they will be washed" : ""}</p>`;
  return h`<h1>Collect donations</h1><p>People and shelters book a time. You bring what they give to the hub.</p>
    ${mine.length ? h`<section><h2>Yours</h2><ul class="stack">${mine.map(p => h`<li class="offer first"><h3>${when(p)}</h3><p class="place">${p.place}</p><p>Ask for ${p.name}${p.phone && h`, <a href="tel:${p.phone.replace(/[^\d+]/g, "")}">${p.phone}</a>`}. Tell them the reference <b>${p.ref}</b>.</p>${what(p)}
      <p>Then take everything to ${p.hub} hub. They count it in, and you are done.</p><p class="small">Only you and the hub can see this address. Please do not share it.</p><button class="quiet" data-do="pickup-back" data-id="${p.pickup_id}">I cannot do this one</button></li>`)}</ul></section>` : ""}
    <section><h2>Waiting for someone</h2>${open.length ? h`<ul class="stack">${open.map(p => h`<li class="offer"><div class="top"><div><h3>${when(p)}</h3><p>${p.kind === "shelter" ? "A shelter" : "A donor"} near ${p.hub} hub</p></div><div class="big num">${giftLine(p).split(" ")[0]}<small>items</small></div></div>${what(p)}<button data-do="pickup-take" data-id="${p.pickup_id}">I will collect this</button></li>`)}</ul>` : h`<p>Nothing is waiting right now.</p>`}</section>`;
}

function checks() {
  const list = state.data.checks;
  return h`<h1>Safety checks</h1><p>Sometimes a person does not arrive, or stops coming. You can help by asking around. It is always optional.</p>
    ${list.length ? h`<ul class="stack">${list.map(c => h`<li class="offer"><h3>${c.status === "ASKED" ? "A check is needed" : c.status === "ACCEPTED" ? `Go to ${c.hub} hub` : "Ask around, gently"}</h3>
      ${c.status === "ASKED" ? h`<p>Visit ${c.hub} hub with your ID. They will tell you what you need in person.</p><button data-do="check-accept" data-id="${c.check_id}">I can help</button>`
      : c.status === "ACCEPTED" ? h`<p>Bring your ID. Nothing about the person is shown in this app.</p><button class="quiet" data-do="check-back" data-id="${c.check_id}">I cannot do this one</button>`
      : h`<p>Ask only if they are okay. Do not say where they stayed. If anything feels like trafficking or violence, leave and call 112.</p><form data-form="report" data-id="${c.check_id}"><label>What you found<select name="outcome">${options(Object.entries(OUTCOME))}</select></label><button class="main">Tell the hub</button></form><button class="quiet" data-do="check-back" data-id="${c.check_id}">I cannot do this one</button>`}</li>`)}</ul>` : h`<p><b>Nothing is needed right now.</b></p>`}`;
}
