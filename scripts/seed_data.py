"""The demo network.

Real and public: the 194 street areas with their head counts, from the Housing and Land Rights
Network's Winter Plan (October 2024), in street_areas.txt. Hub positions are our own proposal.
Invented: every shelter, home, hostel, person, address, stock level, need and condition.
"""
import math
import random
import time
from pathlib import Path

from allocator import ITEMS, km

#        id               name              lat      lng      how full  east of the Yamuna
HUBS = [("narela", "Narela", 28.848, 77.100, .84, False), ("azadpur", "Azadpur", 28.715, 77.172, .17, False),
        ("kashmere-gate", "Kashmere Gate", 28.667, 77.2285, .66, False), ("azad-market", "Azad Market", 28.662, 77.213, .47, False),
        ("ajmeri-gate", "Ajmeri Gate", 28.6433, 77.2272, .14, False), ("karol-bagh", "Karol Bagh", 28.6487, 77.186, .52, False),
        ("tagore-garden", "Tagore Garden", 28.6437, 77.113, .74, False), ("janakpuri", "Janakpuri", 28.6155, 77.0855, .91, False),
        ("lajpat-nagar", "Lajpat Nagar", 28.568, 77.243, .43, False), ("vasant-kunj", "Vasant Kunj", 28.529, 77.150, .96, False),
        ("dilshad-garden", "Dilshad Garden", 28.6775, 77.318, .56, True), ("krishna-nagar", "Krishna Nagar", 28.660, 77.283, .27, True)]
SPACE = {"blanket": 600, "c02": 60, "c37": 90, "c813": 90, "as": 120, "am": 180, "al": 150}
FIRST = "Neem Banyan Lotus Peepal River Courtyard Mango Sparrow Copper Terrace Jasmine Orchard".split()
LAST = "House Hall Ashray Shelter Yard Point".split()
HOMES = ("Children's home", "Elders' home", "Hostel")

# username, shown name, role, what they look after
USERS = [("demo-admin", "Meera", "admin", "-"), ("demo-asha", "Asha", "volunteer", "-"), ("demo-ravi", "Ravi", "volunteer", "-"),
         ("demo-hub", "Kashmere Gate hub", "hub", "kashmere-gate"), ("demo-safety", "Farida", "safety", "kashmere-gate"),
         ("demo-shelter", "Lantern House", "shelter", "place-001"), ("demo-shelter-2", "Marigold House", "shelter", "place-002")]
ROLES = ("admin", "volunteer", "hub", "safety", "shelter")


def rows():
    """Returns {table: [rows]} ready to write. The same network every time, except for the clock."""
    now, rnd = int(time.time()), random.Random(12)
    hour, day = 3600, 86400
    hubs = [dict(hub_id=i, name=n, lat=a, lng=b) for i, n, a, b, _, _ in HUBS]
    drops, private, ledger = [], [], []
    luck = {h["hub_id"]: rnd.uniform(-.2, .12) for h in hubs}          # some areas have been helped more than others

    def nearest(point, east):
        return min((h for h, spec in zip(hubs, HUBS) if spec[5] == east), key=lambda h: km(h, point))["hub_id"]

    def add(name, area, kind, hub_id, lat, lng, people, covered, condition, place, hours, verified=True, **more):
        children, adults, seniors = people
        size = sum(people)
        need = {"blanket": size - covered, "c02": round(children * .12), "c37": round(children * .2), "c813": round(children * .22),
                "as": round(adults * .05), "am": round(adults * .13), "al": round(adults * .08)}
        drop_id = f"place-{len(drops) + 1:03d}"
        drops.append(dict(drop_id=drop_id, name=name, area=area, type=kind, hub_id=hub_id, lat=lat, lng=lng, children=children,
                          adults=adults, seniors=seniors, covered=covered, condition=condition, verified=verified,
                          need={i: q for i, q in need.items() if q or i == "blanket"}, incoming={}, given={},
                          last_checked=now - int(hours * hour), version=1, **more))
        private.append(dict(drop_id=drop_id, place=place, contact="", version=1))

    def shelter(name, hub, people, women, beds, free, who, condition, hours, covered=None, **more):
        lat, lng = hub["lat"] + rnd.uniform(-.014, .014), hub["lng"] + rnd.uniform(-.011, .011)
        facts = dict(heater=condition == "heated", toilet=rnd.random() > .2, female_guard=who in ("women", "family") or rnd.random() > .7,
                     lockers=rnd.random() > .6, parking=rnd.random() > .5, womens_room=who == "mixed" and rnd.random() > .3)
        facts.update(more)
        add(name, hub["name"], "shelter", hub["hub_id"], round(lat, 4), round(lng, 4), people, round(sum(people) * rnd.uniform(.45, .85)) if covered is None else covered,
            condition, f"{name}, {hub['name']} (invented address)", hours, verified=rnd.random() > .25, women=women, beds_total=beds,
            free_beds=free, held=0, beds_at=now - int(hours * hour), shelter_for=who, turned_away=0, said_no={}, **facts)

    gate = hubs[2]
    shelter("Lantern House", gate, (3, 31, 6), 8, 40, 0, "mixed", "damaged", 20, covered=7, womens_room=True, toilet=False, female_guard=False, lockers=False)
    shelter("Marigold House", gate, (6, 17, 4), 21, 36, 9, "women", "heated", 3, toilet=True, lockers=True)
    names = [f"{a} {b}" for b in LAST for a in FIRST]
    for n, hub in enumerate(hubs):
        for k, who in enumerate(("men", "mixed", "family", "men", "women" if n % 2 else "mixed")):
            beds = rnd.choice((20, 30, 40, 60))
            size = round(beds * rnd.uniform(.35, 1))
            children = round(size * rnd.uniform(.1, .3)) if who in ("family", "women") else 0
            seniors = round(size * rnd.uniform(.08, .25))
            adults = size - children - seniors
            women = {"men": 0, "women": adults + seniors, "family": (adults + seniors) // 2, "mixed": round(size * rnd.uniform(.1, .35))}[who]
            shelter(names.pop(0), hub, (children, adults, seniors), women, beds, beds - size, who,
                    rnd.choice(("heated", "sound", "sound", "damaged")), rnd.choice((2, 4, 7, 20, 31)))
        for k, kind in enumerate(HOMES[:2] if n % 3 else HOMES):
            size = rnd.randint(18, 60)
            people = {0: (size, 3, 0), 1: (0, 3, size), 2: (size, 2, 0)}[k]
            add(f"{kind}, {hub['name']} {'ABC'[k]}", hub["name"], "home", hub["hub_id"], hub["lat"], hub["lng"], people,
                round(sum(people) * rnd.uniform(.5, .9)), rnd.choice(("heated", "sound", "damaged")),
                f"{kind} near {hub['name']} (invented address)", rnd.randint(1, 20))

    for line in (Path(__file__).parent / "street_areas.txt").read_text().split("\n"):
        if not line.strip():
            continue
        side, places = line.split("|")
        for row in places.strip().split(";"):
            name, count, lat, lng = row.rsplit(",", 3)
            lat, lng, size = float(lat), float(lng), math.ceil(float(count))
            children, seniors = round(size * rnd.uniform(.08, .2)), round(size * rnd.uniform(.08, .2))
            transit = any(w in name for w in ("Metro", "Terminal"))
            add(name, name, "transit" if transit else "street", nearest(dict(lat=lat, lng=lng), side == "E"), lat, lng,
                (children, size - children - seniors, seniors), round(size * (rnd.uniform(.5, .85) + luck[nearest(dict(lat=lat, lng=lng), side == "E")])),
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

    # ---- invented people with cards, all at the two demo shelters ----
    def person(card, name, shelter_id, stays, age="adult", needs=(), children=0, seen=2, visits=(3,), status="here", looks="", spot="",
               contact=("", "", False), dont_look=False, check="", leave_in=0, size=""):
        return dict(person_id=card, name=name, shelter_id=shelter_id, shelter_name=drops[int(shelter_id[-3:]) - 1]["name"], stays=stays, age=age,
                    needs=sorted(needs), children=children, last_seen=now - int(seen * hour), visits=[now - int(v * day) for v in visits],
                    since=now - int(visits[-1] * day), status=status, looks=looks, usual_spot=spot, dont_look=dont_look, check_id=check, size=size,
                    contact=dict(name=contact[0], phone=contact[1], safe=contact[2]), leave_by=now + leave_in * day if leave_in else 0,
                    delete_after=now + 365 * day, version=1)
    a, b = "place-001", "place-002"
    cards = [
        person("K7MX2P4Q", "Kanta", a, "women", "senior", ("no_stairs",), visits=(4,), looks="Grey shawl, walks with a stick", spot="Outside the temple lane", size="am"),
        person("R3WH8T6N", "Suresh", a, "men", needs=("medicine_daily",), seen=31, visits=(40, 9), looks="Tall, red cap", spot="Cycle stand by the crossing", size="al"),
        person("B5QY9C2F", "Bablu", a, "men", seen=80 * 24, visits=(200, 168, 139, 108, 82), status="out", looks="Short, carries a blue bag", spot="Tea stall near the bus stand",
               contact=("Sister", "00000 00000", True)),
        person("N8DV4K7R", "Geeta", a, "women", children=2, needs=("doctor_due",), visits=(2,), leave_in=1, looks="Green sari, two small children", size="as"),
        person("T6JP3X9M", "", a, "men", "senior", ("near_hospital", "wheelchair"), visits=(12,), looks="Uses a wheelchair"),
        person("H2CF7W5Y", "Imran", a, "men", needs=("health_worker",), visits=(6,), leave_in=2, size="am"),
        person("M9RK6B3T", "Raju", a, "men", seen=9, visits=(25, 1), status="out", looks="Thin, grey jacket, limps slightly", spot="Steps by the old bridge", check="11111111-0000-4000-8000-000000000001"),
        person("Q4NG8H2D", "Salma", b, "women", children=1, visits=(15,), leave_in=5),
        person("W7YT5P6C", "Devi", b, "women", "senior", ("medicine_daily",), visits=(30,))]
    checks = [dict(check_id="11111111-0000-4000-8000-000000000001", person_id="M9RK6B3T", reason="no_show", status="ASKED", hub_id="kashmere-gate",
                   shelter_id=a, shelter_name="Lantern House", opened_at=now - 5 * hour, opened_by="system", volunteer="", volunteer_name="", outcome="", version=1)]
    return {"HUBS": hubs, "DROPS": drops, "PRIVATE": private, "LEDGER": ledger, "PEOPLE": cards, "CHECKS": checks}
