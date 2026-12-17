// The map of Delhi and what each hub has on its shelves.
import { h, Raw, ITEMS, SHORT, sum } from "./core.js";
const D = window.DELHI;
const at = (lat, lng) => [(lng - D.west) * D.cx * D.k, (D.north - lat) * D.k];

export function fill(hub, keys = Object.keys(ITEMS)) {
  const x = keys.map(k => hub.items[k]), space = sum(x, i => i.space);
  const ready = sum(x, i => i.ready) / space, wash = sum(x, i => i.wash) / space;
  return { ready, wash, full: Math.min(1, ready + wash), pct: Math.round(100 * (ready + wash)) };
}
export const level = f => f.full < .25 ? "low" : f.full < .6 ? "mid" : "good";
const WORD = { low: "Nearly empty", mid: "Part full", good: "Well stocked" };

// Where each name sits, so that names never cover each other: [dx, dy, text-anchor] from the tile.
const LABEL = { narela: [32, 0, "start"], azadpur: [-32, -6, "end"], "tagore-garden": [-32, -10, "end"], janakpuri: [-32, 8, "end"],
  "lajpat-nagar": [32, 4, "start"], "vasant-kunj": [-32, 4, "end"], "dilshad-garden": [26, -50, "end"], "krishna-nagar": [-4, 76, "middle"],
  "kashmere-gate": [32, -8, "start"], "azad-market": [-32, 10, "end"], "ajmeri-gate": [32, 4, "start"], "karol-bagh": [-32, 4, "end"] };
const OLD_CITY = ["kashmere-gate", "azad-market", "ajmeri-gate", "karol-bagh"];
const BOX = [550, 372, 172, 120];

function tile(hub, u, picked) {                     // u = size of one screen-ish unit on this map
  const [x, y] = at(hub.lat, hub.lng), f = fill(hub), s = 44 * u, [dx, dy, anchor] = LABEL[hub.hub_id];
  const r = Math.min(1, f.ready) * s, w = Math.min(s - r, f.wash * s), lx = x + dx * u, ly = y + dy * u;
  const g = v => +v.toFixed(2);
  return h`<g class="hub ${level(f)} ${picked && "picked"}" data-do="hub" data-hub="${hub.hub_id}" role="button" tabindex="0" aria-pressed="${!!picked}"
      aria-label="${hub.name} hub, ${f.pct}% full. ${WORD[level(f)]}.">
    <rect class="hit" x="${g(x - s)}" y="${g(y - s * .8)}" width="${g(s * 2)}" height="${g(s * 1.6)}"/>
    <rect class="case" x="${g(x - s / 2 - 3 * u)}" y="${g(y - s / 2 - 3 * u)}" width="${g(s + 6 * u)}" height="${g(s + 6 * u)}" style="stroke-width:${g(picked ? 4 * u : 0)}"/>
    <rect class="space" x="${g(x - s / 2)}" y="${g(y - s / 2)}" width="${g(s)}" height="${g(s)}"/>
    <rect class="ready" x="${g(x - s / 2)}" y="${g(y + s / 2 - r)}" width="${g(s)}" height="${g(r)}"/>
    <rect fill="url(#wash${u === 1 ? "" : "2"})" x="${g(x - s / 2)}" y="${g(y + s / 2 - r - w)}" width="${g(s)}" height="${g(w)}"/>
    <text x="${g(lx)}" y="${g(ly)}" text-anchor="${anchor}" style="font-size:${g(25 * u)}px;stroke-width:${g(6 * u)}px">${hub.name}</text>
    <text class="pct" x="${g(lx)}" y="${g(ly + 22 * u)}" text-anchor="${anchor}" style="font-size:${g(22 * u)}px;stroke-width:${g(6 * u)}px">${f.pct}% full</text></g>`;
}
function land(u, box) {
  const inside = p => !box || (p[0] > box[0] && p[0] < box[0] + box[2] && p[1] > box[1] && p[1] < box[1] + box[3]);
  return h`<defs><pattern id="wash${u === 1 ? "" : "2"}" width="${6 * u}" height="${6 * u}" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="${6 * u}" height="${6 * u}" fill="#d9d7ca"/><rect width="${2.4 * u}" height="${6 * u}" fill="#23261f"/></pattern></defs>
    ${D.districts.map(p => h`<path class="land" d="${p}" style="stroke-width:${1.2 * u}"/>`)}<path class="river" d="${D.river}" style="stroke-width:${9 * u}"/>
    ${D.areas.filter(inside).map(([x, y, c, name]) => h`<circle class="street" cx="${x}" cy="${y}" r="${+(Math.sqrt(c) * .75 * Math.sqrt(u) * (u === 1 ? 1 : .78)).toFixed(2)}"><title>${name}: about ${c} people sleeping outside</title></circle>`)}
    ${D.shelters.filter(inside).map(([x, y]) => h`<circle class="shelter" cx="${x}" cy="${y}" r="${+(2.6 * u).toFixed(2)}"/>`)}`;
}

export function hubMap(hubs, picked) {
  const z = 3.2, u = 1 / z, inner = hubs.filter(x => OLD_CITY.includes(x.hub_id)), outer = hubs.filter(x => !OLD_CITY.includes(x.hub_id));
  const last = list => [...list].sort((a, b) => (a.hub_id === picked) - (b.hub_id === picked));
  return h`<div class="maps"><svg class="delhi" viewBox="14 10 866 920" role="group" aria-label="Map of Delhi with each hub and how full it is">${land(1)}
      <rect class="frame" x="${BOX[0]}" y="${BOX[1]}" width="${BOX[2]}" height="${BOX[3]}"/>
      ${inner.map(x => { const [a, b] = at(x.lat, x.lng); return h`<rect class="mini ${level(fill(x))}" x="${a - 6}" y="${b - 6}" width="12" height="12"/>`; })}
      ${last(outer).map(x => tile(x, 1, x.hub_id === picked))}</svg>
    <div class="city"><h3>The old city, enlarged</h3><svg viewBox="${BOX.join(" ")}" role="group" aria-label="The old city, enlarged">${land(u, BOX)}
      ${last(inner).map(x => tile(x, u, x.hub_id === picked))}</svg>
      <ul class="legend"><li><i class="lv good"></i>Well stocked, 60% or more</li><li><i class="lv mid"></i>Part full</li><li><i class="lv low"></i>Nearly empty, under 25%</li>
        <li><i class="hatch"></i>Waiting to be washed</li><li><i class="dot"></i>People sleeping outside, by number</li><li><i class="pin"></i>Night shelter</li></ul>
      <p class="small soft" style="margin-top:10px">Street counts: Housing and Land Rights Network, October 2024, placed by area name. District lines: <a href="https://github.com/datameet/maps">DataMeet</a>, CC BY 4.0.</p></div></div>`;
}

export function bar(i, wide) {
  const ready = Math.min(100, 100 * i.ready / i.space), wash = Math.min(100 - ready, 100 * i.wash / i.space);
  const lv = level({ full: (i.ready + i.wash) / i.space });
  return h`<span class="gauge ${lv} ${wide && "wide"}"><b style="width:${ready.toFixed(1)}%"></b><i style="width:${wash.toFixed(1)}%"></i></span>`;
}
export function hubStock(hub) {
  const f = fill(hub), short = sum(Object.values(hub.items), i => i.short);
  return h`<h2>${hub.name}<span class="tag ${level(f)}">${f.pct}% full</span></h2>
    <p>${short ? h`Still <b>${short}</b> items short for its own area.` : "Has enough for everyone in its own area."}</p>
    <ul class="shelf">${Object.entries(ITEMS).map(([k, name]) => { const i = hub.items[k]; return h`<li><div><b>${name}</b><span class="num">${i.ready} of ${i.space}</span></div>${bar(i, true)}
      ${(i.wash || i.short) ? h`<p class="small soft">${[i.wash && `${i.wash} waiting to be washed`, i.short && `${i.short} short`].filter(Boolean).join(", ")}</p>` : ""}</li>`; })}</ul>`;
}
export function stockBoard(hubs, picked) {
  const rows = [...hubs].sort((a, b) => fill(a).full - fill(b).full);
  return h`<div class="scroll"><table class="board"><tr><th rowspan="2">Hub, emptiest first</th><th rowspan="2">How full</th><th rowspan="2">Blankets</th><th colspan="3">Children's clothes, by age</th><th colspan="3">Adult clothes</th></tr>
    <tr>${["c02", "c37", "c813", "as", "am", "al"].map(k => h`<th>${SHORT[k]}</th>`)}</tr>
    ${rows.map(x => { const f = fill(x); return h`<tr class="${x.hub_id === picked && "on"}"><td><button class="link" data-do="hub" data-hub="${x.hub_id}">${x.name}</button></td>
      <td><span class="tag ${level(f)}">${f.pct}%</span></td>${Object.keys(ITEMS).map(k => h`<td><span class="num">${x.items[k].ready}</span>${bar(x.items[k])}</td>`)}</tr>`; })}</table></div>
    <p class="small soft">The number is how many are ready to give out. The bar shows how much of the shelf is filled.</p>`;
}
