import random
import uuid
import pytest
from allocator import ITEMS, ONE_UP
from store import Problem

HUB, SHELTER = "kashmere-gate", "place-001"
new = lambda: str(uuid.uuid4())


def street(net):
    return next(o["drop_id"] for o in net.offers_now()[0] if o["hub_id"] == HUB and o["need"] > 60 and net.get("DROPS", o["drop_id"])["type"] == "street")


def small(net):
    """What both phones show first: a small place that one trip covers."""
    import views
    me = {"user": "asha"}
    return next(o for o in sorted(views.volunteer_view(me)["offers"], key=lambda o: -o["urgency"]) if o["total"] == o["need"] <= 10 and o["hub_id"] == HUB)


def claim(net, who="asha", drop=SHELTER, limit=10, run=None, vehicle="bike"):
    o = next(o for o in net.offers_now()[0] if o["drop_id"] == drop)
    lines, room = [], limit
    for x in o["lines"]:
        if room:
            lines.append({**x, "qty": min(room, x["qty"])})
            room -= lines[-1]["qty"]
    return net.claim(who, who.title(), run or new(), drop, o["hub_id"], lines, vehicle)


def same(run, value=0):
    return [value] * len(run["lines"])


def full(run):
    return [x["qty"] for x in run["lines"]]


def books_balance(net):
    """Every item that ever came in is somewhere we can name."""
    hubs, led, rows = net.scan("HUBS"), net.scan("LEDGER"), net.scan("RUNS")
    for h in hubs:
        for i in ITEMS:
            held = h["stock"].get(i, 0) + h["wash"].get(i, 0)
            assert h["stock"].get(i, 0) >= 0 and h["wash"].get(i, 0) >= 0
            assert held == sum(e["change"] * e["items"].get(i, 0) for e in led if e["hub_id"] == h["hub_id"]), (h["name"], i)
    came_in = sum(sum(e["items"].values()) * e["change"] for e in led if e["kind"] in ("DONATED", "GIVEN_BACK", "ADJUSTED", "WORN_OUT"))
    held = sum(sum(h["stock"].values()) + sum(h["wash"].values()) for h in hubs)
    out = 0
    for r in rows:
        if r["kind"] == "transfer":
            out += r["total"] if r["status"] == "MOVING" else r["missing"]
        elif r["kind"] == "run" and r["status"] in ("CLAIMED", "PICKED_UP"):
            out += r["total"]
        elif r["kind"] == "run" and r["status"] in ("DELIVERED", "CLOSED"):
            out += sum(x["given"] + x["lost"] for x in r["lines"]) + r["missing"] + (r["to_return"] if "returned" not in r else 0)
    assert came_in == held + out
    for d in net.scan("DROPS"):
        people = d["children"] + d["adults"] + d["seniors"]
        assert 0 <= d["covered"] <= people and d["need"]["blanket"] == people - d["covered"]
        for i in ITEMS:
            assert d["incoming"].get(i, 0) == sum(x["qty"] for r in rows if r.get("drop_id") == d["drop_id"]
                                                  and r["status"] in ("CLAIMED", "PICKED_UP") and not r["let_go"] for x in r["lines"] if x["want"] == i)


def test_two_people_claim_the_same_small_run_and_only_one_gets_it(net, monkeypatch):
    """Ravi's claim lands after Asha has read the data but before she writes. Both are on the default bike."""
    o, real, raced = small(net), net.db().transact_write_items, []

    def slow(**kw):
        if not raced:
            raced.append(1)
            net.claim("ravi", "Ravi", new(), o["drop_id"], HUB, o["lines"], "bike")
        return real(**kw)
    monkeypatch.setattr(net.db(), "transact_write_items", slow)
    with pytest.raises(Problem) as e:
        net.claim("asha", "Asha", new(), o["drop_id"], HUB, o["lines"], "bike")
    assert e.value.status == 409 and e.value.extra["next_offer"]["drop_id"] != o["drop_id"]
    assert [r["volunteer"] for r in net.scan("RUNS") if r["kind"] == "run"] == ["ravi"]
    books_balance(net)


def test_ten_volunteers_with_old_screens_are_not_refused(net):
    """Each claim reshuffles the shares. An older screen gets what is left, not an error."""
    offers = [o for o in net.offers_now()[0] if o["hub_id"] == HUB and o["total"] >= 5][:10]
    assert len(offers) == 10
    got = []
    for n, o in enumerate(offers):
        lines, room = [], 40
        for x in o["lines"]:
            if room:
                lines.append({**x, "qty": min(room, x["qty"])}); room -= lines[-1]["qty"]
        r = net.claim(f"v{n}", "v", new(), o["drop_id"], HUB, lines, "car")
        assert 0 < r["total"] <= r["asked"]
        got.append(r["total"] / r["asked"])
    assert sum(got) / 10 > .8
    books_balance(net)


def test_a_volunteer_who_vanishes_does_not_block_the_place(net, monkeypatch):
    spot = street(net)
    r = claim(net, drop=spot)
    net.handover(HUB, "hub", r["run_id"], full(r))
    with pytest.raises(Problem):
        net.write_off("admin", r["run_id"])                              # not overdue yet
    real = net.now()
    monkeypatch.setattr(net, "now", lambda: real + 72 * 3600)
    assert net.let_go_overdue() == 1 and net.let_go_overdue() == 0
    assert not any(net.get("DROPS", spot)["incoming"].values())
    assert net.write_off("admin", r["run_id"])["missing"] == r["total"]
    books_balance(net)
    claim(net, drop=spot)                                                # freed for another run


def test_a_late_delivery_still_counts(net, monkeypatch):
    r = claim(net, drop=street(net))
    net.handover(HUB, "hub", r["run_id"], full(r))
    real = net.now()
    monkeypatch.setattr(net, "now", lambda: real + 5 * 3600)
    net.let_go_overdue()
    net.deliver("asha", r["run_id"], dict(given=full(r), lost=same(r), children=2, adults=80, seniors=3, covered=1, condition="open"))
    books_balance(net)


def test_double_tap_claims_once_and_one_run_at_a_time(net):
    run = new()
    assert claim(net, run=run)["lines"] == claim(net, run=run)["lines"]
    assert len([r for r in net.scan("RUNS") if r["kind"] == "run"]) == 1
    with pytest.raises(Problem):
        claim(net, drop=street(net))
    books_balance(net)


def test_a_bike_cannot_take_a_tempo_load(net):
    with pytest.raises(Problem):
        claim(net, limit=11)


def test_short_pickup_return_wash_and_mismatch(net):
    r = claim(net)
    rid = r["run_id"]
    for bad in (lambda: net.deliver("asha", rid, {"given": full(r), "lost": same(r), "condition": "sound"}),   # not collected
                lambda: net.handover("narela", "x", rid, full(r))):                                            # wrong hub
        with pytest.raises(Problem):
            bad()
    r = net.handover(HUB, "hub", rid, [8] + same(r)[1:]); books_balance(net)
    assert r["total"] == 8
    with pytest.raises(Problem):
        net.deliver("asha", rid, {"given": [9], "lost": [0], "condition": "sound"})
    net.deliver("asha", rid, {"given": [4], "lost": [1], "condition": "damaged"}); books_balance(net)
    with pytest.raises(Problem):
        claim(net, drop=street(net))                                     # items still owed
    before = net.get("HUBS", HUB)
    net.take_return(HUB, "hub", rid, [1], [1]); books_balance(net)
    after = net.get("HUBS", HUB)
    item = r["lines"][0]["item"]
    assert after["stock"][item] == before["stock"][item] + 1 and after["wash"][item] == before["wash"][item] + 1
    assert net.confirm_receipt(SHELTER, "s", rid, [3])["status"] == "CLOSED"; books_balance(net)
    import views
    titles = {f["title"] for f in views.admin_view()["flags"]}
    assert {"Delivery counts do not match", "1 not returned to the hub", "1 reported lost or damaged"} <= titles


def test_used_items_cannot_be_offered_until_washed(net):
    hub = net.get("HUBS", HUB)
    hub["stock"], hub["wash"] = dict.fromkeys(ITEMS, 0), dict.fromkeys(ITEMS, 0)
    net.db().put_item(TableName=net.T["HUBS"], Item=net._pack(hub))
    net.take_in(HUB, "hub", "blanket", 30, True)
    assert not [o for o in net.offers_now()[0] if o["hub_id"] == HUB]
    with pytest.raises(Problem):
        net.washed(HUB, "hub", "blanket", 30, 1)
    net.washed(HUB, "hub", "blanket", 25, 5)
    assert sum(o["total"] for o in net.offers_now()[0] if o["hub_id"] == HUB) == 25


def test_street_recount_on_delivery(net):
    spot = street(net)
    r = claim(net, drop=spot)
    net.handover(HUB, "hub", r["run_id"], full(r))
    net.deliver("asha", r["run_id"], dict(given=full(r), lost=same(r), children=2, adults=10, seniors=3, covered=1, condition="open"))
    d = net.get("DROPS", spot)
    blankets = sum(x["qty"] for x in r["lines"] if x["want"] == "blanket")
    assert (d["covered"], d["need"]["blanket"]) == (1 + blankets, 14 - blankets)
    books_balance(net)


def test_expiry_frees_stock_but_never_after_pickup(net, monkeypatch):
    a, b = claim(net), claim(net, "ravi", street(net))
    net.handover(HUB, "hub", b["run_id"], full(b))
    real = net.now()
    monkeypatch.setattr(net, "now", lambda: real + 9999)
    with pytest.raises(Problem):
        net.handover(HUB, "hub", a["run_id"], full(a))
    assert net.expire_old_claims() == 1 and net.expire_old_claims() == 0
    assert net.get("RUNS", a["run_id"])["status"] == "EXPIRED" and net.get("RUNS", b["run_id"])["status"] == "PICKED_UP"
    books_balance(net)


def test_hub_to_hub_move_is_counted_at_both_ends(net):
    import views
    s = views.admin_view()["suggestions"][0]
    t = net.approve("admin", s["id"]); books_balance(net)
    with pytest.raises(Problem):
        net.approve("admin", s["id"])
    with pytest.raises(Problem):
        net.receive_transfer(s["from_hub"], "x", t["run_id"], s["items"])
    item = next(iter(s["items"]))
    net.receive_transfer(s["to_hub"], "x", t["run_id"], {**s["items"], item: s["items"][item] - 2}); books_balance(net)
    assert "2 went missing between hubs" in {f["title"] for f in views.admin_view()["flags"]}


def test_random_night_always_balances(net):
    import views
    rnd = random.Random(7)
    hubs = [h["hub_id"] for h in net.scan("HUBS")]
    for n in range(260):
        runs = [r for r in net.scan("RUNS") if r["kind"] == "run"]
        r = rnd.choice(runs) if runs else None
        some = lambda: [rnd.randint(0, x["qty"]) for x in r["lines"]]
        try:
            act = rnd.randrange(10)
            if act < 2:
                o = rnd.choice(net.offers_now()[0])
                claim(net, f"v{rnd.randrange(6)}", o["drop_id"], rnd.randint(1, 60), vehicle="tempo")
            elif act == 2: net.take_in(rnd.choice(hubs), "h", rnd.choice(list(ITEMS)), rnd.randint(1, 30), rnd.random() > .5)
            elif act == 3 and r: net.handover(r["hub_id"], "h", r["run_id"], some())
            elif act == 4 and r: net.deliver(r["volunteer"], r["run_id"], dict(given=some(), lost=[rnd.randint(0, 1) for _ in r["lines"]],
                    children=rnd.randint(0, 9), adults=rnd.randint(1, 9), seniors=3, covered=1,
                    condition="sound" if r["drop_type"] in ("shelter", "home") else "open"))
            elif act == 5 and r: net.take_return(r["hub_id"], "h", r["run_id"], some(), some())
            elif act == 6 and r: net.confirm_receipt(r["drop_id"], "s", r["run_id"], some())
            elif act == 7 and r and rnd.random() < .5: net.let_go_overdue() if rnd.random() < .3 else net.write_off("a", r["run_id"])
            elif act == 7 and r: net.release(r["run_id"], r["volunteer"], "CANCELLED", r["volunteer"])
            elif act == 8: net.washed(rnd.choice(hubs), "h", rnd.choice(list(ITEMS)), rnd.randint(0, 9), rnd.randint(0, 2))
            elif act == 9 and n % 5 == 0:
                s = views.admin_view()["suggestions"]
                if s: net.approve("a", rnd.choice(s)["id"])
        except Problem:
            pass
    books_balance(net)


def test_every_size_up_is_bigger():
    order = list(ITEMS)[1:]
    assert all(order.index(b) == order.index(a) + 1 for a, b in ONE_UP.items())


def test_a_second_bike_can_help_a_medium_place(net):
    o = next(o for o in net.offers_now()[0] if 15 <= o["total"] and o["need"] <= 40)
    a, b = claim(net, drop=o["drop_id"]), claim(net, "ravi", drop=o["drop_id"])
    assert a["total"] == 10 and b["total"] >= 5
    books_balance(net)


def test_someone_who_cannot_deliver_leaves_the_places_numbers_alone(net):
    spot = street(net)
    before = net.get("DROPS", spot)
    r = claim(net, drop=spot)
    with pytest.raises(Problem):
        net.could_not_deliver("asha", r["run_id"], "nobody_there")       # nothing collected yet: cancel instead
    net.handover(HUB, "hub", r["run_id"], full(r))
    for who, why in (("ravi", "nobody_there"), ("asha", "bored")):
        with pytest.raises(Problem):
            net.could_not_deliver(who, r["run_id"], why)
    assert net.could_not_deliver("asha", r["run_id"], "nobody_there")["to_return"] == r["total"]; books_balance(net)
    after = net.get("DROPS", spot)
    for k in ("children", "adults", "seniors", "covered", "condition", "last_checked", "verified", "need"):
        assert after[k] == before[k]
    assert not any(after["incoming"].values())
    import views
    assert any("Could not deliver" in f["title"] for f in views.admin_view()["flags"])
    assert net.take_return(HUB, "hub", r["run_id"], full(r), same(r))["status"] == "CLOSED"; books_balance(net)
    claim(net, drop=spot)


def test_a_shelter_is_not_asked_to_count_what_never_came(net):
    import views
    r = claim(net)
    net.handover(HUB, "hub", r["run_id"], full(r))
    net.could_not_deliver("asha", r["run_id"], "closed")
    v = views.shelter_view({"scope": SHELTER})
    assert not v["to_confirm"] and not v["coming"]
    net.take_return(HUB, "hub", r["run_id"], same(r), same(r))
    assert net.get("RUNS", r["run_id"])["status"] == "CLOSED"; books_balance(net)


def test_giving_up_late_is_not_taken_off_twice(net, monkeypatch):
    spot = street(net)
    r = claim(net, drop=spot)
    net.handover(HUB, "hub", r["run_id"], full(r))
    real = net.now()
    monkeypatch.setattr(net, "now", lambda: real + 91 * 60)
    assert net.let_go_overdue() == 1
    net.could_not_deliver("asha", r["run_id"], "own_reason"); books_balance(net)


# ---------- trips with several stops ----------

def trip(net, who="asha", vehicle="car", places=None):
    places = places or [s["drop_id"] for s in net.preview_trip(HUB, [], vehicle)["stops"]]
    return net.claim_trip(who, who.title(), HUB, places, vehicle), places


def stops_of(net, who):
    return sorted((r for r in net.scan("RUNS") if r["kind"] == "run" and r["volunteer"] == who), key=lambda r: r["stop"])


def test_a_whole_trip_from_claim_to_return(net):
    import views
    plan = net.preview_trip(HUB, [], "car")
    assert 2 <= len(plan["stops"]) <= 5 and plan["km"] < plan["apart_km"]
    got, _ = trip(net); books_balance(net)
    runs = stops_of(net, "asha")
    assert got["stops"] == len(runs) == len(plan["stops"]) and got["total"] <= 40
    assert [r["drop_id"] for r in runs] == [s["drop_id"] for s in plan["stops"]] and len({r["trip_id"] for r in runs}) == 1
    with pytest.raises(Problem):
        claim(net, drop=street(net))                                     # one trip at a time
    with pytest.raises(Problem):
        net.hand_over_trip("narela", "x", runs[0]["trip_id"])
    net.hand_over_trip(HUB, "hub", runs[0]["trip_id"]); books_balance(net)
    for r in runs:
        indoors = r["drop_type"] in ("shelter", "home")
        if r is runs[-1]:
            net.could_not_deliver("asha", r["run_id"], "closed")
        else:
            assert views.volunteer_view({"user": "asha"})["run"]["run_id"] == r["run_id"]      # the next stop comes up by itself
            net.deliver("asha", r["run_id"], dict(given=full(r), lost=same(r), children=1, adults=9, seniors=1, covered=0, condition="sound" if indoors else "open"))
        books_balance(net)
    last = views.volunteer_view({"user": "asha"})
    assert last["run"]["run_id"] == runs[-1]["run_id"] and last["run"]["to_return"] == runs[-1]["total"]
    net.take_return(HUB, "hub", runs[-1]["run_id"], full(runs[-1]), same(runs[-1])); books_balance(net)
    assert views.volunteer_view({"user": "asha"})["run"] is None
    claim(net, drop=street(net))


def test_two_trips_never_share_a_stop(net, monkeypatch):
    """Both volunteers plan the same trip. Ravi's claim lands while Asha's is being written."""
    _places = [s["drop_id"] for s in net.preview_trip(HUB, [], "car")["stops"]]
    real, raced = net.db().transact_write_items, []

    def slow(**kw):
        if not raced:
            raced.append(1)
            trip(net, "ravi", places=_places[:2])
        return real(**kw)
    monkeypatch.setattr(net.db(), "transact_write_items", slow)
    got, _ = trip(net, places=_places)
    assert got["gone"] >= 2 and got["stops"] >= 1
    a, b = ({r["drop_id"] for r in stops_of(net, who)} for who in ("asha", "ravi"))
    assert not a & b and b == set(_places[:2]); books_balance(net)


def test_every_stop_taken_is_refused_and_bad_trips_too(net):
    places = [s["drop_id"] for s in net.preview_trip(HUB, [], "car")["stops"]]
    trip(net, "ravi", places=places)
    for bad in (places, [], places[:1] * 2, [str(i) for i in range(6)], [SHELTER]):
        with pytest.raises(Problem):
            net.claim_trip("asha", "Asha", HUB, bad, "car")
    with pytest.raises(Problem):
        net.claim_trip("asha", "Asha", "narela", places, "car")
    books_balance(net)


def test_cancel_a_trip_or_drop_one_stop(net):
    stock = net.get("HUBS", HUB)["stock"]
    trip(net)
    runs = stops_of(net, "asha")
    net.release(runs[0]["run_id"], "asha", "CANCELLED", "asha"); books_balance(net)
    with pytest.raises(Problem):
        net.cancel_trip("ravi", runs[0]["trip_id"])
    assert net.cancel_trip("asha", runs[0]["trip_id"])["stops"] == len(runs) - 1; books_balance(net)
    assert net.get("HUBS", HUB)["stock"] == stock
    claim(net)


def test_a_trip_left_waiting_expires_and_a_short_bag_is_handed_over_alone(net, monkeypatch):
    trip(net)
    runs = stops_of(net, "asha")
    runs.sort(key=lambda r: -r["total"])
    net.handover(HUB, "hub", runs[0]["run_id"], [x["qty"] - (i == 0) for i, x in enumerate(runs[0]["lines"])]); books_balance(net)
    real = net.now()
    monkeypatch.setattr(net, "now", lambda: real + 21 * 60)
    with pytest.raises(Problem):
        net.hand_over_trip(HUB, "hub", runs[0]["trip_id"])
    assert net.expire_old_claims() == len(runs) - 1; books_balance(net)
    assert net.get("RUNS", "ACTIVE#asha")["open"] == [runs[0]["run_id"]]


def test_more_stops_get_more_time(net, monkeypatch):
    trip(net)
    runs = stops_of(net, "asha")
    net.hand_over_trip(HUB, "hub", runs[0]["trip_id"])
    allowed, real = 90 + 30 * (len(runs) - 1), net.now()
    monkeypatch.setattr(net, "now", lambda: real + (allowed - 1) * 60)
    assert net.let_go_overdue() == 0
    monkeypatch.setattr(net, "now", lambda: real + (allowed + 1) * 60)
    assert net.let_go_overdue() == len(runs); books_balance(net)
