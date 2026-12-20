"""Every change to stock goes through here.

Each change reads the rows it needs, works out the new rows, and writes them all
in one DynamoDB transaction that only succeeds if no row changed in between
(every row has a version number). If something did change, it starts again from
fresh data. That is what stops two volunteers getting the same blankets.
"""
import contextvars
import json
import os
import random
import time
import uuid
from decimal import Decimal

import boto3
from boto3.dynamodb.types import TypeDeserializer, TypeSerializer
from botocore.exceptions import ClientError

import allocator
import forecast
from allocator import ITEMS, people_in

KEY = {"HUBS": "hub_id", "DROPS": "drop_id", "PRIVATE": "drop_id", "RUNS": "run_id", "LEDGER": "entry_id",
       "PEOPLE": "person_id", "MOVES": "move_id", "CHECKS": "check_id", "ACCESS": "entry_id", "META": "meta_id", "DONE": "done_id", "PICKUPS": "pickup_id"}
T = {n: os.environ.get(f"{n}_TABLE", f"blanket-run-{n.lower()}") for n in KEY}
CLAIM_MINUTES = int(os.environ.get("CLAIM_MINUTES", "20"))
OVERDUE_MINUTES = 90                                   # then the place is open to other volunteers again
VEHICLES = {"bike": 10, "car": 40, "tempo": 300}
DAY = 86400
PLAN_SECONDS = float(os.environ.get("PLAN_SECONDS", "3"))   # screens may show offers this old. Claims never do
RECHECK_HOURS = {"shelter": 24, "home": 24, "street": 12, "transit": 4}

_ser, _de = TypeSerializer(), TypeDeserializer()
_client = None


class Problem(Exception):
    """Something the person using the app can act on."""
    def __init__(self, message, status=400, **extra):
        super().__init__(message)
        self.message, self.status, self.extra = message, status, extra


def db():
    global _client
    if _client is None:
        _client = boto3.client("dynamodb")
    return _client


def now():
    return int(time.time())


def _plain(v):
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_plain(x) for x in v]
    return v


def _pack(item):
    return {k: _ser.serialize(Decimal(str(v)) if isinstance(v, float) else v) for k, v in item.items()}


def _unpack(item):
    return {k: _plain(_de.deserialize(v)) for k, v in item.items()}


def get(table, key):
    r = db().get_item(TableName=T[table], Key={KEY[table]: {"S": key}}, ConsistentRead=True)
    return _unpack(r["Item"]) if "Item" in r else None


def _pages(read, **args):
    while True:
        r = read(**args)
        yield from map(_unpack, r["Items"])
        if "LastEvaluatedKey" not in r:
            return
        args["ExclusiveStartKey"] = r["LastEvaluatedKey"]


def scan(table):
    return list(_pages(db().scan, TableName=T[table], ConsistentRead=True))


def everyone():
    """All person cards, a page at a time. Only the hourly summary reads them all."""
    return _pages(db().scan, TableName=T["PEOPLE"])


def people_at(shelter_id):
    """Cards whose latest shelter is this one, through an index, so it stays fast with 50,000 cards."""
    return list(_pages(db().query, TableName=T["PEOPLE"], IndexName="by-shelter", KeyConditionExpression="shelter_id = :s",
                       ExpressionAttributeValues={":s": {"S": shelter_id}}))


def drops_of(hub_id):
    """The places one hub looks after, through an index. It can lag by a moment, so a row about to change is read again."""
    return list(_pages(db().query, TableName=T["DROPS"], IndexName="by-hub", KeyConditionExpression="hub_id = :s",
                       ExpressionAttributeValues={":s": {"S": hub_id}}))


def note(row):
    """Keep one small row in Meta. The last one written wins."""
    db().put_item(TableName=T["META"], Item=_pack(row))


FAILED = []                                            # what the once-a-minute timer could not do


def each(rows, work, what):
    """Do work(row) for every row. One bad row is logged and skipped, never allowed to stop the rest."""
    done = 0
    for row in rows:
        try:
            done += bool(work(row))
        except Exception as e:
            FAILED.append(what)
            print(json.dumps({"level": "error", "doing": what, "row": next((row[k] for k in (*KEY.values(), "job") if k in row and k != "person_id"), ""), "type": type(e).__name__, "message": str(e)}))
    return done


# ---------- transaction building blocks ----------

def create(table, item):
    return {"Put": {"TableName": T[table], "Item": _pack({**item, "version": 1}),
                    "ConditionExpression": f"attribute_not_exists({KEY[table]})"}}


def save(table, item):
    old = item["version"]
    return {"Put": {"TableName": T[table], "Item": _pack({**item, "version": old + 1}),
                    "ConditionExpression": "version = :v",
                    "ExpressionAttributeValues": {":v": {"N": str(old)}}}}


def unlock(volunteer, *run_ids):
    """These runs are finished with. Once none are left open, the volunteer can claim again."""
    lock = get("RUNS", f"ACTIVE#{volunteer}")
    if not lock or not set(run_ids) & set(lock["open"]):
        return []
    lock["open"] = [i for i in lock["open"] if i not in run_ids]
    if lock["open"]:
        return [save("RUNS", lock)]
    return [{"Delete": {"TableName": T["RUNS"], "Key": {"run_id": {"S": lock["run_id"]}}, "ConditionExpression": "version = :v",
                        "ExpressionAttributeValues": {":v": {"N": str(lock["version"])}}}}]


def locked(volunteer, run_ids):
    return create("RUNS", {"run_id": f"ACTIVE#{volunteer}", "kind": "lock", "open": list(run_ids), "all": list(run_ids)})


def stamp():
    return f"{time.time_ns():020d}-{uuid.uuid4().hex[:6]}"


def entry(kind, actor, hub_id, items, change=0, run_id="", drop_id="", note=""):
    """A ledger line. Lines are only ever added.

    change: +1 the items joined what this hub holds, -1 they left it, 0 no effect.
    A hub holds what is ready plus what is waiting to be washed.
    """
    return create("LEDGER", {"entry_id": stamp(), "at": now(), "kind": kind, "actor": actor, "hub_id": hub_id,
                             "items": {i: q for i, q in items.items() if q}, "change": change,
                             "run_id": run_id, "drop_id": drop_id, "note": note})


# The request being handled: {"id": who, what and key; "body": a fingerprint of it}, or None.
REQUEST = contextvars.ContextVar("request", default=None)
DONE_DAYS = 7                                          # a phone can be without signal for days before it sends


def already_done(request):
    """The answer given last time, if this exact request already went through."""
    row = get("DONE", request["id"])
    if not row:
        return None
    if row["body"] != request["body"]:
        raise Problem("Your earlier entry already went through. Check the numbers before adding more.", 409)
    return {**json.loads(row["result"]), "repeated": True}


def atomic(build, tries=8):
    """build() returns (writes, result). Retried from the top if another change got in first.

    If the request carries a key, a note that it is done goes in with the same transaction. A second copy
    of it, after a lost reply or a double tap, finds the note and gets the first answer back.
    """
    request = REQUEST.get()
    for attempt in range(tries):
        if request:
            before = already_done(request)
            if before:
                return before
        writes, result = build()
        if not writes:
            return result
        if request:                                    # names are left out of the note
            kept = {k: v for k, v in result.items() if k != "name"} if isinstance(result, dict) else {}
            writes = writes + [create("DONE", {"done_id": request["id"], "body": request["body"], "result": json.dumps(kept),
                                               "delete_after": now() + DONE_DAYS * 86400})]
        try:
            db().transact_write_items(TransactItems=writes)
            _recent.clear()
            REQUEST.set(None)                          # one note for each request
            return result
        except ClientError as e:
            code = e.response["Error"]["Code"]
            if code not in ("TransactionCanceledException", "TransactionInProgressException"):
                raise
            reasons = {r.get("Code") for r in e.response.get("CancellationReasons", [])}
            if reasons - {"None", "ConditionalCheckFailed", "TransactionConflict", None}:
                raise
            time.sleep(random.uniform(0.01, 0.04) * (attempt + 1))
    raise Problem("Lots of people are updating this right now. Try again.", 409)


# ---------- checking what people send ----------

def whole(value, name, low=0, high=5000):
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise Problem(f"{name} must be a whole number from {low} to {high}.")
    return value


def text(value, name, low=0, high=200):
    value = " ".join(str(value or "").split())
    if not low <= len(value) <= high:
        raise Problem(f"{name} needs {low} to {high} characters." if low else f"{name} is too long.")
    return value


def an_item(value):
    if value not in ITEMS:
        raise Problem("Choose which item.")
    return value


def counts(values, lines, name, low=0):
    """One whole number per line of a run."""
    if not isinstance(values, list) or len(values) != len(lines):
        raise Problem(f"{name}: fill in every line.")
    return [whole(v, name, low) for v in values]


def must(table, key, what):
    row = get(table, key) if isinstance(key, str) and key else None
    if not row or key.startswith("ACTIVE#"):
        raise Problem(f"That {what} does not exist.", 404)
    return row


def a_run(run_id):
    run = must("RUNS", run_id, "run")
    if run["kind"] != "run":
        raise Problem("That run does not exist.", 404)
    return run


def add(box, item, qty):
    box[item] = box.get(item, 0) + qty


def totals(lines, field="qty", by="item"):
    out = {}
    for x in lines:
        add(out, x[by], x[field])
    return out


def set_people(drop, children, adults, seniors, covered):
    """People and blankets at a place. The blanket need always follows from these."""
    drop.update(children=children, adults=adults, seniors=seniors, covered=min(covered, children + adults + seniors))
    drop["need"]["blanket"] = people_in(drop) - drop["covered"]


def read_counts(body):
    c = [whole(body.get(k), n) for k, n in (("children", "Children"), ("adults", "Adults"), ("seniors", "Seniors"))]
    covered = whole(body.get("covered", 0), "Already have a blanket")
    if covered > sum(c):
        raise Problem("More people have blankets than people counted. Check the numbers.")
    return (*c, covered)


def offers_now():
    hubs, drops = scan("HUBS"), scan("DROPS")
    return allocator.build_plan(hubs, drops)[0], hubs, drops


_recent = {}


def offers_lately():
    """For screens: worked out at most once every few seconds, however many people are looking."""
    if not _recent or _recent["at"] < time.monotonic() - PLAN_SECONDS:
        _recent.update(plan=offers_now(), at=time.monotonic())
    return _recent["plan"]


def hub_plan(hub_id, sure=()):
    """For claims: one hub's plan from fresh rows. Hubs are planned apart, so the other eleven do not matter.

    sure = the places about to change, read directly rather than through the index.
    """
    hub, drops = must("HUBS", hub_id, "hub"), {d["drop_id"]: d for d in drops_of(hub_id)}
    for i in sure:
        row = get("DROPS", i) if isinstance(i, str) and i else None
        drops.pop(i, None)
        if row and row["hub_id"] == hub_id:
            drops[i] = row
    drops = sorted(drops.values(), key=lambda d: d["drop_id"])
    return allocator.build_plan([hub], drops)[0], hub, drops


def known_as(drop):
    """What a volunteer may call a place before holding its items. Some places are never named on a list."""
    if drop.get("shelter_for") == "women":
        return f"Women-only shelter, {drop['area']} area"
    if drop["type"] == "home":
        return f"{drop['name'].split(',')[0]}, {drop['area']} area"
    return drop["name"]


# ---------- volunteer ----------

def new_run(run_id, volunteer, name, vehicle, hub, drop, lines, asked, **trip):
    return {"run_id": run_id, "kind": "run", "volunteer": volunteer, "volunteer_name": name, "vehicle": vehicle,
            "hub_id": hub["hub_id"], "hub_name": hub["name"], "drop_id": drop["drop_id"], "drop_name": drop["name"],
            "drop_type": drop["type"], "lines": lines, "total": sum(x["qty"] for x in lines), "asked": asked,
            "private": known_as(drop) != drop["name"], "shown_as": known_as(drop), "let_go": False, "status": "CLAIMED",
            "claimed_at": now(), "expires_at": now() + CLAIM_MINUTES * 60, "to_return": 0, "missing": 0, "lost": 0,
            "allow": OVERDUE_MINUTES, "trip_id": "", "stop": 1, "stops": 1, **trip}


def claim(volunteer, name, run_id, drop_id, hub_id, lines, vehicle):
    if vehicle not in VEHICLES:
        raise Problem("Choose how you are travelling.")
    if not isinstance(lines, list) or not 1 <= len(lines) <= 14 or not all(isinstance(x, dict) for x in lines):
        raise Problem("Choose what to take.")
    lines = [{"item": an_item(x.get("item")), "want": an_item(x.get("want")),
              "qty": whole(x.get("qty"), "Quantity", 1)} for x in lines]
    if len({(x["item"], x["want"]) for x in lines}) != len(lines):
        raise Problem("The same item is listed twice. Refresh and try again.")
    total = sum(x["qty"] for x in lines)
    if total > VEHICLES[vehicle]:
        raise Problem(f"A {vehicle} carries up to {VEHICLES[vehicle]} items.")
    try:
        uuid.UUID(run_id)
    except (ValueError, TypeError, AttributeError):
        raise Problem("Missing run ID. Refresh and try again.")

    def build():
        existing = get("RUNS", run_id)
        if existing:                                   # the same tap, sent twice
            if existing.get("volunteer") != volunteer:
                raise Problem("Refresh and try again.", 409)
            return [], existing
        if get("RUNS", f"ACTIVE#{volunteer}"):
            raise Problem("Finish your current run before you claim another.", 409)
        offers, hub, drops = hub_plan(hub_id, [drop_id])
        match = next((o for o in offers if o["drop_id"] == drop_id and o["hub_id"] == hub_id), None)
        offered = {(x["item"], x["want"]): x["qty"] for x in match["lines"]} if match else {}
        # If others have claimed since this screen loaded, give what is still there rather than refusing.
        take = [{**x, "qty": min(x["qty"], offered.get((x["item"], x["want"]), 0))} for x in lines]
        take = [x for x in take if x["qty"]]
        if not take:
            offers, hubs, drops = offers_now()
            options = [o for o in offers if o["drop_id"] != drop_id]
            options.sort(key=lambda o: (o["hub_id"] != hub_id, -o["score"]))
            raise Problem("Someone else claimed this run first.", 409,
                          next_offer=public_offer(options[0] if options else match, drops, hubs))
        drop = next(d for d in drops if d["drop_id"] == drop_id)
        for x in take:
            hub["stock"][x["item"]] -= x["qty"]
            add(drop["incoming"], x["want"], x["qty"])
        run = new_run(run_id, volunteer, name, vehicle, hub, drop, take, total)
        return [save("HUBS", hub), save("DROPS", drop), create("RUNS", run),
                locked(volunteer, [run_id]),
                entry("RESERVED", volunteer, hub_id, totals(take), -1, run_id, drop_id)], run
    return atomic(build)


# ---------- one trip, several small places ----------
# A trip is only a bundle: each stop is a run of its own, so counting, returns and time limits work as they always did.

def _trip(hub_id, drop_ids, vehicle, ask=False):
    """The places still free that this vehicle can finish, best order first. ask = may look up new road distances."""
    if vehicle not in VEHICLES:
        raise Problem("Choose how you are travelling.")
    if not isinstance(drop_ids, list) or len(drop_ids) > allocator.MAX_STOPS or len(set(drop_ids)) != len(drop_ids):
        raise Problem(f"Choose up to {allocator.MAX_STOPS} different places.")
    if hub_id:
        offers, hub, drops = hub_plan(hub_id, drop_ids)
        hubs = [hub]
    else:
        offers, hubs, drops = offers_now()
    places, room = {d["drop_id"]: d for d in drops}, VEHICLES[vehicle]
    if not drop_ids:                                   # no list: suggest one
        plans = [(h, allocator.plan_trip(h, [o for o in offers if o["hub_id"] == h["hub_id"]], places, room))
                 for h in hubs]
        hub, chosen = max(plans, key=lambda p: (sum(o["total"] for o in p[1]), p[0]["hub_id"]))
    else:
        if not hub_id:
            raise Problem("Choose a hub.")
        by_id, chosen = {o["drop_id"]: o for o in offers if o["hub_id"] == hub_id and o["total"] == o["need"]}, []
        for i in drop_ids:
            if i in by_id and by_id[i]["total"] <= room:
                chosen.append(by_id[i])
                room -= by_id[i]["total"]
    far, real = roads.between(hub, [places[o["drop_id"]] for o in chosen], ask)
    order, length = allocator.route(hub, [places[o["drop_id"]] for o in chosen], far)
    by_id = {o["drop_id"]: o for o in chosen}
    return hub, [(d, by_id[d["drop_id"]]) for d in order], length, far, real, drops, hubs


def preview_trip(hub_id, drop_ids, vehicle):
    hub, stops, length, far, real, drops, hubs = _trip(hub_id, drop_ids, vehicle, ask=True)
    return {"hub_id": hub["hub_id"], "hub_name": hub["name"], "hub_at": [hub["lat"], hub["lng"]], "vehicle": vehicle, "km": round(length, 1),
            "apart_km": round(sum(far(hub, d) + far(d, hub) for d, _ in stops), 1), "by_road": real, "gone": max(0, len(drop_ids) - len(stops)),
            "stops": [{**public_offer(o, drops, hubs), "at": None if known_as(d) != d["name"] else [d["lat"], d["lng"]]} for d, o in stops]}


def claim_trip(volunteer, name, hub_id, drop_ids, vehicle):
    """Every stop in one transaction. A place someone else has just taken is left out."""
    if not drop_ids:
        raise Problem("Choose at least one place.")
    trip_id = str(uuid.uuid4())

    def build():
        if get("RUNS", f"ACTIVE#{volunteer}"):
            raise Problem("Finish your current run before you claim another.", 409)
        hub, stops, length, _, real, _, _ = _trip(hub_id, drop_ids, vehicle)
        if not stops:
            raise Problem("Someone else claimed these places first. Plan a new trip.", 409)
        writes, ids = [], []
        # 30 more minutes for each extra stop before a place is offered to others again.
        extra = {"trip_id": trip_id, "stops": len(stops), "trip_km": round(length, 1), "by_road": real, "allow": OVERDUE_MINUTES + 30 * (len(stops) - 1)}
        for n, (drop, o) in enumerate(stops, 1):
            for x in o["lines"]:
                hub["stock"][x["item"]] -= x["qty"]
                add(drop["incoming"], x["want"], x["qty"])
            run = new_run(str(uuid.uuid4()), volunteer, name, vehicle, hub, drop, o["lines"], o["total"], stop=n, **extra)
            ids.append(run["run_id"])
            writes += [save("DROPS", drop), create("RUNS", run), entry("RESERVED", volunteer, hub_id, totals(o["lines"]), -1, run["run_id"], drop["drop_id"])]
        return [save("HUBS", hub), locked(volunteer, ids)] + writes, {"stops": len(stops), "gone": len(drop_ids) - len(stops),
                                                                      "total": sum(o["total"] for _, o in stops)}
    return atomic(build)


def _waiting(trip_id, test):
    runs = [a_run(r["run_id"]) for r in scan("RUNS") if trip_id and r.get("trip_id") == trip_id and r["status"] == "CLAIMED"]
    if not runs or not all(map(test, runs)):
        raise Problem("No stops of that trip are waiting for pickup.", 409)
    return sorted(runs, key=lambda r: r["stop"])


def cancel_trip(volunteer, trip_id):
    """Before pickup: every stop still waiting goes back at once."""
    def build():
        runs = _waiting(trip_id, lambda r: r["volunteer"] == volunteer)
        hub, writes = get("HUBS", runs[0]["hub_id"]), []
        for run in runs:
            drop = get("DROPS", run["drop_id"])
            for x in run["lines"]:
                hub["stock"][x["item"]] += x["qty"]
                if drop:
                    drop["incoming"][x["want"]] -= x["qty"]
            run["status"] = "CANCELLED"
            writes += [save("RUNS", run), entry("RELEASED", volunteer, hub["hub_id"], totals(run["lines"]), 1, run["run_id"], run["drop_id"], "cancelled")]
            if drop:
                writes.append(save("DROPS", drop))
        return [save("HUBS", hub), *unlock(volunteer, *[r["run_id"] for r in runs])] + writes, {"stops": len(runs)}
    return atomic(build)


def hand_over_trip(hub_id, actor, trip_id):
    """Every bag is packed and the counts are right. If one is short, hand over the stops one by one instead."""
    def build():
        runs, writes = _waiting(trip_id, lambda r: r["hub_id"] == hub_id), []
        if any(r["expires_at"] <= now() for r in runs):
            raise Problem("This claim ran out of time. Ask the volunteer to claim again.", 409)
        for run in runs:
            run.update(status="PICKED_UP", picked_up_at=now())
            writes += [save("RUNS", run), entry("PICKED_UP", actor, hub_id, totals(run["lines"]), 0, run["run_id"], run["drop_id"])]
        return writes, {"stops": len(runs)}
    return atomic(build)


def release(run_id, actor, status, only_volunteer=None):
    """Give a claim back before pickup: cancelled by the volunteer, or timed out."""
    def build():
        run = a_run(run_id)
        if only_volunteer and run["volunteer"] != only_volunteer:
            raise Problem("That is not your run.", 403)
        if run["status"] != "CLAIMED":
            if status == "EXPIRED":
                return [], run
            raise Problem("This run has already been picked up.", 409)
        if status == "EXPIRED" and run["expires_at"] > now():
            return [], run
        hub, drop = get("HUBS", run["hub_id"]), get("DROPS", run["drop_id"])
        for x in run["lines"]:
            hub["stock"][x["item"]] += x["qty"]
            if drop:                                   # the stock goes back even if the place is gone
                drop["incoming"][x["want"]] -= x["qty"]
        run["status"] = status
        return [save("HUBS", hub), save("RUNS", run), *unlock(run["volunteer"], run_id)] + ([save("DROPS", drop)] if drop else []) + [
                entry("RELEASED", actor, run["hub_id"], totals(run["lines"]), 1, run_id, run["drop_id"], status.lower())], run
    return atomic(build)


def expire_old_claims():
    due = [r for r in scan("RUNS") if r.get("status") == "CLAIMED" and r["expires_at"] <= now()]
    return each(due, lambda r: release(r["run_id"], "system", "EXPIRED")["status"] == "EXPIRED", "expire claim")


def let_go_overdue():
    """Collected long ago and never recorded. Stop counting it as help on the way, so someone else can go."""
    def let_go(row):
        def build():
            run = a_run(row["run_id"])
            if run["status"] != "PICKED_UP" or run["let_go"]:
                return [], None
            drop = get("DROPS", run["drop_id"])
            for x in run["lines"] if drop else ():
                drop["incoming"][x["want"]] -= x["qty"]
            run["let_go"] = True
            return [save("RUNS", run)] + ([save("DROPS", drop)] if drop else []), True
        return atomic(build)
    due = [r for r in scan("RUNS") if r.get("status") == "PICKED_UP" and not r["let_go"] and r["picked_up_at"] < now() - r["allow"] * 60]
    return each(due, let_go, "let go of overdue run")


def write_off(actor, run_id):
    """Admin gives up on a run: its items are recorded as missing and the volunteer is freed."""
    def build():
        run = a_run(run_id)
        overdue = run["status"] == "PICKED_UP" and run["let_go"]
        unreturned = run["status"] == "DELIVERED" and run["to_return"] and "returned" not in run
        if not overdue and not unreturned:
            raise Problem("Only an overdue run can be written off.", 409)
        lost = totals(run["lines"]) if overdue else totals(run["lines"], "back")
        if overdue:
            for x in run["lines"]:
                x.update(given=0, lost=0, back=x["qty"])
        run.update(missing=sum(lost.values()), returned=0, to_return=sum(lost.values()), written_off=True,
                   status="DELIVERED" if unreturned and run["drop_type"] in ("shelter", "home") and "received" not in run else "CLOSED")
        return [save("RUNS", run), *unlock(run["volunteer"], run_id),
                entry("MISSING", actor, run["hub_id"], lost, 0, run_id, run["drop_id"], "written off by admin")], run
    return atomic(build)


def _street_condition(value):
    if value not in ("roofed", "open"):
        raise Problem("Say whether the spot has cover.")
    return value


def deliver(volunteer, run_id, body):
    def build():
        run = a_run(run_id)
        if run["volunteer"] != volunteer:
            raise Problem("That is not your run.", 403)
        if run["status"] == "CLAIMED":
            raise Problem("The hub has not confirmed your pickup yet.", 409)
        if run["status"] != "PICKED_UP":
            raise Problem("This run is already recorded.", 409)
        lines = run["lines"]
        given = counts(body.get("given"), lines, "Delivered")
        lost = counts(body.get("lost"), lines, "Lost or damaged")
        for x, g, gone in zip(lines, given, lost):
            if g + gone > x["qty"]:
                raise Problem(f"{ITEMS[x['item']]}: you collected {x['qty']}. Delivered and lost add up to {g + gone}.")
            x.update(given=g, lost=gone, back=x["qty"] - g - gone)
        drop = get("DROPS", run["drop_id"])
        indoors = run["drop_type"] in ("shelter", "home")
        if indoors:
            if body.get("condition") not in ("heated", "sound", "damaged"):
                raise Problem("Say what condition the building is in.")
            drop["condition"] = body["condition"]
        else:
            set_people(drop, *read_counts(body))
            drop["condition"] = _street_condition(body.get("condition"))
        for x in lines:
            if not run["let_go"]:                      # a late delivery was already taken off the count
                drop["incoming"][x["want"]] -= x["qty"]
            apply_gift(drop, x["want"], x["given"])
        drop.update(verified=True, last_checked=now())
        back, gone = sum(x["back"] for x in lines), sum(lost)
        run.update(to_return=back, lost=gone, delivered_at=now(), status="DELIVERED" if back or indoors else "CLOSED")
        writes = [save("DROPS", drop), save("RUNS", run),
                  entry("DELIVERED", volunteer, run["hub_id"], totals(lines, "given"), 0, run_id, run["drop_id"])]
        if gone:
            writes.append(entry("LOST", volunteer, run["hub_id"], totals(lines, "lost"), 0, run_id, run["drop_id"]))
        if not back:
            writes += unlock(volunteer, run_id)
        return writes, run
    return atomic(build)


COULD_NOT = {"nobody_there": "nobody was there", "closed": "it was closed or could not be reached", "unsafe": "it did not feel safe", "own_reason": "the volunteer could not go"}


def could_not_deliver(volunteer, run_id, why):
    """Everything is coming back. Nothing is recorded about a place the volunteer may never have reached."""
    if why not in COULD_NOT:
        raise Problem("Choose what happened.")

    def build():
        run = a_run(run_id)
        if run["volunteer"] != volunteer:
            raise Problem("That is not your run.", 403)
        if run["status"] != "PICKED_UP":
            raise Problem("You can use this only while you are carrying the items.", 409)
        drop = get("DROPS", run["drop_id"])
        for x in run["lines"]:
            x.update(given=0, lost=0, back=x["qty"])
            if drop and not run["let_go"]:
                drop["incoming"][x["want"]] -= x["qty"]
        run.update(status="DELIVERED", undelivered=why, delivered_at=now(), to_return=run["total"], received=0)   # nothing for the shelter to count
        return [save("RUNS", run), entry("NOT_DELIVERED", volunteer, run["hub_id"], totals(run["lines"]), 0, run_id, run["drop_id"], COULD_NOT[why])] + (
            [save("DROPS", drop)] if drop else []), run
    return atomic(build)


def apply_gift(drop, want, qty):
    """qty more (or fewer, if negative) of something has reached this place."""
    add(drop["given"], want, qty)
    if want == "blanket":
        set_people(drop, drop["children"], drop["adults"], drop["seniors"], max(0, drop["covered"] + qty))
    else:
        drop["need"][want] = max(0, drop["need"].get(want, 0) - qty)


def report_spot(volunteer, body):
    """A volunteer found people sleeping somewhere that is not on the list."""
    people = read_counts(body)
    condition = _street_condition(body.get("condition"))
    if body.get("type") not in ("street", "transit"):
        raise Problem("Choose the kind of spot.")
    place = text(body.get("place"), "Where exactly", 5)
    near = must("DROPS", body.get("near"), "area")
    if near["type"] not in ("street", "transit"):
        raise Problem("Choose the nearest area.")
    drop_id = f"spot-{uuid.uuid4().hex[:8]}"
    drop = {"drop_id": drop_id, "name": f"New spot near {near['area']}", "area": near["area"], "type": body["type"],
            "hub_id": near["hub_id"], "lat": near["lat"], "lng": near["lng"], "condition": condition,
            "verified": False, "need": {}, "incoming": {}, "given": {}, "last_checked": now()}
    set_people(drop, *people)
    return atomic(lambda: ([create("DROPS", drop), create("PRIVATE", {"drop_id": drop_id, "place": place, "contact": "", "reported_by": volunteer})],
                           {"shown": drop["name"], "hub_id": drop["hub_id"]}))


# ---------- hub ----------

def handover(hub_id, actor, run_id, qtys):
    def build():
        run = a_run(run_id)
        if run["hub_id"] != hub_id:
            raise Problem("That run collects from a different hub.", 403)
        if run["status"] != "CLAIMED":
            raise Problem("This run is not waiting for pickup.", 409)
        if run["expires_at"] <= now():
            raise Problem("This claim ran out of time. Ask the volunteer to claim again.", 409)
        qty = counts(qtys, run["lines"], "Count out")
        if not sum(qty):
            raise Problem("Nothing to hand over. Ask the volunteer to cancel the run.")
        spare = []
        for x, q in zip(run["lines"], qty):
            if q > x["qty"]:
                raise Problem(f"{ITEMS[x['item']]}: they claimed {x['qty']}. You cannot hand over more.")
            spare.append({**x, "qty": x["qty"] - q})
            x["qty"] = q
        writes = []
        if sum(x["qty"] for x in spare):
            hub, drop = get("HUBS", hub_id), get("DROPS", run["drop_id"])
            for x in spare:
                hub["stock"][x["item"]] += x["qty"]
                drop["incoming"][x["want"]] -= x["qty"]
            writes += [save("HUBS", hub), save("DROPS", drop),
                       entry("RELEASED", actor, hub_id, totals(spare), 1, run_id, run["drop_id"], "took fewer")]
        run["lines"] = [x for x in run["lines"] if x["qty"]]
        run.update(total=sum(qty), status="PICKED_UP", picked_up_at=now())
        return writes + [save("RUNS", run), entry("PICKED_UP", actor, hub_id, totals(run["lines"]), 0, run_id, run["drop_id"])], run
    return atomic(build)


def take_return(hub_id, actor, run_id, unused, used):
    """Unused items go back on the shelf. Anything used is washed first."""
    def build():
        run = a_run(run_id)
        if run["hub_id"] != hub_id:
            raise Problem("That run belongs to a different hub.", 403)
        if run["status"] != "DELIVERED" or not run["to_return"] or "returned" in run:
            raise Problem("Nothing is due back from this run.", 409)
        clean, dirty = counts(unused, run["lines"], "Unused"), counts(used, run["lines"], "Used")
        hub, back, gone = get("HUBS", hub_id), {}, {}
        for x, c, d in zip(run["lines"], clean, dirty):
            if c + d > x["back"]:
                raise Problem(f"{ITEMS[x['item']]}: only {x['back']} are due back.")
            hub["stock"][x["item"]] += c
            add(hub["wash"], x["item"], d)
            add(back, x["item"], c + d)
            add(gone, x["item"], x["back"] - c - d)
        run.update(returned=sum(back.values()), missing=sum(gone.values()))
        if run["drop_type"] not in ("shelter", "home") or "received" in run:
            run["status"] = "CLOSED"
        writes = [save("HUBS", hub), save("RUNS", run), *unlock(run["volunteer"], run_id),
                  entry("RETURNED", actor, hub_id, back, 1, run_id, run["drop_id"])]
        if run["missing"]:
            writes.append(entry("MISSING", actor, hub_id, gone, 0, run_id, run["drop_id"]))
        return writes, run
    return atomic(build)


def take_in(hub_id, actor, item, qty, used):
    """A donation, or used items collected from a shelter. Used items are never reissued unwashed."""
    an_item(item)
    whole(qty, "How many", 1, 2000)
    if not isinstance(used, bool):
        raise Problem("Say whether they are clean or need washing.")

    def build():
        hub = must("HUBS", hub_id, "hub")
        add(hub["wash" if used else "stock"], item, qty)
        return [save("HUBS", hub), entry("DONATED", actor, hub_id, {item: qty}, 1, note="needs washing" if used else "")], hub
    return atomic(build)


def washed(hub_id, actor, item, clean, worn):
    an_item(item)
    whole(clean, "Clean and ready")
    whole(worn, "Too worn to reuse")
    if not clean + worn:
        raise Problem("Enter how many came out of the wash.")

    def build():
        hub = must("HUBS", hub_id, "hub")
        waiting = hub["wash"].get(item, 0)
        if clean + worn > waiting:
            raise Problem(f"Only {waiting} of these are waiting to be washed.")
        hub["wash"][item] = waiting - clean - worn
        add(hub["stock"], item, clean)
        writes = [save("HUBS", hub), entry("WASHED", actor, hub_id, {item: clean}, 0)]
        if worn:
            writes.append(entry("WORN_OUT", actor, hub_id, {item: worn}, -1))
        return writes, hub
    return atomic(build)


def receive_transfer(hub_id, actor, run_id, items):
    if not isinstance(items, dict):
        raise Problem("Count every item.")

    def build():
        t = must("RUNS", run_id, "delivery")
        if t["kind"] != "transfer" or t["to_hub"] != hub_id:
            raise Problem("That delivery is for a different hub.", 403)
        if t["status"] != "MOVING":
            raise Problem("This delivery is already counted.", 409)
        hub, got, gone = get("HUBS", hub_id), {}, {}
        for i, sent in t["items"].items():
            got[i] = whole(items.get(i), ITEMS[i], 0, sent)
            gone[i] = sent - got[i]
            add(hub["stock"], i, got[i])
        t.update(status="CLOSED", received=got, missing=sum(gone.values()))
        writes = [save("HUBS", hub), save("RUNS", t), entry("MOVED_IN", actor, hub_id, got, 1, run_id)]
        if t["missing"]:
            writes.append(entry("MISSING", actor, hub_id, gone, 0, run_id, note=f"on the way from {t['from_name']}"))
        return writes, t
    return atomic(build)


# ---------- shelter supplies ----------

def confirm_receipt(drop_id, actor, run_id, received):
    def build():
        run = a_run(run_id)
        if run["drop_id"] != drop_id:
            raise Problem("That delivery is for a different shelter.", 403)
        if run["status"] != "DELIVERED" or "received" in run:
            raise Problem("There is nothing to confirm for this delivery.", 409)
        got = counts(received, run["lines"], "Received")
        drop, differs = get("DROPS", drop_id), False
        for x, q in zip(run["lines"], got):
            if q != x["given"]:                        # trust the shelter's count for what is still needed
                apply_gift(drop, x["want"], q - x["given"])
                differs = True
            x["received"] = q
        run["received"] = sum(got)
        if not run["to_return"] or "returned" in run:
            run["status"] = "CLOSED"
        writes = [save("RUNS", run), entry("RECEIVED", actor, run["hub_id"], totals(run["lines"], "received"), 0, run_id, drop_id)]
        return writes + ([save("DROPS", drop)] if differs else []), run
    return atomic(build)


# ---------- admin ----------

def history():
    return (get("META", "demand") or {}).get("hubs", {})


def expected():
    """Blankets each hub is likely to hand over in the next few nights."""
    return {h: sum(f) for h, past in history().items() if (f := forecast.predict(past))}


def record_demand():
    """Once a day, just after midnight in India: how many blankets each hub handed over yesterday."""
    yesterday, old = (now() + 19800) // DAY - 1, get("META", "demand") or {"last": 0, "hubs": {}}
    if old["last"] >= yesterday:
        return False
    first, out = max(old["last"] + 1, yesterday - forecast.KEEP + 1) if old["last"] else yesterday, {}
    for e in scan("LEDGER"):
        day = (e["at"] + 19800) // DAY
        if e["kind"] == "PICKED_UP" and first <= day <= yesterday:
            add(out.setdefault(e["hub_id"], {}), day, e["items"].get("blanket", 0))
    hubs = {h["hub_id"]: (old["hubs"].get(h["hub_id"], []) + [out.get(h["hub_id"], {}).get(d, 0) for d in range(first, yesterday + 1)])[-forecast.KEEP:]
            for h in scan("HUBS")}
    note({"meta_id": "demand", "last": yesterday, "hubs": hubs})
    return True


def transfers(rows):
    return [r for r in rows if r["kind"] == "transfer"]


def on_the_road(rows):
    out = {}
    for t in transfers(rows):
        if t["status"] == "MOVING":
            for i, q in t["items"].items():
                add(out, (t["to_hub"], i), q)
    return out


def approve(actor, suggestion_id):
    def build():
        hubs, drops = scan("HUBS"), scan("DROPS")
        s = next((x for x in allocator.suggest(hubs, drops, on_the_road(scan("RUNS")), expected()) if x["id"] == suggestion_id), None)
        if not s:
            raise Problem("Stock has changed since you saw this. Look at the new suggestions.", 409)
        by_id = {h["hub_id"]: h for h in hubs}
        giver = by_id[s["from_hub"]]
        for i, q in s["items"].items():
            giver["stock"][i] -= q
        run_id = str(uuid.uuid4())
        t = {"run_id": run_id, "kind": "transfer", "status": "MOVING", "from_hub": s["from_hub"], "to_hub": s["to_hub"],
             "from_name": giver["name"], "to_name": by_id[s["to_hub"]]["name"], "items": s["items"], "total": s["total"],
             "started_at": now(), "missing": 0}
        # The receiving hub's row is checked too, so the same gap cannot be filled twice at once.
        return [save("HUBS", giver), save("HUBS", by_id[s["to_hub"]]), create("RUNS", t),
                entry("MOVED_OUT", actor, s["from_hub"], s["items"], -1, run_id, note=f"to {t['to_name']}")], t
    return atomic(build)


def adjust(actor, hub_id, item, change, why):
    """Correct a hub's stock. Adds a ledger line; never edits an old one."""
    an_item(item)
    if isinstance(change, bool) or not isinstance(change, int) or not change or abs(change) > 2000:
        raise Problem("Enter how many to add or remove.")
    why = text(why, "Why", 5)

    def build():
        hub = must("HUBS", hub_id, "hub")
        if hub["stock"].get(item, 0) + change < 0:
            raise Problem(f"That would leave less than zero. There are {hub['stock'].get(item, 0)}.")
        add(hub["stock"], item, change)
        return [save("HUBS", hub), entry("ADJUSTED", actor, hub_id, {item: abs(change)}, 1 if change > 0 else -1, note=why)], hub
    return atomic(build)


def find_flags(hubs, drops, runs, ledger):
    flags = []

    def flag(level, title, detail):
        flags.append({"level": level, "title": title, "detail": detail})
    for h in hubs:
        for i, name in ITEMS.items():
            booked = sum(e["change"] * e["items"].get(i, 0) for e in ledger if e["hub_id"] == h["hub_id"])
            actual = h["stock"].get(i, 0) + h["wash"].get(i, 0)
            if booked != actual:
                flag("high", f"{h['name']} stock does not add up", f"{name}: the ledger says {booked}, the hub shows {actual}.")
    for r in runs:
        if r["kind"] == "transfer":
            if r["missing"]:
                flag("high", f"{r['missing']} went missing between hubs", f"{r['from_name']} to {r['to_name']}")
            continue
        if r["kind"] != "run":
            continue
        who = f"{r['volunteer_name']}, {r['drop_name']}"
        bad = [f"{ITEMS[x['item']]}: volunteer {x['given']}, shelter {x['received']}"
               for x in r["lines"] if "received" in x and x["received"] != x["given"]]
        if bad:
            flag("high", "Delivery counts do not match", f"{who}. {'; '.join(bad)}.")
        if r["missing"]:
            flag("high", f"{r['missing']} not returned to the hub", who)
        if r["lost"]:
            flag("check", f"{r['lost']} reported lost or damaged", who)
        if r.get("undelivered") in ("nobody_there", "closed", "unsafe") and r["delivered_at"] > now() - 86400:
            flag("check", f"Could not deliver to {r['drop_name']}", f"{r['volunteer_name']} said {COULD_NOT[r['undelivered']]}. It is open to others again, so check before someone else goes.")
        if r["status"] == "PICKED_UP" and r["picked_up_at"] < now() - r["allow"] * 60:
            flag("check", "Run is overdue", f"{who}. {r['total']} items still out. The place is open to other volunteers again.")
    for d in drops:
        people, given = people_in(d), d["given"].get("blanket", 0)
        if d["type"] in ("street", "transit") and given >= 5 and given > people * 1.5:
            flag("check", f"{d['name']} has had more blankets than people",
                 f"{given} given, {people} people at the last count. People may have moved on, or blankets may be going missing.")
        if d.get("turned_away"):
            flag("check", f"{d['name']}: {d['turned_away']} told there was no bed",
                 "The shelter had said beds were free. Its count needs checking.")
    return sorted(flags, key=lambda f: f["level"] != "high")


def public_offer(offer, drops, hubs):
    if not offer:
        return None
    d = next(x for x in drops if x["drop_id"] == offer["drop_id"])
    h = next(x for x in hubs if x["hub_id"] == offer["hub_id"])
    return {**offer, "name": known_as(d), "type": d["type"], "area": d["area"], "hub_name": h["name"]}


import roads                                           # noqa: E402  (roads uses this file too)
