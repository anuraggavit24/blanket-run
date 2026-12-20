"""Decides who gets what. Pure functions: no AWS, no clock, no randomness.

share = what is still needed x age weight x how cold the place is
The share decides how much of a hub's stock each place gets. It never decides
that a place gets nothing: everyone with a need is considered for a minimum.
"""
import heapq
import itertools
import math

ITEMS = {"blanket": "Blankets",
         "c02": "Clothes, age 0 to 2", "c37": "Clothes, age 3 to 7", "c813": "Clothes, age 8 to 13",
         "as": "Clothes, adult small", "am": "Clothes, adult medium", "al": "Clothes, adult large"}
ONE_UP = {"as": "am", "am": "al", "c813": "as", "c37": "c813", "c02": "c37"}   # never a size down

VULNERABLE_WEIGHT = 1.5      # under 18, or 60 and over
CONDITION = {
    "heated": 0.8,           # working heater
    "sound": 1.0,            # closed building, no heater
    "damaged": 1.3,          # broken windows or doors
    "roofed": 1.5,           # street, under cover
    "open": 1.8,             # street, no cover
}
CLOTHES_WEIGHT = 0.5         # when ranking runs, a person without a blanket counts double
MIN_SHARE = 0.25             # of what an even, per-person split would give
TEMPO = 300                  # most items in one hub-to-hub trip
MIN_TRIP = 40                # not worth sending a tempo for fewer
FINISH = 10                  # a place needing this little (one bike load) is finished in one trip
FINISH_SHARE = 0.25          # but small places together never take more than this much of a hub
MAX_STOPS = 5                # places in one trip. 5 stops are 120 possible orders, quick to try them all
DETOUR_KM = 5                # a trip is not stretched by more than this for one more place
KEEP_BACK = 0.1              # a hub never gives away its last 10%


def people_in(d):
    return d["children"] + d["adults"] + d["seniors"]


def open_need(d):
    """What a place still needs after counting what is already on its way."""
    return {i: max(0, d["need"].get(i, 0) - d["incoming"].get(i, 0)) for i in ITEMS}


def weight(d):
    people = people_in(d)
    if not people:
        return 1.0
    age = ((d["children"] + d["seniors"]) * VULNERABLE_WEIGHT + d["adults"]) / people
    cold = CONDITION[d["condition"]]
    # A claim of bad conditions counts for half until a volunteer has seen it.
    if cold > 1 and not d.get("verified"):
        cold = 1 + (cold - 1) / 2
    return age * cold


def score(d, need=None):
    need = open_need(d) if need is None else need
    clothes = sum(q for i, q in need.items() if i != "blanket")
    return round((need.get("blanket", 0) + clothes * CLOTHES_WEIGHT) * weight(d), 2)


def reason(d, need=None):
    need = open_need(d) if need is None else need
    parts = []
    if need.get("blanket"):
        parts.append(f"{need['blanket']} without a blanket")
    clothes = sum(q for i, q in need.items() if i != "blanket")
    if clothes:
        parts.append(f"{clothes} need warm clothes")
    if d["children"] + d["seniors"]:
        parts.append(f"{d['children'] + d['seniors']} children or seniors")
    words = {"heated": "has a heater", "sound": "building is sound", "damaged": "broken windows or doors",
             "roofed": "outdoors, some cover", "open": "outdoors, no cover"}[d["condition"]]
    if d["condition"] == "damaged" and not d.get("verified"):
        words += " (not checked yet)"
    return ", ".join(parts + [words])


def distribute(stock, wants):
    """Split `stock` whole items. wants = [(id, need, weight)]. Returns {id: qty}."""
    wants = sorted((w for w in wants if w[1] > 0), key=lambda w: (-w[1] * w[2], w[0]))
    total = sum(need for _, need, _ in wants)
    if stock >= total:
        return {i: need for i, need, _ in wants}
    given, left = {}, stock
    for i, need, _ in wants:                                       # minimum share first
        given[i] = min(max(1, math.floor(stock * need / total * MIN_SHARE)), need, left)
        left -= given[i]
    heap = [(-need * w / (given[i] + 0.5), i, need, w) for i, need, w in wants if given[i] < need]
    heapq.heapify(heap)
    while left > 0:                                                # the rest by share
        _, i, need, w = heapq.heappop(heap)
        given[i] += 1
        left -= 1
        if given[i] < need:
            heapq.heappush(heap, (-need * w / (given[i] + 0.5), i, need, w))
    return given


def build_plan(hubs, drops):
    """Each hub serves its own area. Returns (offers, left, unmet).

    An offer has lines: {"item": what is sent, "want": the size asked for, "qty"}.
    They differ only when a size has run out and the next size up is spare.
    """
    left, unmet, offers = {}, {d["drop_id"]: open_need(d) for d in drops}, []
    by_hub = {h["hub_id"]: [] for h in hubs}
    for d in drops:
        by_hub[d["hub_id"]].append(d)
    for hub in hubs:
        mine, stock = by_hub[hub["hub_id"]], {i: hub["stock"].get(i, 0) for i in ITEMS}
        weights = {d["drop_id"]: weight(d) for d in mine}
        lines = {d["drop_id"]: [] for d in mine}

        def serve(item, want):
            shares = distribute(stock[item], [(d["drop_id"], unmet[d["drop_id"]][want], weights[d["drop_id"]]) for d in mine])
            for drop_id, qty in shares.items():
                if qty:
                    stock[item] -= qty
                    unmet[drop_id][want] -= qty
                    lines[drop_id].append({"item": item, "want": want, "qty": qty})
        room = math.floor(sum(stock.values()) * FINISH_SHARE)
        for d in sorted(mine, key=lambda d: (-weights[d["drop_id"]], d["drop_id"])):
            want = unmet[d["drop_id"]]                             # nobody should cross the city with one blanket
            if 0 < sum(want.values()) <= min(FINISH, room) and all(stock[i] >= q for i, q in want.items()):
                for i, q in [(i, q) for i, q in want.items() if q]:
                    stock[i] -= q
                    room -= q
                    want[i] = 0
                    lines[d["drop_id"]].append({"item": i, "want": i, "qty": q})
        for item in ITEMS:
            serve(item, item)
        for want, bigger in ONE_UP.items():                        # only what its own size did not need
            serve(bigger, want)
        left[hub["hub_id"]] = stock
        for d in mine:
            if lines[d["drop_id"]]:
                need = open_need(d)
                offers.append({"drop_id": d["drop_id"], "hub_id": hub["hub_id"], "lines": lines[d["drop_id"]],
                               "total": sum(x["qty"] for x in lines[d["drop_id"]]),
                               "score": score(d, need), "urgency": round(weights[d["drop_id"]], 3), "need": sum(need.values()), "reason": reason(d, need)})
    offers.sort(key=lambda o: (-o["score"], o["drop_id"]))
    return offers, left, unmet


def km(a, b):
    """Straight line. Roads are longer."""
    la1, la2 = math.radians(a["lat"]), math.radians(b["lat"])
    h = (math.sin((la2 - la1) / 2) ** 2
         + math.cos(la1) * math.cos(la2) * math.sin(math.radians(b["lng"] - a["lng"]) / 2) ** 2)
    return 12742 * math.asin(math.sqrt(h))


def route(hub, stops, far=None):
    """The shortest round trip from the hub through every stop, and its length in km.

    This is the travelling salesman problem. With at most 5 stops there are 120 orders,
    so every one is tried and the answer is exact. far(a, b) gives the km between two
    points, and may differ by direction, as roads do. Straight lines if it is left out.
    """
    stops = sorted(stops, key=lambda s: s["drop_id"])              # so equal routes always come out the same way
    if not stops:
        return [], 0.0
    far = far or km
    legs = {(a["drop_id"], b["drop_id"]): far(a, b) for a in stops for b in stops if a is not b}
    out, back = {s["drop_id"]: far(hub, s) for s in stops}, {s["drop_id"]: far(s, hub) for s in stops}

    def length(order):
        ids = [s["drop_id"] for s in order]
        return out[ids[0]] + back[ids[-1]] + sum(legs[pair] for pair in zip(ids, ids[1:]))
    best = min(itertools.permutations(stops), key=length)
    return list(best), length(best)


def plan_trip(hub, offers, places, limit):
    """Start with the most urgent small place, then keep adding the one that lengthens the trip least.

    Only places this trip can finish. Stops at MAX_STOPS, when the vehicle is full, or when the next
    place is more than DETOUR_KM out of the way.
    """
    left = sorted((o for o in offers if o["total"] == o["need"] <= limit), key=lambda o: (-o["urgency"], -o["need"], o["drop_id"]))
    chosen, stops, length = [], [], 0.0
    while left and len(chosen) < MAX_STOPS:
        options = [(route(hub, stops + [places[o["drop_id"]]])[1] - length, n, o) for n, o in enumerate(left[:1] if not chosen else left)]
        extra, _, o = min(options, key=lambda x: x[:2])
        if chosen and extra > DETOUR_KM:
            break
        chosen.append(o)
        stops.append(places[o["drop_id"]])
        length += extra
        limit -= o["total"]
        left = [x for x in left if x is not o and x["total"] <= limit]
    return chosen


def suggest(hubs, drops, arriving=None, ahead=None):
    """Hub-to-hub moves for the admin to approve. Nothing here happens by itself.

    arriving = {(hub_id, item): qty} already on the road between hubs.
    ahead = {hub_id: blankets} likely to be handed over in the next few nights. Once tonight is covered, hubs that
    would run out are topped up from hubs that would not.
    """
    _, left, unmet = build_plan(hubs, drops)
    arriving, by_id, short = arriving or {}, {h["hub_id"]: h for h in hubs}, {}
    for h in hubs:
        short[h["hub_id"]] = {i: max(0, sum(unmet[d["drop_id"]][i] for d in drops if d["hub_id"] == h["hub_id"])
                                     - arriving.get((h["hub_id"], i), 0)) for i in ITEMS}
    spare = {h["hub_id"]: {i: max(0, left[h["hub_id"]][i] - math.ceil(h["stock"].get(i, 0) * KEEP_BACK)) for i in ITEMS}
             for h in hubs}
    # Share the spare stock fairly between short hubs before choosing who drives it.
    for i in ITEMS:
        fair = distribute(sum(s[i] for s in spare.values()), [(hid, s[i], 1) for hid, s in short.items()])
        for hid in short:
            short[hid][i] = fair.get(hid, 0)
    out, gets = [], {}

    def match(items, name, title, why):
        for to in sorted(hubs, key=lambda h: (-sum(short[h["hub_id"]].values()), h["hub_id"])):
            tid = to["hub_id"]
            for giver in sorted((h for h in hubs if h["hub_id"] != tid), key=lambda h: (km(h, to), h["hub_id"])):
                gid, load, room = giver["hub_id"], {}, TEMPO
                for i in items:
                    qty = min(spare[gid][i], short[tid][i], room)
                    if qty > 0:
                        load[i] = qty
                        room -= qty
                total = sum(load.values())
                if total < MIN_TRIP:
                    continue
                for i, q in load.items():
                    spare[gid][i] -= q
                    short[tid][i] -= q
                gets[tid] = gets.get(tid, 0) + load.get("blanket", 0)
                give, take = by_id[gid]["name"], by_id[tid]["name"]
                out.append({"id": f"{name}{gid}|{tid}|" + ",".join(f"{i}:{q}" for i, q in load.items()),
                            "from_hub": gid, "to_hub": tid, "items": load, "total": total, "ahead": bool(name),
                            "title": title.format(n=total, give=give, take=take),
                            "reason": why.format(give=give, take=take) + f" {km(giver, to):.0f} km in a straight line."})
    match(ITEMS, "", "Send {n} items from {give} to {take}", "{give} can cover its own area without these. {take} cannot.")
    if ahead:
        for h in hubs:
            hid = h["hub_id"]
            rest = left[hid]["blanket"] + arriving.get((hid, "blanket"), 0) + gets.get(hid, 0)
            short[hid] = {**dict.fromkeys(ITEMS, 0), "blanket": max(0, ahead.get(hid, 0) - rest)}
            spare[hid]["blanket"] = max(0, spare[hid]["blanket"] - ahead.get(hid, 0))
        match(["blanket"], "ahead|", "Send {n} blankets from {give} to {take} early", "{take} is likely to run out in the next 3 nights. {give} is not.")
    return sorted(out, key=lambda s: (s["ahead"], -s["total"], s["id"]))
