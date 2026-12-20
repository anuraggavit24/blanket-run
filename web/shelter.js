// The shelter's pages, in English or Hindi.
import { h, ago as agoEn, minsLeft, state, tick, on, options, Raw } from "./core.js";
import { HI } from "./hindi.js";
import { SLOTS, days, when } from "./public.js";

export const t = s => state.ui.hindi && state.me?.role === "shelter" ? HI[s] || s : s;
const ago = secs => !state.ui.hindi || state.me?.role !== "shelter" ? agoEn(secs) : secs < 90 ? "अभी" : secs < 5400 ? `${Math.round(secs / 60)} मिनट पहले`
  : secs < 172800 ? `${Math.round(secs / 3600)} घंटे पहले` : `${Math.round(secs / 86400)} दिन पहले`;
const ITEM = { blanket: "Blankets", c02: "Age 0 to 2", c37: "Age 3 to 7", c813: "Age 8 to 13", as: "Adult small", am: "Adult medium", al: "Adult large" };
const NEED = { medicine_daily: "Medicine every day", doctor_due: "Doctor visit due", no_stairs: "Cannot climb stairs", wheelchair: "Uses a wheelchair", near_hospital: "Must stay near a hospital", health_worker: "Ask the health worker before moving" };
const WHY = { no_show: "Did not arrive at the next shelter", medicine: "Takes medicine daily and has not been seen", not_seen: "Not seen for over 3 days", missed_visit: "A regular who has not come back", worried: "Staff are worried" };
const KIND = { women: "Women only", family: "Families", men: "Men only", mixed: "Men and women" };
const MOVE = { REQUESTED: "Waiting for an answer", ACCEPTED: "Accepted, on the way", DECLINED: "Said no", EXPIRED: "No answer", ARRIVED: "Arrived", NO_SHOW: "Did not arrive", CANCELLED: "Cancelled" };
const FACTS = [["toilet", "Working toilet"], ["female_guard", "Female guard tonight"], ["womens_room", "Separate women's room"], ["lockers", "Lockers"], ["parking", "Room for a cart or rickshaw"]];
const num = (name, label, value = "", more = "", must = true) => h`<label>${t(label)}<input name="${name}" type="number" inputmode="numeric" min="0" value="${value}" ${new Raw(more)} ${on(must, "required")}></label>`;
const kids = p => p.child_ages?.length ? `${t("with children aged")} ${p.child_ages.join(", ")}` : "";
const needs = list => list.length ? h`<ul class="needs">${list.map(k => h`<li>${t(NEED[k])}</li>`)}</ul>` : "";
const ONE = { men: "man", women: "woman", children: "child" };
const party = m => [["men", m.men], ["women", m.women], ["children", m.children]].filter(([, q]) => q).map(([k, q]) => `${q} ${t(q === 1 ? ONE[k] : k)}`).join(", ");
const day = secs => new Date(secs * 1000).toLocaleDateString(state.ui.hindi ? "hi-IN" : "en-IN", { day: "numeric", month: "short", timeZone: "Asia/Kolkata" });

export const partyFields = p => h`<div class="row">${num("men", "Men", p?.men ?? 0)}${num("women", "Women", p?.women ?? 0)}${num("children", "Children", p?.children ?? 0)}</div>`;

export function bedList() {
  const found = state.ui.beds;
  if (!found) return "";
  return h`<section id="beds"><h2>${t("Beds that fit")}</h2>${found.beds.length ? h`<ul class="stack">${found.beds.map((b, i) => h`<li class="offer ${i === 0 && "first"}"><div class="top"><div><h3>${b.name}</h3><p class="small">${t(KIND[b.shelter_for])}${b.km !== null ? `. ${b.area}, ${b.km} ${t("km away")}` : `. ${b.area}`}</p></div><div class="big num">${b.free}<small>${t("free")}</small></div></div>
      ${b.women !== null && b.shelter_for !== "women" ? h`<p><b>${b.women}</b> ${t("women there tonight")}</p>` : ""}${b.stale && h`<p class="err">${t("Call first, not confirmed today")}</p>`}
      <ul class="needs">${[["heater", "Heater"], ...FACTS].filter(([k]) => b[k]).map(([, f]) => h`<li>${t(f)}</li>`)}</ul><button class="${i === 0 && "main"}" data-do="ask-beds" data-id="${b.drop_id}">${t("Ask for these beds")}</button></li>`)}</ul>`
    : h`<p>${t("No bed fits tonight. Keep them warm here and call the women's helpline on 181 or the emergency number 112 if they are not safe.")}</p>`}</section>`;
}

export function shelter() {
  const { data, ui } = state, tab = ui.tab || "tonight", tabs = [["tonight", "Tonight"], ["people", "People"], ["bed", "Find a bed"]];
  return h`<nav class="tabs" ${new Raw(ui.hindi ? 'lang="hi"' : "")}>${tabs.map(([k, s]) => h`<button data-do="tab" data-tab="${k}" aria-current="${k === tab ? "page" : "false"}">${t(s)}</button>`)}
      <button class="lang" data-do="lang" lang="${ui.hindi ? "en" : "hi"}">${ui.hindi ? "English" : "हिंदी"}</button></nav>
    <div class="phone" ${new Raw(ui.hindi ? 'lang="hi"' : "")}><h1>${data.shelter.name}</h1>${tab === "people" ? (ui.card ? cardForm(ui.card) : folk()) : tab === "bed" ? moving() : tonight()}</div>`;
}

function givingBack() {                                        // asked for at the end of winter, possible at any time
  const { season, giving, now } = state.data, p = giving[0];
  if (p && p.status !== "MISSED") return h`<section class="offer"><h2>${t("Give back what nobody needs")}</h2><p><b>${when(p)}</b>. ${p.ref}</p><p>${p.volunteer_name ? `${p.volunteer_name} ${t("is coming to collect")}` : t("Waiting for a volunteer")}</p></section>`;
  const form = h`${p ? h`<p class="err">${t("Nobody came. The hub will call you.")}</p>` : ""}<p class="small">${t("Never take a blanket someone is still using.")}</p><form data-form="give-back"><div class="row">${Object.entries(ITEM).map(([i, s]) => num(`i:${i}`, s, 0, 'max="500"'))}</div>
    <div class="row"><label>${t("Day")}<select name="day">${options(days(now, t, state.ui.hindi ? "hi-IN" : "en-IN"), "1")}</select></label><label>${t("Time")}<select name="slot">${options(SLOTS.map(([k, s]) => [k, t(s)]))}</select></label></div><button>${t("Book a pickup")}</button></form>`;
  return season ? h`<section class="offer first"><h2>${t("Anything you can give back?")}</h2><p>${t("Winter is ending. What nobody needs any more can be washed and kept for next year.")}</p>${form}</section>`
    : h`<details class="offer"><summary>${t("Give back what nobody needs")}</summary>${form}</details>`;
}

function tonight() {
  const { shelter: d, coming, to_confirm, moves_in, alerts, checks, now } = state.data, here = d.children + d.adults + d.seniors;
  return h`${alerts.length ? h`<section class="offer first"><h2>${t("Please look")}</h2><ul class="stack">${alerts.map(a => h`<li><b>${a.name || t("No name given")}</b><p>${t(WHY[a.why])}. ${t("Last seen")} ${ago(now - a.last_seen)}.</p>
      <div class="row"><button class="quiet" data-do="person" data-what="seen" data-id="${a.person_id}">${t("Seen, they are fine")}</button><button data-do="start-check" data-why="${a.why}" data-id="${a.person_id}">${t("Start a check")}</button></div></li>`)}</ul></section>` : ""}
    ${moves_in.map(m => h`<section class="offer first"><h2>${t(m.status === "REQUESTED" ? "Asking to come here" : "Expected here")}</h2><p class="place">${party(m)}</p><p>${t("from")} ${m.from_name}</p>${needs(m.needs)}
      ${m.status === "REQUESTED" ? h`<div class="row"><button class="main" data-do="answer" data-yes="1" data-id="${m.move_id}">${t("Yes, send them")}</button><button class="quiet" data-do="answer" data-id="${m.move_id}">${t("No, we cannot")}</button></div>`
      : h`<form data-form="arrived" data-id="${m.move_id}"><h3>${t("Who arrived?")}</h3>${m.names.map(p => tick(`p:${p.person_id}`, p.name || `${t("No name given")}, ${p.person_id}`))}
        ${["men", "women", "children"].some(k => m.extra[k]) ? h`<div class="row">${["men", "women", "children"].filter(k => m.extra[k]).map(k => num(k, k[0].toUpperCase() + k.slice(1), m.extra[k], `max="${m.extra[k]}"`))}</div>` : ""}${m.names.length ? h`<p class="small">${t("Anyone you do not tick gets a safety check.")}</p>` : ""}<button class="main">${t("Save who arrived")}</button></form>`}</section>`)}
    ${to_confirm.map(r => h`<section class="offer first"><h2>${t("Count what came")}: ${r.volunteer_name}</h2><p>${t("Count it yourself before you confirm.")}</p><form data-form="received" data-run="${r.run_id}" data-lines="${r.lines.length}"><div class="row">${r.lines.map((x, i) => num(`r${i}`, ITEM[x.item], ""))}</div><button class="main">${t("Confirm count")}</button></form></section>`)}
    <section class="offer"><h2>${t("Tonight's count")}</h2><div class="facts"><p><b>${here}</b>${t("people here")}</p><p><b>${d.beds_left}</b>${t("beds free")}</p><p><b>${d.need.blanket}</b>${t("without a blanket")}</p></div>
      ${d.beds_stale ? h`<p class="err">${t("Not confirmed today. Others are told to call before sending anyone.")}</p>` : h`<p class="soft">${t("Confirmed")} ${ago(now - d.beds_at)}</p>`}
      <button class="main wide" data-do="same">${t("Same as last time, all correct")}</button>
      <details><summary>${t("The numbers have changed")}</summary><form data-form="tonight"><div class="row">${num("children", "Under 18", d.children)}${num("adults", "18 to 59", d.adults)}${num("seniors", "60 and over", d.seniors)}</div>
        <div class="row">${num("women", "Women, of all these adults", d.women)}${num("covered", "Have a blanket", d.covered)}${num("free_beds", "Free beds", d.free_beds, `max="${d.beds_total}"`)}</div>
        <h3>${t("Clothes needed")}</h3><div class="row">${["c02", "c37", "c813", "as", "am", "al"].map(k => num(k, ITEM[k], d.need[k] || 0))}</div>${FACTS.map(([k, s]) => tick(k, t(s), d[k]))}<button>${t("Save new numbers")}</button></form></details></section>
    ${givingBack()}
    <section><h2>${t("Deliveries")}</h2>${coming.length ? h`<ul>${coming.map(r => h`<li>${r.volunteer_name}: ${r.total} ${t("items")}, ${t(r.status === "CLAIMED" ? "not collected yet" : "on the way")}</li>`)}</ul>` : h`<p>${t("Nothing on the way yet.")}</p>`}</section>
    ${checks.length ? h`<section><h2>${t("Being checked on")}</h2><ul>${checks.map(c => h`<li><b>${c.name || t("No name given")}</b>. ${t(WHY[c.reason])}, ${ago(now - c.opened_at)}. <button class="link" data-do="person" data-what="seen" data-id="${c.person_id}">${t("Seen, they are fine")}</button></li>`)}</ul><p class="small soft">${t("Call the other shelter first. If that does not help, the hub's safety person asks a volunteer.")}</p></section>` : ""}`;
}

function folk() {
  const { people, now } = state.data, find = (state.ui.find || "").trim().toLowerCase();
  const shown = people.filter(p => !find || `${p.name} ${p.person_id}`.toLowerCase().includes(find)), done = new Set(), groups = [];
  for (const p of shown) {                                    // a family is one entry on the list
    if (done.has(p.person_id)) continue;
    const group = p.family_id ? people.filter(q => q.family_id === p.family_id) : [p];
    group.forEach(q => done.add(q.person_id)); groups.push(group);
  }
  return h`<section class="offer"><h2>${t("Someone with a card has come")}</h2><form class="claim" data-form="check-in"><label>${t("Card number")}<input name="card" autocomplete="off" autocapitalize="characters" maxlength="12" required></label><button>${t("Check in")}</button></form></section>
    <button class="main wide" data-do="card-new">${t("Make a new card")}</button>
    <section><h2>${t("Staying here")} (${people.length})</h2><label>${t("Find by name or card number")}<input type="search" data-change="find" data-live value="${state.ui.find || ""}" autocomplete="off"></label>
      ${groups.length ? h`<ul class="stack">${groups.map(g => h`<li class="offer ${g.length > 1 && "family"}">${g.length > 1 ? h`<p class="tag">${t("Family")}</p>` : ""}${g.map(p => h`<div class="one"><div><h3>${p.name || t("No name given")}</h3><p>${p.years} ${t("years old")}${p.child_ages.length ? `, ${kids(p)}` : ""}</p><p class="small soft">${p.person_id}, ${t("last seen")} ${ago(now - p.last_seen)}</p>${p.family_apart ? h`<p class="apart">${t("Some of this family is in another shelter. Ask if they want to be together.")}</p>` : ""}${p.leave_by ? h`<p><b>${t("must leave by")} ${day(p.leave_by)}</b></p>` : ""}</div>${needs(p.needs)}
      ${p.status === "moving" ? h`<p>${t("moving")}</p>` : h`<div class="row tri"><button data-do="person" data-what="seen" data-id="${p.person_id}">${t("Seen tonight")}</button><button class="quiet" data-do="card-open" data-id="${p.person_id}">${t("Open card")}</button><button class="quiet" data-do="person" data-what="left" data-id="${p.person_id}">${t("Has left")}</button></div>`}</div>`)}</li>`)}</ul>` : h`<p>${t(find ? "Nobody here matches that." : "Nobody here has a card yet.")}</p>`}</section>`;
}

function cardForm(c) {
  const isNew = !c.person_id, text = (name, label, value, more = "") => h`<label>${t(label)}<input name="${name}" value="${value}" autocomplete="off" maxlength="120" ${new Raw(more)}></label>`;
  return h`<section class="offer"><h2>${t("Their card")}${c.person_id && h` <span class="tag">${c.person_id}</span>`}</h2><form data-form="card" data-id="${c.person_id}">${text("name", "Name or nickname, if they want to give one", c.name)}
      <div class="row"><label>${t("Would rather stay in")}<select name="stays">${options([["women", t("Women's shelter")], ["men", t("Men's shelter")]], c.stays)}</select></label>${num("years", "Age, roughly", c.years ?? "", 'min="18" max="110"')}</div>
      <div class="row">${text("child_ages", "Ages of children with them, like 4, 7", c.child_ages?.join(", "), 'pattern="[0-9, ]*" inputmode="text"')}<label>${t("Clothes size")}<select name="size">${options([["", t("Not sure")], ["as", t("Small")], ["am", t("Medium")], ["al", t("Large")]], c.size)}</select></label></div>
      ${isNew ? h`<label>${t("Family already here")}<select name="family_with">${options([["", t("No one")], ...state.data.people.filter(p => p.status === "here").map(p => [p.person_id, `${p.name || t("No name given")}, ${p.years}`])], "")}</select></label>
        ${tick("new_tonight", t("They have just arrived and are not in tonight's count yet"), true)}` : ""}
      ${c.history?.length ? h`<h3>${t("Where they have stayed")}</h3><ol class="path">${[...c.history].reverse().map(x => h`<li><b>${x.shelter}</b>, ${x.area}<br><span class="small soft">${day(x.from)} ${t("to")} ${x.to ? day(x.to) : t("now")}</span></li>`)}</ol>` : ""}
      <h3>${t("What they need")}</h3><p class="small">${t("Write what they need, never an illness.")}</p><div>${Object.entries(NEED).map(([k, s]) => tick(`n:${k}`, t(s), c.needs?.includes(k)))}</div>
      <label>${t("Has to leave by, if there is a date")}<input type="date" name="leave_by" value="${c.leave_by ? new Date(c.leave_by * 1000).toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" }) : ""}"></label>
      <h3>${t("If they go missing")}</h3>${text("looks", "How to recognise them", c.looks)}${text("usual_spot", "Where they usually are", c.usual_spot)}<div class="row">${text("contact_name", "Someone to call", c.contact?.name)}${text("contact_phone", "Phone", c.contact?.phone, 'inputmode="tel"')}</div>
      ${tick("contact_safe", t("They say it is safe to call this person"), c.contact?.safe)}${tick("dont_look", t("They do not want anyone to look for them"), c.dont_look)}
      ${isNew ? h`<div class="agree">${tick("agreed", t("They agree to having a card"), false, "required")}<p class="small">${t("Saying no never costs someone a bed. Never ask for Aadhaar.")}</p></div>` : h`<p class="small soft">${t("Every time a card is opened, it is written down.")}</p>`}
      <button class="main">${t(isNew ? "Make the card" : "Save card")}</button><button type="button" class="quiet" data-do="card-off">${t("Go back")}</button></form>
      ${!isNew ? h`<div class="row"><button class="quiet" data-do="start-check" data-why="worried" data-id="${c.person_id}">${t("Start a check")}</button><button class="quiet" data-do="card-remove" data-id="${c.person_id}">${t("Remove this card")}</button></div>` : ""}</section>`;
}

function moving() {
  const { people, moves_out, now } = state.data, { party: p } = state.ui, here = people.filter(x => x.status === "here");
  return h`${moves_out.length ? h`<section><h2>${t("Leaving here")}</h2><ul class="stack">${moves_out.map(m => h`<li class="offer"><h3>${party(m)}</h3><p>${t("to")} ${m.to_name}. ${t(MOVE[m.status])}${m.status === "REQUESTED" ? `, ${minsLeft(m.hold_until, now)} ${t("min left")}` : ""}</p>${["REQUESTED", "ACCEPTED"].includes(m.status) ? h`<button class="quiet" data-do="move-cancel" data-id="${m.move_id}">${t("Cancel")}</button>` : ""}</li>`)}</ul></section>` : ""}
    <section class="offer"><h2>${t("Move people to a free bed")}</h2><form data-form="beds">${here.length ? h`<div><h3>${t("Who is moving")}</h3><p class="small soft">${t("Ticking one person ticks their family too.")}</p>${h`<div class="pick">${here.map(x => tick(`p:${x.person_id}`, h`${x.name || `${t("No name given")}, ${x.person_id}`}, ${x.years}${x.child_ages.length ? `, ${kids(x)}` : ""}${needs(x.needs)}`, p?.people?.includes(x.person_id), `data-family="${x.family_id}"`))}</div>`}</div>` : ""}
      <h3>${t("Others, without a card")}</h3>${partyFields(p)}${tick("near_hospital", t("Must stay near here, for a hospital"), p?.near_hospital)}${tick("agreed", t("I asked, and they want to move"), p?.agreed, "required")}<button class="main">${t("Find a bed")}</button></form></section>${bedList()}`;
}
