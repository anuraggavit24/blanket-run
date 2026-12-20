"""Things coming in: donors booking a time, and shelters giving back what they no longer need.

A donor needs no account. Their name, phone and address go only to the volunteer who takes the pickup and
to the hub, and are wiped the moment the hub has counted the items in, or a week after the booked time.
"""
import secrets
import uuid

import store
from allocator import ITEMS
from store import Problem, atomic, create, entry, get, must, now, save, scan, text, whole

INDIA = 19800                                                    # seconds ahead of UTC
SLOTS = {"morning": (9, 12), "afternoon": (12, 16), "evening": (16, 20)}
DAYS_AHEAD = 7
LATE = 2 * 3600                                                  # after the booked time, before it counts as missed
MOST = {"hub": 25, "volunteer": 3}                               # open bookings for a hub, pickups in one volunteer's hands
PRIVATE = ("name", "phone", "place")


def _when(body):
    if body.get("slot") not in SLOTS:
        raise Problem("Choose a time.")
    day = whole(body.get("day"), "Day", 0, DAYS_AHEAD)
    midnight = (now() + INDIA) // store.DAY * store.DAY - INDIA + day * store.DAY
    start, end = (midnight + h * 3600 for h in SLOTS[body["slot"]])
    if end <= now() + 1800:
        raise Problem("That time has passed, or is too soon. Choose a later one.")
    return start, end


def _items(box, least=1, most=500):
    if not isinstance(box, dict) or set(box) - set(ITEMS):
        raise Problem("Choose what to give.")
    box = {i: whole(q, ITEMS[i], 0, most) for i, q in box.items() if q}
    if not least <= sum(box.values()) <= most:
        raise Problem(f"Enter how many, from {least} to {most} in all.")
    return box


def _open(hub_id, **more):
    start, end = more["start"], more["end"]
    return {"pickup_id": str(uuid.uuid4()), "ref": "".join(secrets.choice("23456789ABCDEFGHJKMNPQRSTUVWXYZ") for _ in range(6)), "hub_id": hub_id,
            "status": "OPEN", "volunteer": "", "volunteer_name": "", "at": now(), "delete_after": end + 7 * store.DAY, **more, "start": start, "end": end}


def donate(body):
    """The public form. how = collect (a volunteer comes) or bring (they come to the hub)."""
    start, end = _when(body)
    box, how, hub = _items(body.get("items")), body.get("how"), must("HUBS", body.get("hub_id"), "hub")
    if how not in ("collect", "bring"):
        raise Problem("Choose whether to bring them or have them collected.")
    who = {"name": text(body.get("name"), "Your name", 1, 60), "phone": "", "place": ""}
    if how == "collect":
        who.update(phone=text(body.get("phone"), "Phone", 10, 16), place=text(body.get("place"), "Address", 8, 200))
        if not all(c.isdigit() or c in "+- " for c in who["phone"]):
            raise Problem("That phone number has letters in it.")
    waiting = sum(p["hub_id"] == hub["hub_id"] and p["kind"] == "donor" and p["status"] in ("OPEN", "TAKEN", "COMING") for p in rows())
    if waiting >= MOST["hub"]:
        raise Problem("This hub has all the bookings it can handle right now. Choose another hub or try tomorrow.", 409)
    p = _open(hub["hub_id"], kind="donor", items=box, used=body.get("used") is True, start=start, end=end, from_id="", how=how, **who)
    p["status"] = "OPEN" if how == "collect" else "COMING"
    return atomic(lambda: ([create("PICKUPS", p)], {"ref": p["ref"], "hub": hub["name"], "start": start, "end": end}))


def give_back(me, body):
    """A shelter has more than it needs, usually at the end of winter. A volunteer collects it and it is washed."""
    start, end = _when(body)
    box, shelter = _items(body.get("items")), must("DROPS", me["scope"], "shelter")
    if any(p["from_id"] == me["scope"] and p["status"] in ("OPEN", "TAKEN") for p in rows()):
        raise Problem("You already have a pickup booked. Wait for that one first.", 409)
    p = _open(shelter["hub_id"], kind="shelter", items=box, used=True, start=start, end=end, from_id=me["scope"], how="collect",
              name=shelter["name"], phone="", place=(get("PRIVATE", me["scope"]) or {}).get("place", ""))
    return atomic(lambda: ([create("PICKUPS", p)], {"ref": p["ref"]}))


def a_pickup(pickup_id):
    p = must("PICKUPS", pickup_id, "pickup")
    if p["kind"] == "desk":
        raise Problem("That pickup does not exist.", 404)
    return p


def take(me, pickup_id):
    def build():
        p = a_pickup(pickup_id)
        if p["status"] != "OPEN" or p["end"] <= now():
            raise Problem("Someone else has taken this one.", 409)
        desk = get("PICKUPS", f"DESK#{me['user']}") or {"pickup_id": f"DESK#{me['user']}", "kind": "desk", "open": []}
        still = [i for i in desk["open"] if (get("PICKUPS", i) or {}).get("volunteer") == me["user"] and get("PICKUPS", i)["status"] == "TAKEN"]
        if len(still) >= MOST["volunteer"]:
            raise Problem(f"You already have {len(still)} pickups. Bring those in first.", 409)
        desk["open"] = still + [pickup_id]
        p.update(status="TAKEN", volunteer=me["user"], volunteer_name=me["name"])
        return [save("PICKUPS", p), save("PICKUPS", desk) if "version" in desk else create("PICKUPS", desk)], {"hub_id": p["hub_id"], "total": sum(p["items"].values())}
    return atomic(build)


def put_back(me, pickup_id):
    def build():
        p = a_pickup(pickup_id)
        if p["volunteer"] != me["user"] or p["status"] != "TAKEN":
            raise Problem("That is not your pickup.", 403)
        p.update(status="OPEN", volunteer="", volunteer_name="")
        return [save("PICKUPS", p)], {"ok": True}
    return atomic(build)


def _for_hub(me, pickup_id):
    p = a_pickup(pickup_id)
    if p.get("hub_id") != me["scope"]:
        raise Problem("That pickup is for a different hub.", 403)
    if p["status"] in ("DONE", "CANCELLED"):
        raise Problem("This is already finished.", 409)
    return p


def count_in(me, pickup_id, box):
    """The hub counts what really came. Used items, and everything from a shelter, go to washing first."""
    box = _items(box, 1, 1000)

    def build():
        p, hub = _for_hub(me, pickup_id), get("HUBS", me["scope"])
        for i, q in box.items():
            store.add(hub["wash" if p["used"] else "stock"], i, q)
        said, came = sum(p["items"].values()), sum(box.values())
        p.update(status="DONE", received=box, **dict.fromkeys(PRIVATE, ""))
        note = "needs washing" if p["used"] else ""
        return [save("HUBS", hub), save("PICKUPS", p), entry("GIVEN_BACK" if p["kind"] == "shelter" else "DONATED", me["user"], me["scope"], box, 1,
                note=", ".join(filter(None, (note, f"{said} were promised" if said != came else ""))))], {"total": came}
    return atomic(build)


def cancel(me, pickup_id):
    def build():
        p = _for_hub(me, pickup_id)
        p.update(status="CANCELLED", **dict.fromkeys(PRIVATE, ""))
        return [save("PICKUPS", p)], {"ok": True}
    return atomic(build)


def again(me, pickup_id):
    """Nobody came. The hub has agreed a new day with them, at the same time."""
    def build():
        p = _for_hub(me, pickup_id)
        if p["status"] != "MISSED":
            raise Problem("This one has not been missed.", 409)
        days = (now() - p["start"]) // store.DAY + 1
        p.update(status="OPEN" if p["how"] == "collect" else "COMING", start=p["start"] + days * store.DAY, end=p["end"] + days * store.DAY,
                 delete_after=p["end"] + (days + 7) * store.DAY, volunteer="", volunteer_name="")
        return [save("PICKUPS", p)], {"ok": True}
    return atomic(build)


def notice_missed():
    """Once a minute: a booked time has gone by and nothing was counted in. The hub is shown it."""
    def miss(row):
        def build():
            p = get("PICKUPS", row["pickup_id"])
            if not p or p["status"] != row["status"] or p["end"] != row["end"]:
                return [], False
            p["status"] = "MISSED"
            return [save("PICKUPS", p)], True
        return atomic(build)
    late = [p for p in rows() if p["status"] in ("OPEN", "TAKEN", "COMING") and p["end"] + (0 if p["status"] == "OPEN" else LATE) <= now()]
    return store.each(late, miss, "missed pickup")


def rows():
    return [p for p in scan("PICKUPS") if p["kind"] != "desk"]


SHOW = ("pickup_id", "kind", "how", "items", "used", "start", "end", "status")


def for_volunteer(user, hub_names):
    """Before it is taken: which hub, what and when. After: where, and who to ask for."""
    found = sorted(rows(), key=lambda p: p["start"])
    return {"open": [{**{k: p[k] for k in SHOW}, "hub": hub_names[p["hub_id"]], "hub_id": p["hub_id"]} for p in found if p["status"] == "OPEN" and p["end"] > now()][:20],
            "mine": [{**{k: p[k] for k in (*SHOW, *PRIVATE, "ref")}, "hub": hub_names[p["hub_id"]]} for p in found if p["volunteer"] == user and p["status"] == "TAKEN"]}


def for_hub(hub_id):
    return [{k: p[k] for k in (*SHOW, "name", "phone", "ref", "volunteer_name")} for p in sorted(rows(), key=lambda p: p["start"])
            if p["hub_id"] == hub_id and p["status"] not in ("DONE", "CANCELLED")]


def for_shelter(drop_id):
    return [{k: p[k] for k in (*SHOW, "volunteer_name", "ref")} for p in rows() if p["from_id"] == drop_id and p["status"] in ("OPEN", "TAKEN", "MISSED")]


def season(on):
    """The admin's switch for the end of winter: shelters are asked what they can give back."""
    if not isinstance(on, bool):
        raise Problem("Choose yes or no.")
    store.note({"meta_id": "season", "ending": on})
    return {"ok": True}
