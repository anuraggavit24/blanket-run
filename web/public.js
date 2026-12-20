// Pages anyone can open: signing in, and giving something.
import { h, state, ITEMS, options, num, n, sum } from "./core.js";

export const SLOTS = [["morning", "Morning, 9 to 12"], ["afternoon", "Afternoon, 12 to 4"], ["evening", "Evening, 4 to 8"]];
const india = secs => new Date(secs * 1000 + 19800e3);
export const days = (now, say = x => x, lang = "en-IN") => Array.from({ length: 8 }, (_, d) =>
  [String(d), d === 0 ? say("Today") : d === 1 ? say("Tomorrow") : india(now + d * 86400).toLocaleDateString(lang, { weekday: "long", day: "numeric", month: "short", timeZone: "UTC" })]);
export const when = p => `${india(p.start).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" })}, ${(x => x > 12 ? x - 12 : x)(india(p.start).getUTCHours())} to ${(x => x > 12 ? x - 12 : x)(india(p.end).getUTCHours())} ${india(p.end).getUTCHours() > 12 ? "pm" : "in the morning"}`;

export function signInPage() {
  const { ui } = state;
  return h`<div class="phone"><h1>${ui.fresh ? "Choose your own password" : "Sign in"}</h1>${ui.fresh ? h`<p>The one you were given works once. Pick a new one that only you know.</p>
    <form class="offer" data-form="new-password"><label>New password<input name="password" type="password" autocomplete="new-password" minlength="8" maxlength="200" required></label>
      <p class="small">At least 8 characters, with a capital letter, a small letter, a number and a symbol.</p><button class="main">Save and sign in</button></form>`
  : h`<form class="offer" data-form="login"><label>Username<input name="user" autocomplete="username" autocapitalize="none" maxlength="64" required></label>
      <label>Password<input name="password" type="password" autocomplete="current-password" maxlength="200" required></label><button class="main">Sign in</button></form>
    <p>Accounts are made by an admin. If you have forgotten your password, ask them for a new one.</p>`}
    <button class="quiet wide" data-do="page" data-page="">Go back</button></div>`;
}

export function donatePage() {
  const { ui, data } = state;
  if (ui.booked) return h`<div class="phone"><h1>Thank you. It is booked.</h1><section class="offer first"><p>Your reference</p><p class="big" style="text-align:left">${ui.booked.ref}</p>
      <p><b>${when(ui.booked)}</b></p><p>${ui.booked.how === "bring" ? `Bring them to ${ui.booked.hub} hub and say this reference.` : `A volunteer from ${ui.booked.hub} hub will come. Ask them for this reference before you hand anything over.`}</p></section>
    <button class="quiet wide" data-do="page" data-page="">Done</button></div>`;
  return h`<div class="phone"><h1>Give blankets or warm clothes</h1><p>Clean or not, both help. Used things are washed before anyone gets them.</p>${data.demo ? h`<p class="err">This is a demo that anyone can open. Make up a name, phone number and address. Nobody will come.</p>` : ""}
    <form class="offer" data-form="donate"><h3>What you have</h3><div class="row">${Object.entries(ITEMS).map(([i, t]) => num(`i:${i}`, t, 0, 'max="500"'))}</div>
      <label>Condition<select name="used"><option value="yes">Used</option><option value="no">New or freshly washed</option></select></label>
      <label>Nearest hub<select name="hub_id">${options(data.zones.map(z => [z.hub_id, z.name]))}</select></label>
      <label>How<select name="how"><option value="collect">Please collect from me</option><option value="bring">I will bring them to the hub</option></select></label>
      <div class="row"><label>Day<select name="day">${options(days(data.now), "1")}</select></label><label>Time<select name="slot">${options(SLOTS)}</select></label></div>
      <label>Your name<input name="name" maxlength="60" autocomplete="name" required></label>
      <div class="collect"><label>Phone<input name="phone" inputmode="tel" maxlength="16" autocomplete="tel"></label><label>Address<input name="place" maxlength="200" autocomplete="street-address"></label></div>
      <p class="small">Only the volunteer who comes and the hub see these details. They are wiped when the hub has counted your things in.</p><button class="main">Book it</button></form>
    <button class="quiet wide" data-do="page" data-page="">Go back</button></div>`;
}

export const alertsForm = t => h`<details class="offer"><summary>${t("Get messages by email or SMS")}</summary>${state.alerts?.kind ? h`<p>${t("Messages go to")} ${state.alerts.hint}</p><button class="quiet" data-do="alerts-off">${t("Stop messages")}</button>` : ""}
  <form data-form="alerts"><label>${t("Email address or Indian mobile number")}<input name="where" maxlength="200" required></label><button>${t("Send me messages")}</button></form></details>`;
export const giftLine = p => `${n(sum(Object.values(p.items), q => q), "item")}`;
