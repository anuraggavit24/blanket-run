import random
import allocator as a


def drop(i="d", need=10, kids=0, adults=10, seniors=0, cond="sound", hub="h", **clothes):
    return dict(drop_id=i, name=i, type="street", hub_id=hub, children=kids, adults=adults, seniors=seniors,
                need={"blanket": need, **clothes}, incoming={}, condition=cond, verified=True)


def hub(i="h", blankets=0, lat=28.6, lng=77.2, **stock):
    return dict(hub_id=i, name=i, stock={"blanket": blankets, **stock}, lat=lat, lng=lng)


def test_worked_example():
    heated, broken = drop("A", 20, adults=20, cond="heated"), drop("B", 25, kids=15, adults=0, seniors=10, cond="damaged")
    assert a.score(heated) == 16 and a.score(broken) == 48.75
    assert a.distribute(30, [(d["drop_id"], d["need"]["blanket"], a.weight(d)) for d in (heated, broken)]) == {"A": 7, "B": 23}


def test_unchecked_damage_counts_for_less():
    d = drop(cond="damaged")
    assert a.score(dict(d, verified=False)) < a.score(d)


def test_never_over_need_over_stock_or_skipped():
    rnd = random.Random(1)
    for _ in range(500):
        wants = [(str(i), rnd.randint(0, 40), rnd.uniform(.8, 2.7)) for i in range(rnd.randint(1, 8))]
        stock, need = rnd.randint(0, 120), {i: n for i, n, _ in wants if n}
        got = a.distribute(stock, wants)
        assert sum(got.values()) == min(stock, sum(need.values()))
        assert all(0 <= got[k] <= need[k] for k in need)
        if stock >= len(need):
            assert all(got[k] >= 1 for k in need)


def test_one_size_up_never_down_and_own_size_first():
    plan = lambda h, *d: a.build_plan([h], list(d))[0]
    assert plan(hub(am=5), drop("A", 0, **{"as": 3}))[0]["lines"] == [{"item": "am", "want": "as", "qty": 3}]
    assert plan(hub(**{"as": 5}), drop("A", 0, am=3)) == []
    both = {o["drop_id"]: o["total"] for o in plan(hub(am=4), drop("A", 0, **{"as": 9}), drop("B", 0, am=3))}
    assert both == {"A": 1, "B": 3}
    assert plan(hub(al=5), drop("A", 0, **{"as": 3})) == []          # two sizes up is not a fit


def test_what_is_on_the_way_is_not_sent_twice():
    d = dict(drop("A", 100), incoming={"blanket": 100})
    assert a.build_plan([hub(blankets=500)], [d])[0] == []


def test_a_place_is_open_until_what_is_coming_covers_it():
    part, full = dict(drop("A", 39), incoming={"blanket": 10}), dict(drop("B", 10), incoming={"blanket": 10})
    got = {o["drop_id"]: o["total"] for o in a.build_plan([hub(blankets=500)], [part, full])[0]}
    assert got == {"A": 29}


def test_moves_only_spare_stock_shared_fairly_from_the_nearest():
    hubs = [hub("full", 220, lat=28.7), hub("far", 220, lat=29.9), hub("b", 0), hub("c", 0)]
    s = a.suggest(hubs, [drop("F", 20, adults=20, hub="full"), drop("B", 300, adults=300, hub="b"), drop("C", 300, adults=300, hub="c")])
    got = {}
    for x in s:
        got[x["to_hub"]] = got.get(x["to_hub"], 0) + x["total"]
    assert abs(got["b"] - got["c"]) < a.MIN_TRIP                       # a leftover too small for a trip waits
    sent = sum(x["total"] for x in s if x["from_hub"] == "full")
    assert sent == 220 - 20 - 22                                     # its own area and 10% stay behind
    near = [hub("near", 100, lat=28.61), hub("far", 100, lat=29.9), hub("b", 0)]
    assert a.suggest(near, [drop("B", 60, adults=60, hub="b")])[0]["from_hub"] == "near"


def test_a_move_on_the_road_is_not_suggested_again():
    hubs, d = [hub("full", 200), hub("b", 0)], drop("B", 60, adults=60, hub="b")
    assert a.suggest(hubs, [d]) and not a.suggest(hubs, [d], {("b", "blanket"): 60})


def test_a_small_place_is_finished_in_one_trip_but_not_at_everyones_expense():
    small, big = drop("S", 8, adults=8), drop("B", 300, adults=300)
    got = {o["drop_id"]: o["total"] for o in a.build_plan([hub(blankets=100)], [small, big])[0]}
    assert got == {"S": 8, "B": 92}
    many = [drop(f"S{i}", 10, adults=10) for i in range(9)]
    got = {o["drop_id"]: o["total"] for o in a.build_plan([hub(blankets=100)], many + [big])[0]}
    assert sum(got.values()) == 100 and got["B"] > 50


def spot(i, lat, lng, need=5, urgency=1):
    return dict(drop_id=i, lat=lat, lng=lng), dict(drop_id=i, total=need, need=need, urgency=urgency)


def test_the_route_is_the_shortest_possible():
    import itertools
    rnd, base = random.Random(4), dict(lat=28.6, lng=77.2)
    for _ in range(40):
        stops = [dict(drop_id=str(i), lat=28.6 + rnd.uniform(-.05, .05), lng=77.2 + rnd.uniform(-.05, .05)) for i in range(rnd.randint(1, 5))]
        order, length = a.route(base, stops)
        walk = lambda o: sum(a.km(x, y) for x, y in zip([base, *o], [*o, base]))
        assert abs(walk(order) - length) < 1e-9 and length <= min(map(walk, itertools.permutations(stops))) + 1e-9
        assert length <= sum(2 * a.km(base, s) for s in stops) + 1e-9        # never longer than going one by one
        assert a.route(base, stops[::-1])[0] == order
    assert a.route(base, []) == ([], 0.0)


def test_a_planned_trip_starts_urgent_stays_close_and_fits():
    base = dict(lat=28.6, lng=77.2)
    made = [spot("near", 28.61, 77.2), spot("urgent", 28.62, 77.2, urgency=3), spot("far", 28.9, 77.2), spot("big", 28.61, 77.21, need=39), spot("part", 28.61, 77.2)]
    made[4][1]["total"] = 3                                          # cannot be finished, so not for a trip
    places, offers = {p["drop_id"]: p for p, _ in made}, [o for _, o in made]
    assert [o["drop_id"] for o in a.plan_trip(base, offers, places, 40)] == ["urgent", "near"]
    many = [spot(str(i), 28.6 + i / 1000, 77.2) for i in range(9)]
    places, offers = {p["drop_id"]: p for p, _ in many}, [o for _, o in many]
    assert len(a.plan_trip(base, offers, places, 300)) == 5 and len(a.plan_trip(base, offers, places, 10)) == 2
