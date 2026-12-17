"""Beds, moves between shelters, person cards and safety checks.

Rules this file enforces, whatever the website shows:
  * A card is opened only by the shelter the person is staying at, or by the hub's
    safety person while a check on them is open. Every opening is written down.
  * Volunteers never receive a name, a description or a place to look.
  * A card says what someone needs, never an illness. There is no box for one.
  * Children are only a number on a parent's card, and are never moved alone.
"""
import os
import secrets
import uuid

import allocator
import store
from allocator import people_in
from store import Problem, atomic, create, get, must, now, save, scan, text, whole

HOLD_MINUTES = int(os.environ.get("HOLD_MINUTES", "60"))         # for the other shelter to answer
ARRIVE_MINUTES = int(os.environ.get("ARRIVE_MINUTES", "180"))    # then someone starts asking where they are
BED_COUNT_HOURS = 24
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
                "at": now(), "hold_until": now() + HOLD_MINUTES * 60, "arrive_by": 0}
        writes = [save("DROPS", to), create("MOVES", move)]
        for p in people:
            p["status"] = "moving"
            writes.append(save("PEOPLE", p))
        return writes, {"move_id": move["move_id"]}
    return atomic(build)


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
        m = must("MOVES", move_id, "request")
        if m["to_id"] != me["scope"]:
            raise Problem("That request is for a different shelter.", 403)
        if m["status"] != "REQUESTED":
            raise Problem("This request is no longer waiting.", 409)
        if yes:
            m.update(status="ACCEPTED", arrive_by=now() + ARRIVE_MINUTES * 60)
            return [save("MOVES", m)], {"ok": True}
        return _undo(m, "DECLINED"), {"ok": True}
    return atomic(build)


def cancel_move(me, move_id):
    def build():
        m = must("MOVES", move_id, "request")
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
        m = must("MOVES", move_id, "request")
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
                _visit(p, m["to_id"], to["name"])
                writes.append(save("PEOPLE", p))
            else:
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
    for row in scan("MOVES"):
        late = (row["status"] == "REQUESTED" and row["hold_until"] <= now()) or (row["status"] == "ACCEPTED" and row["arrive_by"] <= now())
        if not late:
            continue

        def build(move_id=row["move_id"], was=row["status"]):
            m = get("MOVES", move_id)
            if m["status"] != was:
                return [], None
            if was == "REQUESTED":
                return _undo(m, "EXPIRED"), None
            to = get("DROPS", m["to_id"])
            to["held"] = max(0, to["held"] - _size(m))
            m["status"] = "NO_SHOW"
            writes = [save("MOVES", m), save("DROPS", to)] + _leave(m)
            for pid in m["people"]:
                p = get("PEOPLE", pid)
                if p and p["status"] == "moving":
                    writes += _open_check(p, "no_show", "system")
            return writes, None
        atomic(build)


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


def bed_feedback(body):
    """A volunteer saw someone turned away, or heard why they would rather not go."""
    kind = body.get("kind")
    if kind not in ("turned_away", "said_no") or (kind == "said_no" and body.get("why") not in SAID_NO):
        raise Problem("Say what happened.")

    def build():
        d = must("DROPS", body.get("shelter"), "shelter")
        if d["type"] != "shelter":
            raise Problem("Choose a shelter.")
        if kind == "turned_away":                                # stop offering this count as fact
            d.update(turned_away=d["turned_away"] + 1, beds_at=0)
        else:
            store.add(d["said_no"], body["why"], 1)
        return [save("DROPS", d)], {"ok": True}
    return atomic(build)


# ---------- person cards ----------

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
    if body.get("age") not in ("adult", "senior"):
        raise Problem("Choose an age group. Cards are for adults.")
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
    return {"name": text(body.get("name"), "Name", 0, 60), "stays": body["stays"], "age": body["age"],
            "children": whole(body.get("children", 0), "Children with them", 0, 10), "needs": sorted(set(needs)), "size": size,
            "looks": text(body.get("looks"), "How to recognise them", 0, 120),
            "usual_spot": text(body.get("usual_spot"), "Usual place", 0, 120), "contact": contact,
            "dont_look": body.get("dont_look") is True,
            "leave_by": whole(body.get("leave_by", 0), "Leave-by date", 0, 4102444800)}


def _visit(p, shelter_id, shelter_name):
    p.update(status="here", shelter_id=shelter_id, shelter_name=shelter_name, since=now(), last_seen=now(),
             visits=(p["visits"] + [now()])[-12:], leave_by=0, delete_after=now() + KEEP_DAYS * DAY)


def add_card(me, body):
    if body.get("agreed") is not True:
        raise Problem("Only make a card if they agree. Saying no never costs someone a bed.")
    shelter = must("DROPS", me["scope"], "shelter")
    p = {**read_card(body), "person_id": "".join(secrets.choice(CARD) for _ in range(8)), "visits": [], "check_id": ""}
    leave_by = p["leave_by"]
    _visit(p, me["scope"], shelter["name"])
    p["leave_by"] = leave_by
    store.db().transact_write_items(TransactItems=[create("PEOPLE", p)])
    return {"person_id": p["person_id"]}


def open_card(me, person_id):
    p = resident(me, person_id)
    wrote_down(me, person_id, "staying here" if p["status"] == "here" else "last stayed here")
    return {"card": {k: v for k, v in p.items() if k not in ("version", "delete_after")}}


def edit_card(me, person_id, body):
    def build():
        p = resident(me, person_id)
        p.update(read_card(body))
        return [save("PEOPLE", p)], {"ok": True}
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
        _visit(p, me["scope"], shelter["name"])
        return [save("PEOPLE", p)] + writes, {"name": p["name"]}
    result = atomic(build)
    wrote_down(me, number, "checked in")
    return result


def mark(me, person_id, what):
    def build():
        p = resident(me, person_id)
        if p["status"] == "moving":
            raise Problem("This person is moving to another shelter.", 409)
        if what == "left":
            p["status"] = "out"
            return [save("PEOPLE", p)], {"ok": True}
        writes = _close(p, "safe", me["user"]) if p["check_id"] else []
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
    if not p["dont_look"] and len(p["visits"]) >= 3 and quiet > max(2 * DAY, 1.5 * max(gaps)):
        return "missed_visit"                                     # well past their own longest gap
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
        "volunteer": "", "volunteer_name": "", "outcome": ""})]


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
        "name": p["name"], "stays": p["stays"], "age": p["age"], "children": p["children"], "looks": p["looks"],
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
        c.update(status="ASKED", asked_at=now())
        return [save("CHECKS", c)], {"ok": True}
    return atomic(build)


def accept_check(me, check_id):
    def build():
        c = must("CHECKS", check_id, "check")
        if c["status"] != "ASKED":
            raise Problem("Someone else has taken this one.", 409)
        c.update(status="ACCEPTED", volunteer=me["user"], volunteer_name=me["name"])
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
        c.update(status="ASKED", volunteer="", volunteer_name="")
        return [save("CHECKS", c)], {"ok": True}
    return atomic(build)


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
