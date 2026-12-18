// The volunteer's pages.
import { h, n, ago, sum, minsLeft, state, ITEMS, CONDITIONS, items, lineText, options, num, tick } from "./core.js";
import { tabs, OUTCOME, SAID_NO } from "./staff.js";
import { bedList, partyFields } from "./shelter.js";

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
  const top = tabs([["runs", "Runs"], ["bed", "Find a bed"], ["checks", `Safety checks${data.checks.length ? ` (${data.checks.length})` : ""}`]], tab);
  return h`${top}<div class="phone">${tab === "bed" ? bed() : tab === "checks" ? checks() : data.run ? currentRun(data.run, data.now) : ui.spot ? newSpot() : runs()}${danger}</div>`;
}

function runs() {
  const { data, ui } = state, here = data.offers.filter(o => ui.zone === "all" || o.hub_id === ui.zone);
  const small = ui.vehicle === "tempo" ? [] : here.filter(o => o.total === o.need && o.need <= data.vehicles[ui.vehicle]).sort((a, b) => b.urgency - a.urgency || b.need - a.need || (a.drop_id < b.drop_id ? -1 : 1)).slice(0, 5);
  const big = here.filter(o => !small.includes(o)).slice(0, 8);
  return h`<h1>Where you are needed</h1>
    ${ui.next && h`<div class="next"><div><h3>${ui.next.message}</h3><p class="soft">Nothing was taken from stock for you.</p></div>${ui.next.offer ? h`<p>Next best: <b>${ui.next.offer.name}</b>. ${ui.next.offer.reason}.</p>
      <button data-do="claim-next">Claim ${sum(load(ui.next.offer.lines, data.vehicles[ui.vehicle]), x => x.qty)} items for ${ui.next.offer.name}</button>` : ""}<button class="quiet" data-do="next-off">See all runs</button></div>`}
    <div class="row wide"><label>Collect from<select data-change="zone"><option value="all">Any hub</option>${options(data.hubs.map(x => [x.hub_id, x.name]), ui.zone)}</select></label>
      <label>Travelling by<select data-change="vehicle">${options(Object.entries(VEHICLE), ui.vehicle)}</select></label></div>
    ${small.length ? h`<section><h2>Small places</h2><p class="small">One trip brings everything these places need, so the first to claim gets it.</p><ul class="stack">${small.map((o, i) => offerCard(o, i === 0))}</ul></section>` : ""}
    ${big.length ? h`<section><h2>Biggest need</h2><p class="small">Several volunteers can help here.</p><ul class="stack">${big.map((o, i) => offerCard(o, !small.length && i === 0))}</ul></section>` : ""}
    ${here.length ? "" : h`<p>No runs from this hub right now. Try any hub, or check back when more stock arrives.</p>`}
    <button class="quiet wide" data-do="spot-on">Add a place you found</button>`;
}

function newSpot() {
  return h`<h1>Add a place you found</h1><p>Count people without waking or photographing anyone. Do not write names.</p>
    <form data-form="spot"><label>Nearest area<select name="near">${options(state.data.areas.map(a => [a.drop_id, a.name]))}</select></label>
      <label>Kind of place<select name="type"><option value="street">People sleep here most nights</option><option value="transit">Station or bus stand, people move on</option></select></label>
      <label>Where exactly<input name="place" minlength="5" maxlength="200" placeholder="Under the flyover, east side" required></label>${people()}${num("covered", "Already have a blanket", 0)}
      <label>Cover<select name="condition">${cover(["roofed", "open"])}</select></label><button class="main">Add this place</button><button type="button" class="quiet" data-do="spot-off">Go back</button></form>`;
}

function currentRun(r, now) {
  const at = { CLAIMED: 0, PICKED_UP: 1, DELIVERED: 2 }[r.status], indoors = ["shelter", "home"].includes(r.drop_type), left = minsLeft(r.expires_at, now);
  return h`<h1>${n(r.total, "item")} for ${r.drop_name}</h1>
    <ol class="steps">${["Collect", "Deliver", "Return spares"].map((t, i) => h`<li class="${i < at ? "done" : i === at ? "on" : ""}">${t}</li>`)}</ol>
    ${at === 0 ? h`<div class="offer"><h3>Go to ${r.hub_name} hub</h3><ul class="plain">${r.lines.map(x => h`<li>${lineText(x)}</li>`)}</ul><p>The hub counts these out and confirms on their screen.</p><p><b>${n(left, "minute")} left.</b> After that someone else can claim them.</p></div>
        <div class="offer"><h3>Then take them to</h3><p class="place">${r.place}</p><p class="small">Only you can see this place. Please do not share it.</p></div><button class="quiet wide" data-do="cancel" data-run="${r.run_id}">Cancel this run</button>`
    : at === 1 ? h`${now - r.picked_up_at > 3600 || r.let_go ? h`<div class="offer first" role="status"><h3>Did you deliver these?</h3><p>You collected them ${ago(now - r.picked_up_at)}. ${r.let_go ? "Other volunteers can now go to this place, so please tell us." : "Please tell us, so people are not left waiting."}</p>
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
  return h`<h1>Find a bed for someone</h1>${data.moves.length ? h`<ul class="stack">${data.moves.map(m => h`<li class="offer"><h3>${n(m.size, "person", "people")} to ${m.to_name}</h3><p>${MOVE[m.status]}</p>${m.place && h`<p class="place">${m.place}</p>`}
      ${["REQUESTED", "ACCEPTED"].includes(m.status) ? h`<button class="quiet" data-do="move-cancel" data-id="${m.move_id}">Cancel</button>` : ""}
      ${["ACCEPTED", "NO_SHOW"].includes(m.status) && !m.turned_away ? h`<button class="quiet" data-do="turned-away" data-id="${m.move_id}">We were told there was no bed</button>` : ""}</li>`)}</ul>` : ""}
    <section class="offer"><form data-form="beds"><label>Where they are now<select name="near">${options(data.areas.map(a => [a.drop_id, a.name]), ui.party?.near)}</select></label>${partyFields(ui.party)}
      ${tick("near_hospital", "Must stay near here, for a hospital", ui.party?.near_hospital)}${tick("agreed", "I asked, and they would like a bed", ui.party?.agreed, "required")}<button class="main">Find a bed</button></form></section>
    ${bedList()}${ui.beds?.beds.length ? h`<section class="offer"><h3>They said no to a shelter?</h3><p class="small">That is their choice. The reason helps shelters improve.</p><form data-form="said-no"><label>Shelter<select name="shelter">${options(ui.beds.beds.map(b => [b.drop_id, b.name]))}</select></label><label>Why<select name="why">${options(Object.entries(SAID_NO))}</select></label><button class="quiet">Save the reason</button></form></section>` : ""}`;
}

function checks() {
  const list = state.data.checks;
  return h`<h1>Safety checks</h1><p>Sometimes a person does not arrive, or stops coming. You can help by asking around. It is always optional.</p>
    ${list.length ? h`<ul class="stack">${list.map(c => h`<li class="offer"><h3>${c.status === "ASKED" ? "A check is needed" : c.status === "ACCEPTED" ? `Go to ${c.hub} hub` : "Ask around, gently"}</h3>
      ${c.status === "ASKED" ? h`<p>Visit ${c.hub} hub with your ID. They will tell you what you need in person.</p><button data-do="check-accept" data-id="${c.check_id}">I can help</button>`
      : c.status === "ACCEPTED" ? h`<p>Bring your ID. Nothing about the person is shown in this app.</p><button class="quiet" data-do="check-back" data-id="${c.check_id}">I cannot do this one</button>`
      : h`<p>Ask only if they are okay. Do not say where they stayed. If anything feels like trafficking or violence, leave and call 112.</p><form data-form="report" data-id="${c.check_id}"><label>What you found<select name="outcome">${options(Object.entries(OUTCOME))}</select></label><button class="main">Tell the hub</button></form><button class="quiet" data-do="check-back" data-id="${c.check_id}">I cannot do this one</button>`}</li>`)}</ul>` : h`<p><b>Nothing is needed right now.</b></p>`}`;
}
