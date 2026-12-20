// Admin, hub and safety pages.
import { h, n, ago, minsLeft, sum, state, ITEMS, CONDITIONS, items, options, num, tick, on } from "./core.js";
import { when } from "./public.js";
import { hubMap, hubStock, stockBoard, fill } from "./map.js";

const WHAT = { DONATED: "Came in", GIVEN_BACK: "Given back by a shelter", RESERVED: "Claimed", RELEASED: "Released", PICKED_UP: "Handed over", DELIVERED: "Delivered", NOT_DELIVERED: "Could not deliver", LOST: "Lost or damaged", RETURNED: "Returned",
  MISSING: "Missing", RECEIVED: "Shelter counted", ADJUSTED: "Corrected", WASHED: "Washed", WORN_OUT: "Worn out", MOVED_OUT: "Sent to another hub", MOVED_IN: "Arrived from a hub" };
export const REASON = { no_show: "Did not arrive at the next shelter", medicine: "Takes medicine daily and has not been seen", not_seen: "Not seen for over 3 days",
  missed_visit: "A regular who has not come back", worried: "Staff are worried" };
export const OUTCOME = { safe: "Found, and safe", moved_on: "Has moved on", not_found: "Could not find them", worried: "Worried about them" };
const NO = { theft: "Afraid of theft", dirty: "Dirty bedding or bedbugs", belongings: "Nowhere for their cart or things", too_far: "Too far away", split_family: "Family would be split", unsafe: "Does not feel safe", other: "Another reason" };
export const SAID_NO = NO;

const emptiest = hubs => hubs.reduce((a, b) => fill(b).full < fill(a).full ? b : a).hub_id;

const num2 = x => x.toLocaleString("en-IN");
function chart(title, rows, note) {                          // label, value: plain bars, longest is full width
  const top = Math.max(...rows.map(r => r[1]), 1);
  return h`<div><h3>${title}</h3><ul class="bars">${rows.map(([t, v]) => h`<li><span>${t}</span><i style="width:${(100 * v / top).toFixed(1)}%"></i><b class="num">${num2(v)}</b></li>`)}</ul>${note && h`<p class="small soft">${note}</p>`}</div>`;
}
function crowd(p) {
  if (!p.cards) return "";
  const part = (x, all) => `${Math.round(100 * x / all)}%`, tonight = p.here + p.here_children, year = p.cards + p.children;
  return h`<section class="block"><h2>Who is being sheltered</h2><p class="small soft">A simulation. These people are made up, so nothing here is a claim about who has been helped.</p>
    <div class="scroll"><table class="groups"><tr><th></th><th class="n">People</th><th class="n">Children</th><th class="n">Men, of the adults</th></tr>
      <tr><td>In a shelter tonight, with a card</td><td class="n">${num2(tonight)}</td><td class="n">${num2(p.here_children)} (${part(p.here_children, tonight)})</td><td class="n">${part(p.men, p.here)}</td></tr>
      <tr><td>Anyone with a card in the past year</td><td class="n">${num2(year)}</td><td class="n">${num2(p.children)} (${part(p.children, year)})</td><td class="n">${part(p.year_men, p.cards)}</td></tr></table></div>
    <p class="small soft">Tonight has fewer women and children because most shelter beds are for men only. The charts below are for tonight, apart from moves.</p>
    <p>${n(p.families, "family", "families")} with two or more adults here. ${p.families_apart ? h`<b>${p.families_apart}</b> of them are split between shelters tonight.` : ""}</p>
    <div class="charts">${chart("Adults, by age", [["18 to 24", p.ages[0]], ["25 to 34", p.ages[1]], ["35 to 44", p.ages[2]], ["45 to 59", p.ages[3]], ["60 and over", p.ages[4]]], `${num2(p.men)} men, ${num2(p.women)} women`)}
      ${chart("Children, by age", [["Under 5", p.child_ages[0]], ["5 to 12", p.child_ages[1]], ["13 to 17", p.child_ages[2]]], `With ${n(p.with_children, "parent")}`)}
      ${chart("How long they have stayed", p.stay_names.map((t, i) => [t, p.stays[i]]))}
      ${p.flows.length ? chart("Moves between areas, past month", p.flows.slice(0, 6).map(f => [`${f.from} to ${f.to}`, f.people]), `${num2(p.moved_month)} people moved area. Groups under 10 are left out.`) : ""}</div>
    <p class="small soft">Totals only, worked out once an hour. No one can be looked up from here.</p></section>`;
}

function ahead(d, name) {
  const soon = d.ahead.map(a => ({ ...a, sum: a.nights.reduce((x, y) => x + y, 0) })).sort((a, b) => a.ready / (a.sum || 1) - b.ready / (b.sum || 1));
  if (!soon.length) return "";
  const lasts = a => { let left = a.ready; for (const [i, q] of a.nights.entries()) { left -= q; if (left < 0) return i ? `Runs out on night ${i + 1}` : "Runs out tonight"; } return "Enough for 3 nights"; };
  const ours = sum(soon, a => a.off_by[0]) / soon.length, plain = sum(soon, a => a.off_by[1]) / soon.length;
  return h`<section class="block"><h2>The next 3 nights</h2><p>Blankets each hub is likely to hand over, from its last two weeks. ${d.ahead.length && ours ? h`Over the past week this was off by ${ours.toFixed(1)} blankets a night for each hub. Guessing the same as the day before would have been off by ${plain.toFixed(1)}.` : ""}</p>
    <div class="scroll"><table><tr><th>Hub, soonest to run out first</th><th>Last 14 days</th><th class="n">Likely, night by night</th><th class="n">Ready now</th><th>What that means</th></tr>
    ${soon.map(a => { const top = Math.max(...a.past, 1), word = lasts(a); return h`<tr><td>${name[a.hub_id]}</td><td><span class="spark" role="img" aria-label="${a.past.join(", ")}">${a.past.map(q => h`<i style="height:${Math.max(6, 100 * q / top).toFixed(0)}%"></i>`)}</span></td><td class="n">${a.nights.join(", ")}</td><td class="n">${a.ready}</td><td>${word === "Enough for 3 nights" ? word : h`<b class="err">${word}</b>`}</td></tr>`; })}</table></div>
    <p class="small soft">In this demo the past weeks are made up. A hub that ran out hands over less than people needed, so treat these as the least you will need.</p></section>`;
}

export function admin() {
  const d = state.data, { ui } = state, now = d.now;
  ui.hub ||= emptiest(d.hubs);
  const hub = d.hubs.find(x => x.hub_id === ui.hub), name = Object.fromEntries(d.hubs.map(x => [x.hub_id, x.name]));
  const places = ui.places?.hub === ui.hub ? ui.places.list : null, no = Object.entries(d.said_no).sort((a, b) => b[1] - a[1]);
  return h`<h1>Tonight in Delhi</h1>
  <p>${sum(d.hubs, x => x.uncovered).toLocaleString("en-IN")} people without a blanket. ${sum(d.hubs, x => x.items.blanket.ready).toLocaleString("en-IN")} blankets ready at 12 hubs, ${sum(d.hubs, x => x.coming)} on the way to people.</p>
  <div class="desk"><div>${hubMap(d.hubs, ui.hub)}</div><div class="panel">${hubStock(hub)}<p class="small" style="margin-top:14px">${hub.people} people in ${hub.places} places, ${hub.uncovered} without a blanket.</p></div></div>
  <section class="block"><h2>What every hub has</h2>${stockBoard(d.hubs, ui.hub)}</section>
  <div class="two"><section class="block"><h2>Waiting for your decision</h2>${d.suggestions.length ? h`<ul class="cards">${d.suggestions.slice(0, 4).map(s => h`<li><b>${s.title}</b><p class="small">${items(s.items)}</p><p class="small soft">${s.reason}</p>
      <button data-do="approve" data-id="${s.id}">Send a tempo</button></li>`)}</ul>${d.suggestions.length > 4 && h`<p class="small soft">${d.suggestions.length - 4} more will show as you work through these.</p>`}` : h`<p>No moves to approve. No hub has enough to spare for another.</p>`}
    ${d.transfers.length ? h`<h3 style="margin-top:20px">On the road between hubs</h3><ul>${d.transfers.map(t => h`<li>${t.total} items, ${t.from_name} to ${t.to_name}, left ${ago(now - t.started_at)}</li>`)}</ul>` : ""}</section>
  <section class="block"><h2>Needs a look</h2>${d.flags.length ? h`<ul class="cards">${d.flags.slice(0, 8).map(f => h`<li class="flag ${f.level}"><b>${f.title}</b><p class="small">${f.detail}</p></li>`)}</ul>` : h`<p>Every item is accounted for.</p>`}</section></div>
  <section class="block"><h2>Places around ${hub.name}</h2>${places ? h`<div class="scroll"><table><tr><th>Place, most urgent first</th><th class="n">People</th><th class="n">No blanket</th><th class="n">On the way</th><th class="n">Need clothes</th><th>Conditions</th><th>Counted</th></tr>
    ${places.slice(0, ui.allPlaces ? 999 : 10).map(p => h`<tr><td>${p.name}</td><td class="n">${p.people}</td><td class="n"><b>${p.blankets}</b></td><td class="n">${p.coming}</td><td class="n">${p.clothes}</td><td>${CONDITIONS[p.condition]}${!p.verified && " (not checked)"}</td><td>${ago(now - p.last_checked)}${p.stale && ", recount"}</td></tr>`)}</table></div>
    ${places.length > 10 ? h`<button class="quiet" data-do="all-places" style="margin-top:12px">${ui.allPlaces ? "Show fewer" : `Show all ${places.length}`}</button>` : ""}` : h`<p>Loading</p>`}</section>
  ${ahead(d, name)}
  <section class="block"><h2>End of winter</h2><p>${d.season ? "Shelters are being asked what they can give back. Volunteers collect it, and hubs wash it for next year." : "When the cold is over, ask every shelter what nobody needs any more, so it can be washed and kept for next year."}</p><button class="quiet" style="margin-top:12px" data-do="season">${d.season ? "Stop asking" : "Ask shelters to give back spares"}</button></section>
  ${crowd(d.people)}
  <div class="two"><section class="block"><h2>Beds</h2><p><b>${d.beds.free}</b> beds reported free across ${d.beds.shelters} shelters. ${d.beds.unsure ? h`<b>${d.beds.unsure}</b> shelters have not confirmed their count today, so call them first.` : "Every shelter has confirmed today."}</p>
      <p>${n(d.beds.moving, "group")} moving now, ${n(d.beds.arrived, "person", "people")} arrived.</p>${no.length ? h`<h3 style="margin-top:14px">Why people said no to a shelter</h3><ul>${no.map(([k, q]) => h`<li>${NO[k]}: ${q}</li>`)}</ul>` : ""}</section>
    <section class="block"><h2>Safety checks</h2><p><b>${d.checks.open}</b> open, <b>${d.checks.safe}</b> ended with the person safe, <b>${d.checks.police}</b> reported to the police.</p>
      <p class="small soft">Names are never shown to admins.</p>${d.access.length ? h`<details><summary>Who opened which card</summary><ul>${d.access.map(a => h`<li class="small">${a.actor.replace("demo-", "")} opened ${a.person_id}, ${a.why}, ${ago(now - a.at)}</li>`)}</ul></details>` : ""}</section></div>
  <section class="block"><h2>Runs in progress</h2>${d.runs.length ? h`<div class="scroll"><table><tr><th>Volunteer</th><th>From</th><th>To</th><th class="n">Items</th><th>Status</th></tr>
    ${d.runs.map(r => h`<tr><td>${r.volunteer_name}, by ${r.vehicle}</td><td>${r.hub_name}</td><td>${r.drop_name}${r.trip_id ? ` (stop ${r.stop} of ${r.stops})` : ""}</td><td class="n">${r.total}</td><td>${r.status === "CLAIMED" ? `Claimed, ${minsLeft(r.expires_at, now)} min left to collect`
      : r.let_go ? h`Overdue, collected ${ago(now - r.picked_up_at)} <button class="link" data-do="write-off" data-run="${r.run_id}">Write off ${r.total} items</button>` : r.status === "PICKED_UP" ? `Collected ${ago(now - r.picked_up_at)}` : r.to_return && !("returned" in r) ? h`${r.undelivered ? "Not delivered, " : ""}${r.to_return} due back at the hub <button class="link" data-do="write-off" data-run="${r.run_id}">Write off</button>` : "Waiting for the shelter's count"}</td></tr>`)}</table></div>` : h`<p>No one is out right now.</p>`}</section>
  <section class="block"><h2>Ledger</h2><p class="soft">Lines are only ever added, including corrections.</p><div class="scroll"><table><tr><th>When</th><th>What</th><th>Items</th><th>Hub</th><th>By</th><th>Note</th></tr>
    ${d.ledger.slice(0, 12).map(e => h`<tr><td>${ago(now - e.at)}</td><td>${WHAT[e.kind]}</td><td>${items(e.items)}</td><td>${name[e.hub_id]}</td><td>${e.actor.replace("demo-", "")}</td><td>${e.note}</td></tr>`)}</table></div>
    <details><summary>Correct a stock count</summary><form data-form="adjust" style="max-width:460px"><label>Hub<select name="hub_id">${options(d.hubs.map(x => [x.hub_id, x.name]), ui.hub)}</select></label><label>Item<select name="item">${options(Object.entries(ITEMS))}</select></label>
      <label>Change (use a minus sign to remove)<input name="change" type="number" step="1" required></label><label>Why<input name="why" minlength="5" maxlength="200" required></label><button>Add correction</button></form></details></section>`;
}

const tabs = (list, at) => h`<nav class="tabs">${list.map(([k, t]) => h`<button data-do="tab" data-tab="${k}" aria-current="${k === at ? "page" : "false"}">${t}</button>`)}</nav>`;
export { tabs };

const perLine = (lines, prefix, label, value, max) => lines.map((x, i) => num(`${prefix}${i}`, `${ITEMS[x.item]}${label}`, value(x), `max="${max(x)}"`));

function bags(pickups, now) {                              // a trip: one bag for each stop
  const trips = {};
  for (const r of pickups) if (r.trip_id) (trips[r.trip_id] ||= []).push(r);
  return Object.values(trips).map(stops => { stops.sort((a, b) => a.stop - b.stop); const r = stops[0];
    return h`<li class="offer"><div><h3>${r.volunteer_name}, ${n(stops.length, "stop")}</h3><p>By ${r.vehicle}. ${n(minsLeft(r.expires_at, now), "minute")} left. Pack one bag for each stop and write its number on it.</p></div>
      <ol class="stops">${stops.map(s => h`<li data-n="${s.stop}"><div><b>${s.drop_name}</b><p class="small">${items(s.lines.reduce((b, x) => ({ ...b, [x.item]: (b[x.item] || 0) + x.qty }), {}))}</p></div><b class="num">${s.total}</b></li>`)}</ol>
      <button class="main" data-do="trip-handover" data-id="${r.trip_id}">All ${sum(stops, s => s.total)} counted, hand over</button>
      <details><summary>A bag is short</summary><p class="small">Hand the stops over one by one, with what you really have.</p>${stops.map(s => h`<form data-form="handover" data-run="${s.run_id}"><h3>Stop ${s.stop}, ${s.drop_name}</h3><div class="row">${perLine(s.lines, "q", "", y => y.qty, y => y.qty)}</div><button>Hand over stop ${s.stop}</button></form>`)}</details></li>`; });
}

export function hub() {
  const { hub: x, hubs, pickups, out, returns, arriving, sending, coming_in, now } = state.data, { ui } = state, tab = ui.tab || "counter";
  const top = tabs([["counter", "Counter"], ["map", "Map of hubs"]], tab);
  if (tab === "map") {
    ui.hub ||= x.hub_id;
    return h`${top}<h1>What every hub has</h1><div class="desk"><div>${hubMap(hubs, ui.hub)}</div><div class="panel">${hubStock(hubs.find(y => y.hub_id === ui.hub))}</div></div><section class="block">${stockBoard(hubs, ui.hub)}</section>`;
  }
  const wash = Object.entries(x.items).filter(([, i]) => i.wash);
  return h`${top}<div class="phone"><h1>${x.name} hub</h1>
    <section><h2>Hand over</h2>${pickups.length ? h`<ul class="stack">${bags(pickups, now)}${pickups.filter(r => !r.trip_id).map(r => h`<li class="offer"><div><h3>${r.volunteer_name}</h3><p>For ${r.drop_name}, by ${r.vehicle}. ${n(minsLeft(r.expires_at, now), "minute")} left.</p></div>
      <form data-form="handover" data-run="${r.run_id}"><div class="row">${perLine(r.lines, "q", "", y => y.qty, y => y.qty)}</div><button class="main">Confirm handover</button></form></li>`)}</ul>` : h`<p>No one is waiting. Claims for this hub appear here.</p>`}</section>
    ${returns.length ? h`<section><h2>Count back in</h2><ul class="stack">${returns.map(r => h`<li class="offer"><div><h3>${r.volunteer_name}</h3><p>${n(r.to_return, "item")} due back from ${r.drop_name}. Anything used goes to washing, not back on the shelf.</p></div>
      <form data-form="return" data-run="${r.run_id}" data-lines="${r.lines.length}">${r.lines.map((y, i) => y.back ? h`<div class="row">${num(`c${i}`, `${ITEMS[y.item]}, unused`, y.back, `max="${y.back}"`)}${num(`w${i}`, "Used or dirty", 0, `max="${y.back}"`)}</div>` : h`<input type="hidden" name="c${i}" value="0" data-n><input type="hidden" name="w${i}" value="0" data-n>`)}<button class="main">Confirm return</button></form></li>`)}</ul></section>` : ""}
    ${arriving.length ? h`<section><h2>Arriving from other hubs</h2><ul class="stack">${arriving.map(t => h`<li class="offer"><div><h3>From ${t.from_name}</h3><p>${t.total} items were sent ${ago(now - t.started_at)}. Count them yourself.</p></div>
      <form data-form="transfer" data-run="${t.run_id}"><div class="row">${Object.entries(t.items).map(([i, q]) => num(i, ITEMS[i], "", `max="${q}"`))}</div><button class="main">Confirm count</button></form></li>`)}</ul></section>` : ""}
    ${coming_in.length ? h`<section><h2>Booked to come in</h2><p class="small">Count what really arrives. Names and numbers are wiped when you do.</p><ul class="stack">${coming_in.map(p => h`<li class="offer ${p.status === "MISSED" && "first"}"><div><h3>${p.name}, ${when(p)}</h3><p>${items(p.items)}. Reference ${p.ref}${p.phone && h`, <a href="tel:${p.phone.replace(/[^\d+]/g, "")}">${p.phone}</a>`}.</p>
      <p>${{ OPEN: "Waiting for a volunteer to collect it.", TAKEN: `${p.volunteer_name} is collecting it.`, COMING: "They will bring it here themselves.", MISSED: "Nobody came. Call them and agree a new day." }[p.status]}</p></div>
      ${p.status === "MISSED" ? h`<div class="row"><button class="main" data-do="pickup-again" data-id="${p.pickup_id}">Plan it again, next day</button></div>` : ""}
      <details><summary>It is here, count it in</summary><form data-form="count-in" data-id="${p.pickup_id}"><div class="row">${Object.entries(ITEMS).map(([i, s]) => num(`i:${i}`, s, p.items[i] || 0, 'max="1000"'))}</div><button class="main">${p.used ? "Count in, send to washing" : "Count in, put on the shelf"}</button></form></details>
      <button class="link" data-do="pickup-cancel" data-id="${p.pickup_id}">Cancel this booking</button></li>`)}</ul></section>` : ""}
    <section class="offer"><h2>Something came in</h2><form data-form="take-in"><label>Item<select name="item">${options(Object.entries(ITEMS))}</select></label>${num("qty", "How many", "", 'max="2000"')}
      <label>Condition<select name="used"><option value="no">New or freshly washed</option><option value="yes">Used, needs washing</option></select></label><button>Add to the hub</button></form></section>
    <section class="offer"><h2>Washing</h2>${wash.length ? h`<p>Nothing here can be given out until it is clean.</p><form data-form="washed"><label>Item<select name="item">${options(wash.map(([k, i]) => [k, `${ITEMS[k]} (${i.wash} waiting)`]))}</select></label>
      <div class="row">${num("clean", "Clean and ready")}${num("worn", "Too worn to reuse", 0)}</div><button>Back on the shelf</button></form>` : h`<p>Nothing is waiting to be washed.</p>`}</section>
    <section class="offer">${hubStock(x)}</section>
    ${out.length || sending.length ? h`<section><h2>Out now</h2><ul>${out.map(r => h`<li>${r.volunteer_name}: ${r.total} items for ${r.drop_name}</li>`)}${sending.map(t => h`<li>Tempo: ${t.total} items to ${t.to_name}</li>`)}</ul></section>` : ""}</div>`;
}

const STEP = { OPEN: "Shelters are calling each other", ASKED: "Waiting for a volunteer", ACCEPTED: "A volunteer is coming to you", BRIEFED: "A volunteer is looking", REPORTED: "The volunteer has reported back" };
export function safety() {
  const { hub: place, checks, closed, now } = state.data, { ui } = state;
  return h`<div class="phone"><h1>Safety checks, ${place}</h1>
    ${checks.length ? h`<ul class="stack">${checks.map(c => { const card = ui.card?.check_id === c.check_id && ui.card.card; return h`<li class="offer ${c.status === "REPORTED" && "first"}"><div><h3>${REASON[c.reason]}</h3><p>${STEP[c.status]}${c.volunteer_name && `: ${c.volunteer_name}`}. Opened ${ago(now - c.opened_at)}, last shelter ${c.shelter_name}.</p>${c.outcome && h`<p><b>${OUTCOME[c.outcome]}</b></p>`}</div>
      ${card ? h`<div class="card"><h3>${card.name || "No name given"}</h3><dl><dt>Looks like</dt><dd>${card.looks || "Not recorded"}</dd><dt>Usual place</dt><dd>${card.usual_spot || "Not recorded"}</dd><dt>Last seen</dt><dd>${ago(now - card.last_seen)}</dd>
        <dt>Age</dt><dd>${`About ${card.years}`}${card.child_ages.length ? `, with ${n(card.child_ages.length, "child", "children")} aged ${card.child_ages.join(", ")}` : ""}</dd><dt>Call</dt><dd>${card.contact ? `${card.contact.name}, ${card.contact.phone}. Ask only if they are okay. Do not say where they stayed.` : "No one it is safe to call"}</dd></dl>
        ${card.medicine && h`<p><b>Takes medicine every day.</b></p>`}${card.dont_look && h`<p class="err">They asked not to be looked for. Go on only if you believe they are in danger.</p>`}<p class="small">Tell the volunteer only what they need. Do not print, photograph or send this.</p><button class="quiet" data-do="card-off">Put the card away</button></div>`
        : h`<button class="quiet" data-do="check-card" data-id="${c.check_id}">Open the card (this is logged)</button>`}
      ${c.status === "OPEN" ? h`<form data-form="ask" data-id="${c.check_id}">${card && card.dont_look ? tick("in_danger", "I believe they are in danger") : ""}<button class="main">Calls did not help, ask a volunteer</button></form>` : ""}
      ${["ACCEPTED", "BRIEFED"].includes(c.status) ? h`<button class="quiet" data-do="reassign" data-id="${c.check_id}">Stop waiting, ask someone else</button>` : ""}
      ${c.status === "ACCEPTED" ? h`<form data-form="brief" data-id="${c.check_id}">${tick("id_seen", `I have looked at ${c.volunteer_name}'s ID`, false, "required")}<button class="main">I have told them what they need</button></form>` : ""}
      <details ${on(c.status === "REPORTED", "open")}><summary>Close this check</summary><form data-form="close-check" data-id="${c.check_id}"><label>How it ended<select name="outcome">${options(Object.entries(OUTCOME), c.outcome)}</select></label>${tick("police_told", "The police have been told (112)")}<button>Close the check</button></form></details></li>`; })}</ul>`
    : h`<p>No open checks. One opens by itself when someone does not arrive at their next shelter.</p>`}
    <section class="offer"><h2>If someone comes asking for a person</h2><p>Never say whether the person is known here, even to family or a registered volunteer. Take a written message and a number. If the person is found, they decide whether to reply.</p>
      <p><b>If you suspect trafficking or violence, call 112.</b> Do not send a volunteer.</p></section><p class="soft small">${n(closed, "check")} closed here.</p></div>`;
}
