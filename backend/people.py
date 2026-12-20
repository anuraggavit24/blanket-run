"""Beds, moves between shelters, person cards and safety checks.

Rules this file enforces, whatever the website shows:
  * A card is opened only by the shelter the person is staying at, or by the hub's
    safety person while a check on them is open. Every opening is written down.
  * Volunteers never receive a name, a description or a place to look.
  * A card says what someone needs, never an illness. There is no box for one.
  * Children have no card and no name: only their ages, on a parent's card. They are never moved alone.
"""
import os
import secrets
import uuid

import allocator
import notify
import store
from allocator import people_in
from store import Problem, atomic, create, get, must, now, save, scan, text, whole

HOLD_MINUTES = int(os.environ.get("HOLD_MINUTES", "60"))         # for the other shelter to answer
ARRIVE_MINUTES = int(os.environ.get("ARRIVE_MINUTES", "180"))    # then someone starts asking where they are
BED_COUNT_HOURS = 24
CHECK_HOURS = 3                                                  # a volunteer has this long before someone else is asked
OPEN_REQUESTS = {"volunteer": 2, "shelter": 10}                  # so one account cannot hold a city's beds
GROUP = {"volunteer": 6, "shelter": 50}
KEEP_DAYS = 365
NEAR_KM = 3
DAY = 86400

NEEDS = ("medicine_daily", "doctor_due", "no_stairs", "wheelchair", "near_hospital", "health_worker")
SAID_NO = ("theft", "dirty", "belongings", "too_far", "split_family", "unsafe", "other")
REASONS = ("no_show", "medicine", "not_seen", "missed_visit", "worried")
OUTCOMES = ("safe", "moved_on", "not_found", "worried")
CARD = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"                          # no 0/O or 1/I/L


# ---------- beds ----------

def beds_left(d):
    return max(0, d["free_beds"] - d["held"])


def beds_stale(d):
    return d["beds_at"] < now() - BED_COUNT_HOURS * 3600


def read_party(body):
    p = {k: whole(body.get(k, 0), k.capitalize(), 0, 50) for k in ("men", "women", "children")}
    if not sum(p.values()):
        raise Problem("Say how many people need a bed.")
    if not p["men"] + p["women"]:
        raise Problem("Children on their own are never sent to a shelter from here. Call Childline on 1098 now, or 112.")
    return p


def fits(d, party):
    kind = d["shelter_for"]
    if kind == "men":
        return not party["women"] and not party["children"]
    if kind == "women":
        return not party["men"]
    if kind == "family":
        return bool(party["children"] or (party["men"] and party["women"]))
    return not party["women"] or d["womens_room"]                  # mixed


def rank(d, party, km):
    """Sort order. Women: women-only, then family, then where most women are tonight."""
    if not party["women"]:
        return (0, 0, beds_stale(d), km)
    order = ("family", "women", "mixed") if party["children"] or party["men"] else ("women", "family", "mixed")
    place = order.index(d["shelter_for"])
    return (place, -d["women"] if d["shelter_for"] == "mixed" else 0, beds_stale(d), km)


def find_beds(me, body):
    party, size = read_party(body), None
    size = sum(party.values())
    start = must("DROPS", me["scope"] if me["role"] == "shelter" else body.get("near"), "place")
    found = []
    for d in scan("DROPS"):
        if d["type"] != "shelter" or d["drop_id"] == start["drop_id"] or beds_left(d) < size or not fits(d, party):
            continue
        km = allocator.km(start, d)
        if body.get("near_hospital") and km > NEAR_KM:
            continue
        found.append((rank(d, party, km), d["drop_id"], d, km))
    found.sort(key=lambda x: x[:2])
    out = []
    for _, _, d, km in found[:6]:
        hide = d["shelter_for"] == "women" and me["role"] == "volunteer"
        out.append({"drop_id": d["drop_id"], "name": "Women-only shelter" if hide else d["name"],
                    "area": "Place shown once they accept" if hide else d["area"],
                    "km": None if hide else round(km, 1), "shelter_for": d["shelter_for"], "free": beds_left(d),
                    "women": d["women"] if party["women"] and not hide else None, "stale": beds_stale(d), "beds_at": d["beds_at"],
                    **{k: d[k] for k in ("heater", "toilet", "female_guard", "lockers", "parking", "womens_room")}})
    return {"beds": out, "now": now()}


def request_move(me, body):
    """Ask another shelter to take people. Their beds are held while it answers."""
    ids = body.get("people") or []
    if not isinstance(ids, list) or len(ids) > 10 or len(set(map(str, ids))) != len(ids):
        raise Problem("Choose up to 10 people with cards.")
    from_shelter = me["role"] == "shelter"
    if ids and not from_shelter:
        raise Problem("Only a shelter can move someone with a card.", 403)
    if body.get("agreed") is not True:
        raise Problem("Ask them first. Nobody is moved without saying yes.")

    def build():
        desk = get("MOVES", f"DESK#{me['user']}") or {"move_id": f"DESK#{me['user']}", "kind": "desk", "open": []}
        still = [i for i in desk["open"] if (get("MOVES", i) or {}).get("status") in ("REQUESTED", "ACCEPTED")]
        if len(still) >= OPEN_REQUESTS[me["role"]]:
            raise Problem(f"You already have {len(still)} requests open. Finish or cancel one first.", 409)
        people, extra = [], {k: whole(body.get(k, 0), k.capitalize(), 0, 50) for k in ("men", "women", "children")}
        party = dict(extra)
        for pid in ids:
            p = resident(me, pid)
            if p["status"] != "here":
                raise Problem("Someone you chose is already moving.", 409)
            people.append(p)
            party["women" if p["stays"] == "women" else "men"] += 1
            party["children"] += p["children"]
        read_party(party)
        size = sum(party.values())
        if size > GROUP[me["role"]]:
            raise Problem(f"You can ask for up to {GROUP[me['role']]} beds at a time.")
        to = must("DROPS", body.get("to"), "shelter")
        if to["type"] != "shelter" or not fits(to, party) or to["drop_id"] == me["scope"]:
            raise Problem("That shelter is not right for these people.")
        if beds_left(to) < size:
            raise Problem("Those beds have just been taken. Look again.", 409)
        start = must("DROPS", me["scope"] if from_shelter else body.get("near"), "place")
        if from_shelter and people_in(start) < size:
            raise Problem("That is more people than are here tonight.")
        to["held"] += size
        move = {"move_id": str(uuid.uuid4()), "status": "REQUESTED", "by": me["user"], "by_name": me["name"], "by_role": me["role"],
                "from_id": start["drop_id"] if from_shelter else "", "from_name": start["name"] if from_shelter else "The street",
                "to_id": to["drop_id"], "to_name": to["name"], "to_women_only": to["shelter_for"] == "women",
                **party, "extra": extra, "seniors": sum(p["age"] == "senior" for p in people), "people": ids,
                "needs": sorted({n for p in people for n in p["needs"]}),
                "at": now(), "hold_until": now() + HOLD_MINUTES * 60, "arrive_by": 0, "kind": "move"}
        desk["open"] = still + [move["move_id"]]
        writes = [save("DROPS", to), create("MOVES", move), save("MOVES", desk) if "version" in desk else create("MOVES", desk)]
        for p in people:
            p["status"] = "moving"
            writes.append(save("PEOPLE", p))
        return writes, {"move_id": move["move_id"]}
    return atomic(build)


def moves():
    return [m for m in scan("MOVES") if m.get("kind", "move") == "move"]


def a_move(move_id):
    m = must("MOVES", move_id, "request")
    if m["kind"] != "move":
        raise Problem("That request does not exist.", 404)
    return m


def _size(m):
    return m["men"] + m["women"] + m["children"]


def _take_off(d, m, children, adults, seniors):
    """People who have left a shelter: fewer people, more free beds."""
    store.set_people(d, max(0, d["children"] - children), max(0, d["adults"] - adults),
                     max(0, d["seniors"] - seniors), d["covered"])
    d["women"] = max(0, min(d["women"] - m["women"], people_in(d)))
    d["free_beds"] = min(d["beds_total"], d["free_beds"] + children + adults + seniors)


def answer_move(me, move_id, yes):
    def build():
        m = a_move(move_id)
        if m["to_id"] != me["scope"]:
            raise Problem("That request is for a different shelter.", 403)
        if m["status"] != "REQUESTED":
            raise Problem("This request is no longer waiting.", 409)
        told = {"ok": True, "to": f"user:{m['by']}" if m["by_role"] == "volunteer" else f"shelter:{m['from_id']}"}
        if yes:
            m.update(status="ACCEPTED", arrive_by=now() + ARRIVE_MINUTES * 60)
            return [save("MOVES", m)], told
        return _undo(m, "DECLINED"), told
    return atomic(build)


def cancel_move(me, move_id):
    def build():
        m = a_move(move_id)
        if m["by"] != me["user"]:
            raise Problem("That is not your request.", 403)
        if m["status"] not in ("REQUESTED", "ACCEPTED"):
            raise Problem("This request is already finished.", 409)
        return _undo(m, "CANCELLED"), {"ok": True}
    return atomic(build)


def _undo(m, status):
    to = get("DROPS", m["to_id"])
    to["held"] = max(0, to["held"] - _size(m))
    m["status"] = status
    writes = [save("MOVES", m), save("DROPS", to)]
    for pid in m["people"]:
        p = get("PEOPLE", pid)
        if p and p["status"] == "moving":
            p["status"] = "here"
            writes.append(save("PEOPLE", p))
    return writes


def arrived(me, move_id, body):
    """The receiving shelter counts who came. Anyone with a card who did not gets a check."""
    came = body.get("people") or []
    if not isinstance(came, list):
        raise Problem("Tick who arrived.")

    def build():
        m = a_move(move_id)
        if m["to_id"] != me["scope"]:
            raise Problem("Those people are going to a different shelter.", 403)
        if m["status"] != "ACCEPTED":
            raise Problem("This arrival is already recorded.", 409)
        if set(came) - set(m["people"]):
            raise Problem("That person is not part of this group.")
        extra = {k: whole(body.get(k, 0), k.capitalize(), 0, m["extra"][k]) for k in ("men", "women", "children")}
        to, writes, children, adults, seniors, women = get("DROPS", m["to_id"]), [], extra["children"], extra["men"] + extra["women"], 0, extra["women"]
        for pid in m["people"]:
            p = get("PEOPLE", pid)
            if not p:
                continue
            if pid in came:
                children, women = children + p["children"], women + (p["stays"] == "women")
                adults, seniors = adults + (p["age"] != "senior"), seniors + (p["age"] == "senior")
                _visit(p, to)
                writes.append(save("PEOPLE", p))
            else:
                p["counted"] = False
                writes += _open_check(p, "no_show", "system")
        size = children + adults + seniors
        to["held"] = max(0, to["held"] - _size(m))
        to["free_beds"] = max(0, to["free_beds"] - size)
        store.set_people(to, to["children"] + children, to["adults"] + adults, to["seniors"] + seniors, to["covered"])
        to["women"] += women                                     # blanket need rises with the headcount
        m.update(status="ARRIVED", arrived=size)
        return [save("MOVES", m), save("DROPS", to)] + writes + _leave(m), {"missing": len(m["people"]) - len(came)}
    return atomic(build)


def _leave(m):
    if not m["from_id"]:
        return []
    d = get("DROPS", m["from_id"])
    _take_off(d, m, m["children"], m["men"] + m["women"] - m["seniors"], m["seniors"])
    return [save("DROPS", d)]


def follow_up_moves():
    """Once a minute: free beds nobody answered for, and notice people who did not arrive."""
    def follow(row):
        def build():
            m, was = get("MOVES", row["move_id"]), row["status"]
            if m["status"] != was:
                return [], False
            if was == "REQUESTED":
                return _undo(m, "EXPIRED"), True
            to = get("DROPS", m["to_id"])
            to["held"] = max(0, to["held"] - _size(m))
            m["status"] = "NO_SHOW"
            writes = [save("MOVES", m), save("DROPS", to)] + _leave(m)
            for pid in m["people"]:
                p = get("PEOPLE", pid)
                if p and p["status"] == "moving":
                    p["counted"] = False
                    writes += _open_check(p, "no_show", "system")
            return writes, True
        return atomic(build)
    late = [m for m in moves() if (m["status"] == "REQUESTED" and m["hold_until"] <= now()) or (m["status"] == "ACCEPTED" and m["arrive_by"] <= now())]
    return store.each(late, follow, "follow up move")


def tonight(scope, body):
    """The shelter's nightly count. {"same": true} is the one-tap version."""
    def build():
        d = must("DROPS", scope, "shelter")
        if body.get("same") is not True:
            people = store.read_counts(body)
            women = whole(body.get("women", 0), "Women")
            if women > people[1] + people[2]:
                raise Problem("More women than adults. Check the numbers.")
            d["free_beds"] = whole(body.get("free_beds"), "Free beds", 0, d["beds_total"])
            store.set_people(d, *people)
            d["women"] = women
            for i in allocator.ITEMS:
                if i != "blanket" and i in body:
                    d["need"][i] = whole(body[i], allocator.ITEMS[i], 0, 500)
            for k in ("toilet", "female_guard", "lockers", "parking", "womens_room"):
                if k in body:
                    d[k] = body[k] is True
        d.update(last_checked=now(), beds_at=now(), turned_away=0)
        return [save("DROPS", d)], {"ok": True}
    return atomic(build)


def turned_away(me, move_id):
    """The shelter said yes, then had no bed. Only the volunteer it said yes to can report that, once."""
    def build():
        m = a_move(move_id)
        if m["by"] != me["user"]:
            raise Problem("That is not your request.", 403)
        if not m["arrive_by"] or m["status"] not in ("ACCEPTED", "NO_SHOW"):
            raise Problem("You can report this only after a shelter has said yes.", 409)
        if m.get("turned_away"):
            raise Problem("You have already reported this.", 409)
        d = must("DROPS", m["to_id"], "shelter")
        m["turned_away"] = True
        d.update(turned_away=d["turned_away"] + 1, beds_at=0)       # stop offering this count as fact
        return [save("DROPS", d), save("MOVES", m)], {"ok": True}
    return atomic(build)


def said_no(me, shelter_id, why):
    """Why someone would rather not go to a shelter. Once a day for each shelter, so nobody can pile on."""
    if why not in SAID_NO:
        raise Problem("Choose the reason.")

    def build():
        d = must("DROPS", shelter_id, "shelter")
        if d["type"] != "shelter":
            raise Problem("Choose a shelter.")
        key = f"SAID#{me['user']}#{shelter_id}"
        last = get("MOVES", key)
        if last and last["at"] > now() - DAY:
            raise Problem("You have already told us about this shelter today.", 409)
        store.add(d["said_no"], why, 1)
        note = {**(last or {"move_id": key, "kind": "note"}), "at": now()}
        return [save("DROPS", d), save("MOVES", note) if last else create("MOVES", note)], {"ok": True}
    return atomic(build)


# ---------- person cards ----------

def _count(d, p, sign):
    """Keep tonight's headcount and free beds in step when one card comes or goes."""
    senior, size = p["age"] == "senior", 1 + p["children"]
    store.set_people(d, max(0, d["children"] + sign * p["children"]), max(0, d["adults"] + sign * (not senior)),
                     max(0, d["seniors"] + sign * senior), d["covered"])
    d["women"] = max(0, d["women"] + sign * (p["stays"] == "women"))
    d["free_beds"] = min(d["beds_total"], max(0, d["free_beds"] - sign * size))
    p["counted"] = sign > 0


def wrote_down(me, person_id, why):
    """Goes in before the card is shown. If it cannot be written, the card is not shown."""
    store.db().transact_write_items(TransactItems=[create("ACCESS", {
        "entry_id": store.stamp(), "at": now(), "actor": me["user"], "role": me["role"], "person_id": person_id, "why": why})])


def resident(me, person_id):
    p = get("PEOPLE", person_id) if isinstance(person_id, str) and person_id else None
    if not p or p["shelter_id"] != me["scope"]:                  # same answer either way: never confirm a card exists
        raise Problem("No one with that card is staying here.", 404)
    return p


def read_card(body):
    if body.get("stays") not in ("men", "women"):
        raise Problem("Choose where they would rather stay.")
    years = whole(body.get("years"), "Age")
    if not 18 <= years <= 110:
        raise Problem("Cards are for adults, 18 and over. Put children's ages on a parent's card.")
    ages = body.get("child_ages") or []
    if not isinstance(ages, list) or len(ages) > 10:
        raise Problem("Give the age of each child, up to 10.")
    ages = sorted(whole(a, "A child's age", 0, 17) for a in ages)
    needs = body.get("needs") or []
    if not isinstance(needs, list) or set(needs) - set(NEEDS):
        raise Problem("Choose needs from the list.")
    size = body.get("size") or ""
    if size not in ("", "as", "am", "al"):
        raise Problem("Choose a clothes size from the list.")
    contact = {"name": text(body.get("contact_name"), "Contact name", 0, 60),
               "phone": text(body.get("contact_phone"), "Phone", 0, 20), "safe": body.get("contact_safe") is True}
    if contact["phone"] and not all(c.isdigit() or c in "+- " for c in contact["phone"]):
        raise Problem("That phone number has letters in it.")
    return {"name": text(body.get("name"), "Name", 0, 60), "stays": body["stays"], "years": years, "age": "senior" if years >= 60 else "adult",
            "child_ages": ages, "children": len(ages), "needs": sorted(set(needs)), "size": size,
            "looks": text(body.get("looks"), "How to recognise them", 0, 120),
            "usual_spot": text(body.get("usual_spot"), "Usual place", 0, 120), "contact": contact,
            "dont_look": body.get("dont_look") is True,
            "leave_by": whole(body.get("leave_by", 0), "Leave-by date", 0, 4102444800)}


def _visit(p, shelter):
    """They are staying somewhere new, or back again. The last eight stays are kept."""
    _stay_ended(p)
    p.update(status="here", shelter_id=shelter["drop_id"], shelter_name=shelter["name"], since=now(), last_seen=now(), counted=True,
             visits=(p["visits"] + [now()])[-12:], leave_by=0, delete_after=now() + KEEP_DAYS * DAY,
             history=(p["history"] + [{"shelter": shelter["name"], "area": shelter["area"], "from": now(), "to": 0}])[-8:])


def _stay_ended(p):
    if p["history"] and not p["history"][-1]["to"]:
        p["history"][-1]["to"] = max(p["last_seen"], p["history"][-1]["from"])


def add_card(me, body):
    if body.get("agreed") is not True:
        raise Problem("Only make a card if they agree. Saying no never costs someone a bed.")
    card, pid = read_card(body), "".join(secrets.choice(CARD) for _ in range(8))

    def build():
        shelter = must("DROPS", me["scope"], "shelter")
        p = {**card, "person_id": pid, "visits": [], "history": [], "check_id": "", "last_seen": now(), "family_id": "", "family_adults": 1}
        _visit(p, shelter)
        p["leave_by"], writes = card["leave_by"], []
        if body.get("new_tonight") is True:                        # not yet in tonight's numbers
            _count(shelter, p, 1)
            writes.append(save("DROPS", shelter))
        if body.get("family_with"):
            other = resident(me, body["family_with"])
            family = [q for q in store.people_at(me["scope"]) if other["family_id"] and q["family_id"] == other["family_id"]] or [other]
            size = other["family_adults"] + 1
            p.update(family_id=other["family_id"] or pid, family_adults=size)
            for q in family:
                q = get("PEOPLE", q["person_id"])
                q.update(family_id=p["family_id"], family_adults=size)
                writes.append(save("PEOPLE", q))
        return [create("PEOPLE", p)] + writes, {"person_id": pid}
    return atomic(build)


def open_card(me, person_id):
    p = resident(me, person_id)
    wrote_down(me, person_id, "staying here" if p["status"] == "here" else "last stayed here")
    return {"card": {k: v for k, v in p.items() if k not in ("version", "delete_after")}}


def edit_card(me, person_id, body):
    def build():
        p, card, writes = resident(me, person_id), read_card(body), []
        if p["counted"] and (p["children"], p["age"], p["stays"]) != (card["children"], card["age"], card["stays"]):
            shelter = get("DROPS", me["scope"])
            _count(shelter, p, -1)
            _count(shelter, {**p, **card}, 1)
            p["counted"] = True
            writes.append(save("DROPS", shelter))
        p.update(card)
        return [save("PEOPLE", p)] + writes, {"ok": True}
    return atomic(build)


def remove_card(me, person_id):
    """The person asked for it to go. The log of who opened it stays, with no name in it."""
    p = resident(me, person_id)
    if p["status"] == "moving" or p["check_id"]:
        raise Problem("Finish the move or the safety check first.", 409)
    store.db().delete_item(TableName=store.T["PEOPLE"], Key={"person_id": {"S": person_id}},
                           ConditionExpression="version = :v", ExpressionAttributeValues={":v": {"N": str(p["version"])}})
    return {"ok": True}


def _close(p, outcome, actor):
    c = get("CHECKS", p["check_id"])
    p["check_id"] = ""
    if not c or c["status"] == "CLOSED":
        return []
    c.update(status="CLOSED", outcome=outcome, closed_by=actor, closed_at=now())
    return [save("CHECKS", c)]


def check_in(me, card_number):
    """Someone with a card has come back. This also ends any check on them."""
    number = str(card_number or "").strip().upper().replace(" ", "")

    def build():
        p = get("PEOPLE", number) if number else None
        if not p:
            raise Problem("No card with that number. Check it, or make a new card.", 404)
        if p["status"] == "moving":
            raise Problem("This person is in a group on the way. Record the group's arrival instead.", 409)
        shelter = must("DROPS", me["scope"], "shelter")
        if shelter["shelter_for"] in ("men", "women") and shelter["shelter_for"] != p["stays"]:
            raise Problem("This shelter is not the kind they chose. Use Find a bed instead.")
        writes = _close(p, "safe", me["user"]) if p["check_id"] else []
        before = p["shelter_id"]
        if p["counted"] and before != me["scope"]:                  # they walked here from a shelter that still counts them
            old = get("DROPS", before)
            if old:
                _count(old, p, -1)
                writes.append(save("DROPS", old))
        if not p["counted"]:
            _count(shelter, p, 1)
            writes.append(save("DROPS", shelter))
        _visit(p, shelter)
        return [save("PEOPLE", p)] + writes, {"name": p["name"]}
    result = atomic(build)
    wrote_down(me, number, "checked in")
    return result


def mark(me, person_id, what):
    def build():
        p = resident(me, person_id)
        if p["status"] == "moving":
            raise Problem("This person is moving to another shelter.", 409)
        shelter, writes = get("DROPS", me["scope"]), []
        if p["counted"] != (what == "seen"):                        # their bed is free again, or taken again
            _count(shelter, p, 1 if what == "seen" else -1)
            writes.append(save("DROPS", shelter))
        if what == "left":
            _stay_ended(p)
            p["status"] = "out"
            return [save("PEOPLE", p)] + writes, {"ok": True}
        writes += _close(p, "safe", me["user"]) if p["check_id"] else []
        if p["status"] == "out" and p["history"]:
            p["history"][-1]["to"] = 0
        p.update(last_seen=now(), status="here", delete_after=now() + KEEP_DAYS * DAY)
        return [save("PEOPLE", p)] + writes, {"ok": True}
    return atomic(build)


def alert_for(p):
    """Why the last shelter should ask about someone, or None."""
    quiet = now() - p["last_seen"]
    if p["check_id"] or p["status"] == "moving":
        return None
    if p["status"] == "here":
        if "medicine_daily" in p["needs"] and quiet > 26 * 3600:
            return "medicine"
        return "not_seen" if quiet > 3 * DAY else None
    gaps = [b - a for a, b in zip(p["visits"], p["visits"][1:])]
    odd = max(2 * DAY, 1.5 * max(gaps, default=0))
    if not p["dont_look"] and len(p["visits"]) >= 3 and odd < quiet < odd + 30 * DAY:
        return "missed_visit"                                     # well past their own longest gap, but not long ago
    return None


# ---------- safety checks ----------

def _open_check(p, reason, actor):
    if p["check_id"]:
        return [save("PEOPLE", p)]
    check_id = str(uuid.uuid4())
    shelter = get("DROPS", p["shelter_id"])
    p.update(check_id=check_id, status="out")
    return [save("PEOPLE", p), create("CHECKS", {
        "check_id": check_id, "person_id": p["person_id"], "reason": reason, "status": "OPEN", "hub_id": shelter["hub_id"],
        "shelter_id": p["shelter_id"], "shelter_name": p["shelter_name"], "opened_at": now(), "opened_by": actor,
        "volunteer": "", "volunteer_name": "", "outcome": "", "told": False})]


def start_check(me, person_id, reason):
    if reason not in REASONS:
        raise Problem("Say why you are worried.")

    def build():
        p = resident(me, person_id)
        if p["check_id"]:
            raise Problem("A check is already open for this person.", 409)
        if p["status"] == "moving":
            raise Problem("They are on the way to another shelter. If they do not arrive, a check opens by itself.", 409)
        return _open_check(p, reason, me["user"]), {"ok": True}
    return atomic(build)


def a_check(me, check_id):
    c = must("CHECKS", check_id, "check")
    if c["hub_id"] != me["scope"]:
        raise Problem("That check belongs to a different hub.", 403)
    if c["status"] == "CLOSED":
        raise Problem("This check is closed, so the card cannot be opened.", 409)
    return c


def check_card(me, check_id):
    """Only what is needed to find them, only while the check is open."""
    c = a_check(me, check_id)
    p = must("PEOPLE", c["person_id"], "card")
    wrote_down(me, p["person_id"], "safety check")
    contact = p["contact"] if p["contact"]["safe"] and p["contact"]["phone"] and not p["dont_look"] else None
    return {"check_id": check_id, "card": {
        "name": p["name"], "stays": p["stays"], "years": p["years"], "child_ages": p["child_ages"], "looks": p["looks"],
        "usual_spot": p["usual_spot"], "last_seen": p["last_seen"], "dont_look": p["dont_look"], "contact": contact,
        "medicine": "medicine_daily" in p["needs"]}}


def ask_volunteers(me, check_id, in_danger):
    def build():
        c = a_check(me, check_id)
        if c["status"] != "OPEN":
            raise Problem("Volunteers have already been asked.", 409)
        p = must("PEOPLE", c["person_id"], "card")
        if p["dont_look"] and in_danger is not True:
            raise Problem("They asked not to be looked for. Go on only if you believe they are in danger.", 409, dont_look=True)
        c.update(status="ASKED", asked_at=now(), told=False)
        return [save("CHECKS", c)], {"ok": True}
    return atomic(build)


def accept_check(me, check_id):
    def build():
        c = must("CHECKS", check_id, "check")
        if c["status"] != "ASKED":
            raise Problem("Someone else has taken this one.", 409)
        c.update(status="ACCEPTED", volunteer=me["user"], volunteer_name=me["name"], taken_at=now())
        return [save("CHECKS", c)], {"ok": True}
    return atomic(build)


def brief(me, check_id, id_seen):
    """The volunteer is standing at the hub, and their ID has been looked at."""
    if id_seen is not True:
        raise Problem("Look at the volunteer's ID first.")

    def build():
        c = a_check(me, check_id)
        if c["status"] != "ACCEPTED":
            raise Problem("No volunteer is waiting on this check.", 409)
        c.update(status="BRIEFED", briefed_by=me["user"])
        return [save("CHECKS", c)], {"ok": True}
    return atomic(build)


def report_check(me, check_id, outcome):
    if outcome not in OUTCOMES:
        raise Problem("Choose what you found.")

    def build():
        c = must("CHECKS", check_id, "check")
        if c["volunteer"] != me["user"]:
            raise Problem("That is not your check.", 403)
        if c["status"] != "BRIEFED":
            raise Problem("Visit the hub first.", 409)
        c.update(status="REPORTED", outcome=outcome)
        return [save("CHECKS", c)], {"ok": True}
    return atomic(build)


def hand_back(me, check_id):
    def build():
        c = must("CHECKS", check_id, "check")
        if c["volunteer"] != me["user"] or c["status"] not in ("ACCEPTED", "BRIEFED"):
            raise Problem("That is not your check.", 403)
        return [_ask_again(c)], {"ok": True}
    return atomic(build)


def _ask_again(c):
    c.update(status="ASKED", asked_at=now(), volunteer="", volunteer_name="", told=False)
    return save("CHECKS", c)


def reassign(me, check_id):
    """The safety person stops waiting for a volunteer."""
    def build():
        c = a_check(me, check_id)
        if c["status"] not in ("ACCEPTED", "BRIEFED"):
            raise Problem("No volunteer has this check.", 409)
        return [_ask_again(c)], {"ok": True}
    return atomic(build)


def chase_checks():
    """A volunteer who took a check and went quiet does not get to block it."""
    def chase(row):
        def build():
            c = get("CHECKS", row["check_id"])
            return ([_ask_again(c)], True) if c["status"] in ("ACCEPTED", "BRIEFED") else ([], False)
        return atomic(build)
    late = [c for c in scan("CHECKS") if c["status"] in ("ACCEPTED", "BRIEFED") and c["taken_at"] < now() - CHECK_HOURS * 3600]
    return store.each(late, chase, "chase safety check")


def tell_safety(send):
    """Email the safety person about each check once per step. The message holds no detail about anyone."""
    hubs = {h["hub_id"]: h["name"] for h in scan("HUBS")}

    def tell(row):
        c = get("CHECKS", row["check_id"])
        step = "has opened. Please look at it now." if c["status"] == "OPEN" else "needs a volunteer. Nobody has it yet."
        send(f"Blanket Run: safety check at {hubs[c['hub_id']]} hub", f"A safety check at {hubs[c['hub_id']]} hub {step}\n\nSign in to see it. No details are sent by email.")
        notify.tell(f"safety:{c['hub_id']}", f"Blanket Run: a safety check at {hubs[c['hub_id']]} hub {step}", "Blanket Run: safety check")
        if c["status"] == "ASKED":
            notify.tell("volunteers", f"Blanket Run: a safety check needs a volunteer. If you can help, accept it in the app and visit {hubs[c['hub_id']]} hub with your ID.", "Blanket Run: can you help?")
        c["told"] = True
        store.db().transact_write_items(TransactItems=[save("CHECKS", c)])
        return True
    return store.each([c for c in scan("CHECKS") if c["status"] in ("OPEN", "ASKED") and not c["told"]], tell, "tell safety person")

def close_check(me, check_id, outcome, police_told):
    if outcome not in OUTCOMES:
        raise Problem("Choose how it ended.")
    if outcome == "worried" and police_told is not True:
        raise Problem("Call 112 and report it first, then tick that the police know.")

    def build():
        c = a_check(me, check_id)
        c.update(status="CLOSED", outcome=outcome, police_told=police_told is True, closed_by=me["user"], closed_at=now())
        p, writes = get("PEOPLE", c["person_id"]), [save("CHECKS", c)]
        if p and p["check_id"] == check_id:
            p.update(check_id="", last_seen=now() if outcome == "safe" else p["last_seen"])
            if outcome != "safe":
                p["visits"] = p["visits"][-1:]                    # start their pattern again, so this does not repeat
            writes.append(save("PEOPLE", p))
        return writes, {"ok": True}
    return atomic(build)


# ---------- the hourly summary: totals only, for the admin page ----------

AGES = ((18, 24), (25, 34), (35, 44), (45, 59), (60, 110))
STAYS = ((7, "Under a week"), (30, "1 to 4 weeks"), (90, "1 to 3 months"), (99999, "Over 3 months"))
FEWEST = 10                                                       # smaller groups are left out, so nobody can be picked out


def summarise(cards, at):
    s = {"cards": 0, "children": 0, "here": 0, "here_children": 0, "men": 0, "women": 0, "year_men": 0, "with_children": 0, "new_week": 0, "moved_month": 0,
         "ages": [0] * len(AGES), "child_ages": [0, 0, 0], "stays": [0] * len(STAYS)}
    families, flows, areas = {}, {}, {}
    for p in cards:
        s["cards"] += 1
        s["children"] += p["children"]
        s["year_men"] += p["stays"] == "men"
        s["new_week"] += p["visits"][0] > at - 7 * DAY if p["visits"] else 0
        past = p["history"]
        if len(past) > 1 and past[-1]["from"] > at - 30 * DAY and past[-2]["area"] != past[-1]["area"]:
            s["moved_month"] += 1
            store.add(flows, (past[-2]["area"], past[-1]["area"]), 1)
        if p["status"] != "here":
            continue
        s["here"] += 1
        s["here_children"] += p["children"]
        s["men" if p["stays"] == "men" else "women"] += 1
        s["with_children"] += p["children"] > 0
        s["ages"][next(i for i, (_, top) in enumerate(AGES) if p["years"] <= top)] += 1
        for a in p["child_ages"]:
            s["child_ages"][0 if a < 5 else 1 if a < 13 else 2] += 1
        s["stays"][next(i for i, (top, _) in enumerate(STAYS) if (at - p["since"]) / DAY < top)] += 1
        store.add(areas, past[-1]["area"], 1)
        if p["family_id"]:
            families.setdefault(p["family_id"], []).append(p["shelter_id"])
    s["families"] = sum(len(f) > 1 for f in families.values())
    s["families_apart"] = sum(len(set(f)) > 1 for f in families.values())
    s["areas"] = areas
    s["flows"] = [{"from": a, "to": b, "people": q} for (a, b), q in sorted(flows.items(), key=lambda f: (-f[1], f[0])) if q >= FEWEST][:8]
    return {**s, "meta_id": "people", "at": at}


def refresh_summary():
    old = get("META", "people")
    if old and old["at"] > now() - 3600:
        return False
    store.db().put_item(TableName=store.T["META"], Item=store._pack(summarise(store.everyone(), now())))
    return True
