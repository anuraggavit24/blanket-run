"""The demo network.

Real and public: the 194 street areas with their head counts, from the Housing and Land Rights
Network's Winter Plan (October 2024), in street_areas.txt. Hub positions are our own proposal.
Invented: every shelter, home, hostel, person, address, stock level, need and condition.
population.py says which surveys the invented people are set to match.
"""
import math
import os
import random
import time
from pathlib import Path

from allocator import ITEMS, km
from people import summarise
from population import DAY, HOUR, People

PEOPLE = int(os.environ.get("DEMO_PEOPLE", "45000"))     # adults with cards and their children, over the past year
TONIGHT = 6700 / 45000                                   # the share of them in a shelter tonight
FORMAT = 6                                               # raise this when rows change shape, so old demo data is replaced
BEDS, SHELTERS = 11000, 197
#        id               name              lat      lng      how full  east of the Yamuna
HUBS = [("narela", "Narela", 28.848, 77.100, .84, False), ("azadpur", "Azadpur", 28.715, 77.172, .17, False),
        ("kashmere-gate", "Kashmere Gate", 28.667, 77.2285, .66, False), ("azad-market", "Azad Market", 28.662, 77.213, .47, False),
        ("ajmeri-gate", "Ajmeri Gate", 28.6433, 77.2272, .14, False), ("karol-bagh", "Karol Bagh", 28.6487, 77.186, .52, False),
        ("tagore-garden", "Tagore Garden", 28.6437, 77.113, .74, False), ("janakpuri", "Janakpuri", 28.6155, 77.0855, .91, False),
        ("lajpat-nagar", "Lajpat Nagar", 28.568, 77.243, .43, False), ("vasant-kunj", "Vasant Kunj", 28.529, 77.150, .96, False),
        ("dilshad-garden", "Dilshad Garden", 28.6775, 77.318, .56, True), ("krishna-nagar", "Krishna Nagar", 28.660, 77.283, .27, True)]
SPACE = {"blanket": 600, "c02": 60, "c37": 90, "c813": 90, "as": 120, "am": 180, "al": 150}
# People in shelters around each hub on 16 December 2026, in the order above
IN_SHELTERS = (40, 228, 802, 438, 1010, 218, 595, 387, 2170, 128, 150, 744)
FIRST = """Neem Banyan Lotus Peepal River Courtyard Mango Sparrow Copper Terrace Jasmine Orchard Tulsi Monsoon Saffron Kite
Brick Corner Sunrise Walnut Guava Cotton Indigo Harbour""".split()
LAST = "House Hall Ashray Shelter Yard Point Niwas Place Rest".split()
HOMES = ("Children's home", "Elders' home", "Hostel")

# username, shown name, role, what they look after
USERS = [("demo-admin", "Meera", "admin", "-"), ("demo-asha", "Asha", "volunteer", "-"), ("demo-ravi", "Ravi", "volunteer", "-"),
         ("demo-hub", "Kashmere Gate hub", "hub", "kashmere-gate"), ("demo-safety", "Farida", "safety", "kashmere-gate"),
         ("demo-shelter", "Lantern House", "shelter", "place-001"), ("demo-shelter-2", "Marigold House", "shelter", "place-002")]
ROLES = ("admin", "volunteer", "hub", "safety", "shelter")


def share(total, weights, least=0):
    """Split a whole number by weight, with a minimum each."""
    out = [max(least, round(total * w / sum(weights))) for w in weights]
    while sum(out) != total:
        i = max(range(len(out)), key=lambda i: out[i])
        out[i] += 1 if sum(out) < total else -1
    return out


def rows(size=PEOPLE):
    """Returns {table: [rows]} ready to write. The same network every time, except for the clock."""
    now, rnd = int(time.time()), random.Random(12)
    hubs = [dict(hub_id=i, name=n, lat=a, lng=b) for i, n, a, b, _, _ in HUBS]
    drops, private, ledger = [], [], []
    folk, scale = People(now, random.Random(5)), size / 45000
    luck = {h["hub_id"]: rnd.uniform(-.2, .12) for h in hubs}          # some areas have been helped more than others

    def nearest(point, east):
        return min((h for h, spec in zip(hubs, HUBS) if spec[5] == east), key=lambda h: km(h, point))["hub_id"]

    def add(name, area, kind, hub_id, lat, lng, people, covered, condition, place, hours, verified=True, **more):
        children, adults, seniors = people
        need = {"blanket": sum(people) - covered, "c02": round(children * .12), "c37": round(children * .2), "c813": round(children * .22),
                "as": round(adults * .05), "am": round(adults * .13), "al": round(adults * .08)}
        drop_id = f"place-{len(drops) + 1:03d}"
        drops.append(dict(drop_id=drop_id, name=name, area=area, type=kind, hub_id=hub_id, lat=lat, lng=lng, children=children,
                          adults=adults, seniors=seniors, covered=covered, condition=condition, verified=verified,
                          need={i: q for i, q in need.items() if q or i == "blanket"}, incoming={}, given={},
                          last_checked=now - int(hours * HOUR), version=1, **more))
        private.append(dict(drop_id=drop_id, place=place, contact="", version=1))

    # ---- 197 night shelters: names and beds first, so people can have moved between them ----
    per_hub = share(SHELTERS, IN_SHELTERS, 3)
    women, family, mixed = share(17, IN_SHELTERS, 1), share(19, IN_SHELTERS, 1), share(12, IN_SHELTERS, 0)
    names = [f"{a} {b}" for b in LAST for a in FIRST]
    rnd.shuffle(names)
    shelters = []
    for n, hub in enumerate(hubs):
        kinds = ["women"] * women[n] + ["family"] * family[n] + ["mixed"] * mixed[n]
        kinds = (kinds + ["men"] * per_hub[n])[:per_hub[n]]
        average = BEDS * IN_SHELTERS[n] / sum(IN_SHELTERS) / per_hub[n]
        for kind in kinds:
            shelters.append(dict(name=names.pop(), area=hub["name"], hub=hub, who=kind, beds=max(10, min(250, round(average * rnd.uniform(.55, 1.45) / 10) * 10)),
                                 lat=round(hub["lat"] + rnd.uniform(-.016, .016), 4), lng=round(hub["lng"] + rnd.uniform(-.012, .012), 4)))
    gate = hubs[2]
    demo = [dict(name="Lantern House", area=gate["name"], hub=gate, who="mixed", beds=40, lat=28.6660, lng=77.2260),
            dict(name="Marigold House", area=gate["name"], hub=gate, who="women", beds=36, lat=28.6672, lng=77.2268)]
    here = [s for s in shelters if s["hub"] is gate]
    for d in demo:                                                     # they take the place of two others, so there are still 197
        shelters.remove(next(s for s in here if s["who"] == d["who"] and s in shelters) if any(s["who"] == d["who"] for s in here) else here[-1])
    shelters = demo + shelters
    for n, s in enumerate(shelters, 1):
        s.update(drop_id=f"place-{n:03d}", adults=[], uncarded=[0, 0, 0, 0])

    def can_stay(sex, children, who):
        return who == "mixed" or (who == "men" and sex == "men" and not children) or (who == "women" and sex == "women") or (who == "family" and children)

    def near(shelter, adults, ages):
        sexes = {a[0] for a in adults}
        fit = [s for s in shelters if s is not shelter and all(can_stay(x, bool(ages) or len(sexes) > 1, s["who"]) for x in sexes)]
        local = [s for s in fit if s["hub"] is shelter["hub"]]
        return local * 3 + fit if len(local) < 6 else local + rnd.sample(fit, min(len(fit), max(2, len(local) // 2)))
    pools = {}

    def live(shelter, kind, **k):
        adults, ages = folk.household(kind)
        key = (shelter["drop_id"], kind)
        pools.setdefault(key, near(shelter, adults, ages))
        hospital = .3 if shelter["area"] == "Lajpat Nagar" else .02
        return folk.add(shelter, pools[key], adults, ages, hospital=hospital, **k), adults, ages

    def put(shelter, cards):
        shelter["adults"] += cards

    # ---- tonight ----
    story(folk, shelters, put)
    fills = {s["drop_id"]: rnd.uniform(.35, 1) for s in shelters}
    for n, hub in enumerate(hubs):
        mine = [s for s in shelters if s["hub"] is hub]
        goal = 6700 * IN_SHELTERS[n] / sum(IN_SHELTERS) / sum(s["beds"] * fills[s["drop_id"]] for s in mine)
        for s in mine:
            target = {"Lantern House": 40, "Marigold House": 27}.get(s["name"]) or round(min(s["beds"] * 1.0, s["beds"] * fills[s["drop_id"]] * goal) * min(1, scale))
            heads = sum(1 + c["children"] for c in s["adults"])
            while heads < target:
                kind = s["who"] if s["who"] != "mixed" else rnd.choices(("men", "women"), (74, 26))[0]
                if rnd.random() < .12 and s["name"] != "Lantern House":   # people who would rather not have a card are only a number
                    adults, ages = folk.household(kind)
                    if heads + len(adults) + len(ages) > target:
                        adults, ages = [("women" if s["who"] in ("women", "family") else "men", 30, "")], []
                    for sex, years, _ in adults:
                        s["uncarded"][2 if years >= 60 else 1] += 1
                        s["uncarded"][3] += sex == "women"
                    s["uncarded"][0] += len(ages)
                    heads += len(adults) + len(ages)
                    continue
                cards, adults, ages = live(s, kind)
                if heads + len(adults) + len(ages) > target:              # no room for all of them: one person instead
                    for c in cards:
                        folk.rows.remove(c)
                    single = "women" if s["who"] in ("women", "family") else "men"
                    cards = folk.add(s, pools.setdefault((s["drop_id"], single), near(s, [(single, 30, "")], [])), [(single, folk.years(), folk.name(single))], [])
                    adults, ages = [1], []
                put(s, cards)
                heads += len(adults) + len(ages)
    # Some families are split tonight: the mother and children in a women's shelter, the father in a men's one.
    mothers = [c for s in shelters if s["who"] == "women" for c in s["adults"] if c["children"] and not c["family_id"]]
    for m in mothers[::3]:
        hub = shelters[int(m["shelter_id"][-3:]) - 1]["hub"]
        father = next((c for s in shelters if s["hub"] is hub and s["who"] == "men" for c in s["adults"] if not c["family_id"] and 0 <= c["years"] - m["years"] <= 9), None)
        if father:
            for c in (m, father):
                c.update(family_id=m["person_id"], family_adults=2)

    for s in shelters:
        cards, (kids, grown, old, ladies) = s["adults"], s["uncarded"]
        people = (kids + sum(c["children"] for c in cards), grown + sum(c["age"] == "adult" for c in cards), old + sum(c["age"] == "senior" for c in cards))
        heads, who, first = sum(people), s["who"], s["name"] in ("Lantern House", "Marigold House")
        condition = {"Lantern House": "damaged", "Marigold House": "heated"}.get(s["name"]) or rnd.choice(("heated", "sound", "sound", "damaged"))
        hours = {"Lantern House": 20, "Marigold House": 3}.get(s["name"]) or rnd.choices((1, 3, 6, 12, 20, 31), (4, 5, 4, 3, 2, 3))[0]
        facts = dict(heater=condition == "heated", toilet=rnd.random() > .2, female_guard=who in ("women", "family") or rnd.random() > .7,
                     lockers=rnd.random() > .6, parking=rnd.random() > .5, womens_room=who == "mixed" and rnd.random() > .3)
        if first:
            facts.update(toilet=who == "women", lockers=who == "women", womens_room=who == "mixed", female_guard=who == "women")
        add(s["name"], s["area"], "shelter", s["hub"]["hub_id"], s["lat"], s["lng"], people, 7 if s["name"] == "Lantern House" else round(heads * rnd.uniform(.5, .92)),
            condition, f"{s['name']}, {s['area']} (invented address)", hours, verified=rnd.random() > .25, women=ladies + sum(c["stays"] == "women" for c in cards),
            beds_total=s["beds"], free_beds=s["beds"] - heads, held=0, beds_at=now - hours * HOUR, shelter_for=who, turned_away=0,
            said_no={k: rnd.randint(1, 4) for k in ("theft", "dirty", "belongings", "too_far", "unsafe") if rnd.random() < .12}, **facts)

    # ---- everyone else who has had a card in the past year ----
    count = sum(1 + c["children"] for c in folk.rows)
    chances = [s["beds"] for s in shelters]
    while count < size:
        s = rnd.choices(shelters, chances)[0]
        kind = s["who"] if s["who"] != "mixed" else rnd.choices(("men", "women", "family"), (60, 25, 15))[0]
        cards, adults, ages = live(s, kind, status="out", ended=now - int(rnd.triangular(1.2, 355, 60) * DAY))
        count += len(adults) + len(ages)

    spread = random.Random(9)

    def around(n, hub):                                                # a little way off, on the hub's own side of the river
        side = spread.uniform(.002, .02)
        return round(hub["lat"] + spread.uniform(-.018, .018), 4), round(hub["lng"] + (side if HUBS[n][5] else -side), 4)
    for n, hub in enumerate(hubs):
        for k, kind in enumerate(HOMES[:2] if n % 3 else HOMES):
            many = rnd.randint(18, 60)
            people = {0: (many, 3, 0), 1: (0, 3, many), 2: (many, 2, 0)}[k]
            add(f"{kind}, {hub['name']} {'ABC'[k]}", hub["name"], "home", hub["hub_id"], *around(n, hub), people,
                round(sum(people) * rnd.uniform(.5, .9)), rnd.choice(("heated", "sound", "damaged")),
                f"{kind} near {hub['name']} (invented address)", rnd.randint(1, 20))
        for k, spot in enumerate(("bus shelter", "closed shop fronts", "park wall")):      # small groups volunteers have reported
            many = rnd.randint(5, 10)
            kids = rnd.choice((0, 0, 1, 2))
            add(f"Small group, {hub['name']} {k + 1}", hub["name"], "street", hub["hub_id"], *around(n, hub), (kids, many - kids - 1, 1), rnd.randint(0, 2),
                rnd.choice(("roofed", "open")), f"By the {spot}, {hub['name']} (invented spot)", rnd.uniform(1, 9))

    for line in (Path(__file__).parent / "street_areas.txt").read_text().split("\n"):
        if not line.strip():
            continue
        side, places = line.split("|")
        for row in places.strip().split(";"):
            name, count, lat, lng = row.rsplit(",", 3)
            lat, lng, many = float(lat), float(lng), math.ceil(float(count))
            children, seniors = round(many * rnd.uniform(.12, .28)), round(many * rnd.uniform(.04, .11))
            transit = any(w in name for w in ("Metro", "Terminal"))
            add(name, name, "transit" if transit else "street", nearest(dict(lat=lat, lng=lng), side == "E"), lat, lng,
                (children, many - children - seniors, seniors), round(many * (rnd.uniform(.5, .85) + luck[nearest(dict(lat=lat, lng=lng), side == "E")])),
                rnd.choice(("roofed", "open")), f"Near the main crossing, {name} (invented spot)", rnd.uniform(1, 16))

    for n, (h, spec) in enumerate(zip(hubs, HUBS)):
        stock, wash = {}, {}
        for i in ITEMS:
            held = round(SPACE[i] * min(1, max(.04, spec[4] + rnd.uniform(-.16, .16))))
            wash[i] = round(held * rnd.uniform(0, .2))
            stock[i] = held - wash[i]
        h.update(stock=stock, wash=wash, space=SPACE, version=1)
        ledger.append(dict(entry_id=f"{time.time_ns():020d}-seed{n:02d}", at=now, kind="DONATED", actor="opening stock", hub_id=h["hub_id"],
                           items={i: stock[i] + wash[i] for i in ITEMS}, change=1, run_id="", drop_id="", note="", version=1))

    # ---- the past month's moves and checks, so the pages are not empty ----
    log = random.Random(3)
    moves = [dict(move_id=f"old-move-{i:04d}", kind="move", status="ARRIVED", by="system", by_name="", by_role="shelter", from_id="", from_name=a["name"], to_id=b["drop_id"],
                  to_name=b["name"], to_women_only=b["who"] == "women", men=0, women=1, children=0, seniors=0, extra={"men": 0, "women": 1, "children": 0}, people=[],
                  needs=[], at=now - log.randint(1, 30) * DAY, hold_until=0, arrive_by=0, arrived=log.choice((1, 1, 1, 2, 3)), version=1)
             for i, (a, b) in enumerate(zip(log.choices(shelters, k=140), log.choices(shelters, k=140)))]
    checks = [dict(check_id=f"old-check-{i:04d}", person_id="", reason=log.choice(("no_show", "medicine", "missed_visit", "not_seen")), status="CLOSED", hub_id=s["hub"]["hub_id"],
                   shelter_id=s["drop_id"], shelter_name=s["name"], opened_at=now - log.randint(2, 30) * DAY, opened_by="system", volunteer="", volunteer_name="",
                   outcome=log.choices(("safe", "moved_on", "not_found", "worried"), (62, 22, 13, 3))[0], told=True, version=1) for i, s in enumerate(log.choices(shelters, k=46))]
    for c in checks:
        c["police_told"] = c["outcome"] == "worried"
    checks.append(dict(check_id=RAJU_CHECK, person_id="M9RK6B3T", reason="no_show", status="ASKED", hub_id="kashmere-gate", shelter_id="place-001", shelter_name="Lantern House",
                       opened_at=now - 5 * HOUR, opened_by="system", asked_at=now - HOUR, volunteer="", volunteer_name="", outcome="", told=False, version=1))
    # ---- five weeks of made-up handovers, for the forecast: more on colder nights, and creeping up as winter sets in ----
    past, cold = random.Random(21), [1 + .22 * math.sin(d / 4.1) + .008 * d for d in range(35)]
    demand = {h["hub_id"]: [max(0, round((14 + heads / 60) * c * past.uniform(.82, 1.18))) for c in cold] for h, heads in zip(hubs, IN_SHELTERS)}
    # ---- two bookings, so the pages are not empty ----
    midnight = (now + 19800) // DAY * DAY - 19800
    pickups = [dict(pickup_id=f"22222222-0000-4000-8000-00000000000{n}", ref=ref, hub_id="kashmere-gate", kind=kind, how="collect", status="OPEN", items=box, used=used, from_id=who,
                    start=midnight + DAY + a * HOUR, end=midnight + DAY + b * HOUR, volunteer="", volunteer_name="", at=now, delete_after=now + 9 * DAY, name=name, phone=phone, place=place, version=1)
               for n, (ref, kind, box, used, who, a, b, name, phone, place) in enumerate([
                   ("K4TW9P", "donor", {"blanket": 12, "am": 6}, True, "", 9, 12, "Nisha", "00000 00000", "12 Example Lane, near the school (invented address)"),
                   ("M7XC3R", "donor", {"c37": 8, "c813": 5}, False, "", 16, 20, "Arjun", "00000 00000", "Flat 4, Sample Apartments (invented address)")], 1)]
    return {"PICKUPS": pickups, "HUBS": hubs, "DROPS": drops, "PRIVATE": private, "LEDGER": ledger, "PEOPLE": folk.rows, "MOVES": moves, "CHECKS": checks,
            "META": [summarise(folk.rows, now), {"meta_id": "demo", "format": FORMAT},
                     {"meta_id": "demand", "last": (now + 19800) // DAY - 1, "hubs": demand}]}


RAJU_CHECK = "11111111-0000-4000-8000-000000000001"


def story(folk, shelters, put):
    """The few people the demo follows by name. Also invented."""
    now, lantern, marigold = folk.now, shelters[0], shelters[1]
    elsewhere = [s for s in shelters if s["hub"] is lantern["hub"] and s["who"] == "men"][:2]

    def person(card, name, shelter, stays, years, needs=(), kids=(), seen=2, visits=(3,), status="here", looks="", spot="", contact=("", "", False), check="", leave_in=0, size=""):
        times = [now - int(v * DAY) for v in visits]
        ends = [t - DAY for t in times[1:]] + [0 if status == "here" else now - int(seen * HOUR)]
        places = [elsewhere[n % 2] if n % 3 == 1 and elsewhere and stays == "men" else shelter for n in range(len(times))]
        places[-1] = shelter
        folk.used.add(card)
        row = dict(person_id=card, name=name, shelter_id=shelter["drop_id"], shelter_name=shelter["name"], stays=stays, years=years, age="senior" if years >= 60 else "adult",
                   needs=sorted(needs), child_ages=list(kids), children=len(kids), last_seen=now - int(seen * HOUR), visits=times, since=times[-1], status=status, looks=looks,
                   usual_spot=spot, dont_look=False, check_id=check, size=size, contact=dict(name=contact[0], phone=contact[1], safe=contact[2]), counted=status == "here",
                   family_id="", family_adults=1, leave_by=now + leave_in * DAY if leave_in else 0, delete_after=now + 365 * DAY, version=1,
                   history=[{"shelter": p["name"], "area": p["area"], "from": a, "to": b} for p, a, b in zip(places, times, ends)])
        folk.rows.append(row)
        if status == "here":
            put(shelter, [row])
        return row
    person("K7MX2P4Q", "Kanta", lantern, "women", 67, ("no_stairs",), visits=(4,), looks="Grey shawl, walks with a stick", spot="Outside the temple lane", size="am")
    person("R3WH8T6N", "Suresh", lantern, "men", 41, ("medicine_daily",), seen=31, visits=(40, 9), looks="Tall, red cap", spot="Cycle stand by the crossing", size="al")
    person("B5QY9C2F", "Bablu", lantern, "men", 29, seen=70 * 24, visits=(190, 158, 129, 98, 72), status="out", looks="Short, carries a blue bag",
           spot="Tea stall near the bus stand", contact=("Sister", "00000 00000", True))
    geeta = person("N8DV4K7R", "Geeta", lantern, "women", 31, ("doctor_due",), (4, 7), visits=(2,), leave_in=1, looks="Green sari, two small children", size="as")
    mohan = person("P4KT9W3D", "Mohan", lantern, "men", 35, visits=(2,), leave_in=1, looks="Moustache, brown shawl", size="am")
    for p in (geeta, mohan):
        p.update(family_id="N8DV4K7R", family_adults=2)
    person("T6JP3X9M", "", lantern, "men", 63, ("near_hospital", "wheelchair"), visits=(12,), looks="Uses a wheelchair")
    person("H2CF7W5Y", "Imran", lantern, "men", 24, ("health_worker",), visits=(6,), leave_in=2, size="am")
    person("M9RK6B3T", "Raju", lantern, "men", 38, seen=9, visits=(25, 1), status="out", looks="Thin, grey jacket, limps slightly", spot="Steps by the old bridge", check=RAJU_CHECK)
    person("Q4NG8H2D", "Salma", marigold, "women", 28, (), (3,), visits=(15,), leave_in=5)
    person("W7YT5P6C", "Devi", marigold, "women", 71, ("medicine_daily",), visits=(30,))
