"""What each role can see. Anything not returned here never leaves the server."""
import allocator
import people
import store
from allocator import ITEMS, open_need, people_in
from store import get, must, now, scan


def is_stale(d):
    return d["last_checked"] < now() - store.RECHECK_HOURS[d["type"]] * 3600


def stock_of(h, short=None):
    """What a hub holds. No people, no places: hubs see each other's stock too."""
    return {"hub_id": h["hub_id"], "name": h["name"], "lat": h["lat"], "lng": h["lng"],
            "items": {i: {"ready": h["stock"].get(i, 0), "wash": h["wash"].get(i, 0), "space": h["space"][i],
                          **({"short": short[i]} if short else {})} for i in ITEMS}}


def shortages(hubs, unmet, drops):
    out = {h["hub_id"]: dict.fromkeys(ITEMS, 0) for h in hubs}
    for d in drops:
        for i, q in unmet[d["drop_id"]].items():
            out[d["hub_id"]][i] += q
    return out


def all_hubs():
    hubs, drops = sorted(scan("HUBS"), key=lambda h: h["name"]), scan("DROPS")
    _, _, unmet = allocator.build_plan(hubs, drops)
    short = shortages(hubs, unmet, drops)
    return hubs, drops, [stock_of(h, short[h["hub_id"]]) for h in hubs]


def admin_view():
    for _ in range(3):                                 # hubs and ledger must be from the same moment
        before, ledger = scan("HUBS"), scan("LEDGER")
        hubs, drops, stock = all_hubs()
        if {h["hub_id"]: h["version"] for h in before} == {h["hub_id"]: h["version"] for h in hubs}:
            break
    rows = scan("RUNS")
    runs = [r for r in rows if r["kind"] == "run"]
    checks, moves = scan("CHECKS"), people.moves()
    ledger.sort(key=lambda e: e["entry_id"], reverse=True)
    for s in stock:
        mine = [d for d in drops if d["hub_id"] == s["hub_id"]]
        s.update(people=sum(map(people_in, mine)), uncovered=sum(d["need"].get("blanket", 0) for d in mine),
                 coming=sum(d["incoming"].get("blanket", 0) for d in mine), places=len(mine))
    said_no = {}
    for d in drops:
        for k, q in d.get("said_no", {}).items():
            store.add(said_no, k, q)
    shelters = [d for d in drops if d["type"] == "shelter"]
    return {"now": now(), "hubs": stock,
            "suggestions": allocator.suggest(hubs, drops, store.on_the_road(rows)),
            "transfers": [t for t in store.transfers(rows) if t["status"] == "MOVING"],
            "flags": store.find_flags(hubs, drops, rows, ledger),
            "runs": sorted((r for r in runs if r["status"] in ("CLAIMED", "PICKED_UP", "DELIVERED")), key=lambda r: -r["claimed_at"]),
            "people": {**(get("META", "people") or {}), "stay_names": [n for _, n in people.STAYS]}, "ledger": ledger[:30], "said_no": said_no,
            "beds": {"free": sum(map(people.beds_left, shelters)), "unsure": sum(map(people.beds_stale, shelters)), "shelters": len(shelters),
                     "moving": sum(m["status"] in ("REQUESTED", "ACCEPTED") for m in moves),
                     "arrived": sum(m.get("arrived", 0) for m in moves)},
            # Counts and card numbers only. An admin never receives a name.
            "checks": {"open": sum(c["status"] != "CLOSED" for c in checks), "safe": sum(c["status"] == "CLOSED" and c["outcome"] == "safe" for c in checks),
                       "police": sum(bool(c.get("police_told")) for c in checks)},
            "access": sorted(scan("ACCESS"), key=lambda e: e["entry_id"], reverse=True)[:15]}


def admin_places(hub_id):
    """Every place one hub looks after, most urgent first."""
    must("HUBS", hub_id, "hub")
    out = []
    for d in scan("DROPS"):
        if d["hub_id"] == hub_id:
            need = open_need(d)
            out.append({"drop_id": d["drop_id"], "name": d["name"], "type": d["type"], "people": people_in(d),
                        "covered": d["covered"], "coming": d["incoming"].get("blanket", 0), "blankets": need["blanket"],
                        "clothes": sum(q for i, q in need.items() if i != "blanket"), "condition": d["condition"],
                        "verified": d["verified"], "last_checked": d["last_checked"], "stale": is_stale(d),
                        "score": allocator.score(d, need)})
    return {"places": sorted(out, key=lambda d: -d["score"]), "now": now()}


def volunteer_view(me):
    lock = get("RUNS", f"ACTIVE#{me['user']}")
    offers, hubs, drops = store.offers_now()
    moves, checks = people.moves(), scan("CHECKS")
    hub_names = {h["hub_id"]: h["name"] for h in hubs}
    out = {"now": now(), "run": None, "vehicles": store.VEHICLES,
           "hubs": sorted(({"hub_id": h["hub_id"], "name": h["name"]} for h in hubs), key=lambda h: h["name"]),
           "areas": sorted(({"drop_id": d["drop_id"], "name": d["area"]} for d in drops
                            if d["type"] in ("street", "transit") and not d["drop_id"].startswith("spot-")), key=lambda a: a["name"]),
           # A women-only shelter's name is shown only after it has said yes.
           "moves": [{"move_id": m["move_id"], "status": m["status"], "size": people._size(m), "arrive_by": m["arrive_by"], "hold_until": m["hold_until"],
                      "turned_away": bool(m.get("turned_away")), "to_name": "Women-only shelter" if m["to_women_only"] and m["status"] != "ACCEPTED" else m["to_name"],
                      "place": (get("PRIVATE", m["to_id"]) or {}).get("place", "") if m["status"] == "ACCEPTED" else ""}
                     for m in moves if m["by"] == me["user"] and (m["status"] in ("REQUESTED", "ACCEPTED") or m["at"] > now() - 6 * 3600)],
           # Nothing here says who a check is about.
           "checks": [{"check_id": c["check_id"], "hub": hub_names[c["hub_id"]], "status": c["status"]} for c in checks
                      if c["status"] == "ASKED" or (c["volunteer"] == me["user"] and c["status"] in ("ACCEPTED", "BRIEFED"))]}
    def stop(run):
        drop = next((d for d in drops if d["drop_id"] == run["drop_id"]), None) or {"children": 0, "adults": 0, "seniors": 0, "covered": 0, "condition": "open"}
        place = get("PRIVATE", run["drop_id"]) or {}
        wait = run["private"] and run["status"] == "CLAIMED"       # named only once the items are in their hands
        return {**run, "drop_name": run["shown_as"] if wait else run["drop_name"], "open": run["run_id"] in lock["open"],
                "place": "The hub gives you the address when you collect" if wait else place.get("place", ""),
                "at": [drop["lat"], drop["lng"]] if "lat" in drop and not wait else None,
                "people": {k: drop[k] for k in ("children", "adults", "seniors", "covered")}, "condition": drop["condition"]}
    if lock:
        mine = sorted(map(stop, filter(None, (get("RUNS", i) for i in lock["all"]))), key=lambda r: r["stop"])
        todo = [r for r in mine if r["open"]]                          # collect, then deliver in order, then take back
        out["run"] = min(todo, key=lambda r: (("CLAIMED", "PICKED_UP", "DELIVERED").index(r["status"]), r["stop"]), default=None)
        out["trip"] = mine if out["run"] and out["run"]["trip_id"] else []
        if out["trip"]:
            out["hub_at"] = next([h["lat"], h["lng"]] for h in hubs if h["hub_id"] == out["run"]["hub_id"])
    else:                                              # per hub: the biggest needs, and the most urgent places one trip can finish
        chosen = {}
        for small, order in ((False, offers), (True, sorted(offers, key=lambda o: (-o["urgency"], -o["score"], o["drop_id"])))):
            seen = {}
            for o in order:
                if small and (o["total"] < o["need"] or o["need"] > store.VEHICLES["car"]):
                    continue
                store.add(seen, o["hub_id"], 1)
                if seen[o["hub_id"]] <= 5:
                    chosen[o["drop_id"]] = o
        out["offers"] = [store.public_offer(o, drops, hubs) for o in offers if o["drop_id"] in chosen]
    return out


def hub_view(hub_id):
    rows = scan("RUNS")
    runs = sorted((r for r in rows if r["kind"] == "run" and r["hub_id"] == hub_id), key=lambda r: r["claimed_at"])

    def pick(status, test=lambda r: True):
        return [{k: r[k] for k in ("run_id", "volunteer_name", "drop_name", "lines", "total", "expires_at", "to_return", "vehicle", "trip_id", "stop", "stops")}
                for r in runs if r["status"] == status and test(r)]
    _, _, stock = all_hubs()
    moving = [t for t in store.transfers(rows) if t["status"] == "MOVING"]
    return {"now": now(), "hub": next(s for s in stock if s["hub_id"] == hub_id), "hubs": stock,
            "pickups": pick("CLAIMED"), "out": pick("PICKED_UP"),
            "returns": pick("DELIVERED", lambda r: r["to_return"] and "returned" not in r),
            "arriving": [t for t in moving if t["to_hub"] == hub_id], "sending": [t for t in moving if t["from_hub"] == hub_id]}


def shelter_view(me):
    d = must("DROPS", me["scope"], "shelter")
    runs = [r for r in scan("RUNS") if r.get("drop_id") == me["scope"] and r["kind"] == "run"]

    def pick(rows):
        return [{k: r[k] for k in ("run_id", "volunteer_name", "lines", "total", "status")} for r in rows]
    mine = store.people_at(me["scope"])
    by_id = {p["person_id"]: p for p in mine}
    moves, checks = people.moves(), {c["check_id"]: c for c in scan("CHECKS")}

    def names(m):
        return [{"person_id": i, "name": (by_id.get(i) or get("PEOPLE", i) or {}).get("name", "")} for i in m["people"]]
    present = {}
    for p in mine:
        if p["family_id"] and p["status"] in ("here", "moving"):
            store.add(present, p["family_id"], 1)
    show = ("move_id", "status", "men", "women", "children", "seniors", "extra", "needs", "from_name", "to_name", "by_name", "hold_until", "arrive_by")
    coming = [m for m in moves if m["to_id"] == me["scope"] and m["status"] in ("REQUESTED", "ACCEPTED")]
    leaving = [m for m in moves if m["from_id"] == me["scope"] and (m["status"] in ("REQUESTED", "ACCEPTED") or m["at"] > now() - 6 * 3600)]
    return {"now": now(), "shelter": {**d, "beds_left": people.beds_left(d), "beds_stale": people.beds_stale(d), "open": open_need(d)},
            "coming": pick(r for r in runs if r["status"] in ("CLAIMED", "PICKED_UP")),
            "to_confirm": pick(r for r in runs if r["status"] == "DELIVERED" and "received" not in r),
            "people": sorted(({k: p[k] for k in ("person_id", "name", "needs", "stays", "years", "age", "child_ages", "children", "since", "last_seen", "leave_by", "status", "family_id")}
                               | {"family_apart": bool(p["family_id"]) and present.get(p["family_id"], 0) < p["family_adults"]}
                              for p in mine if p["status"] in ("here", "moving")), key=lambda p: (p["name"] or "~").lower()),
            "alerts": [{"person_id": p["person_id"], "name": p["name"], "why": why, "last_seen": p["last_seen"], "status": p["status"]}
                       for p in mine if (why := people.alert_for(p))],
            "checks": [{"person_id": p["person_id"], "name": p["name"], "reason": checks[p["check_id"]]["reason"],
                        "status": checks[p["check_id"]]["status"], "opened_at": checks[p["check_id"]]["opened_at"],
                        "dont_look": p["dont_look"]} for p in mine if p["check_id"] in checks],
            # Needs come before the answer. Names come only after this shelter says yes.
            "moves_in": [{**{k: m[k] for k in show}, "names": names(m) if m["status"] == "ACCEPTED" else []} for m in coming],
            "moves_out": [{k: m[k] for k in show} for m in leaving]}


def safety_view(hub_id):
    """Open checks for this hub, without names. A card is opened one at a time and logged."""
    hub = must("HUBS", hub_id, "hub")
    mine = [c for c in scan("CHECKS") if c["hub_id"] == hub_id]
    keep = ("check_id", "reason", "status", "opened_at", "shelter_name", "volunteer_name", "outcome")
    return {"now": now(), "hub": hub["name"],
            "checks": [{k: c[k] for k in keep} for c in sorted(mine, key=lambda c: c["opened_at"]) if c["status"] != "CLOSED"],
            "closed": sum(c["status"] == "CLOSED" for c in mine)}


def public_view():
    """Totals by hub area only. Never a place where people sleep."""
    drops, out = scan("DROPS"), []
    for h in sorted(scan("HUBS"), key=lambda h: h["name"]):
        mine = [d for d in drops if d["hub_id"] == h["hub_id"]]
        out.append({"hub_id": h["hub_id"], "name": h["name"], "people": sum(map(people_in, mine)), "covered": sum(d["covered"] for d in mine)})
    return {"zones": out, "delivered": sum(sum(d["given"].values()) for d in drops)}
