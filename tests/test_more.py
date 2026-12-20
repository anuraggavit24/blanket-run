"""Pickups, forecast, roads, messages, sign-in and what each screen is sent."""
import json, re
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

import allocator, app, forecast, notify, people, pickups, roads, store, views
from store import Problem
from test_people import ASHA, call
from test_stock import HUB, books_balance

ROOT = Path(__file__).resolve().parent.parent
RAVI = dict(user="demo-ravi", name="Ravi", role="volunteer", scope="-")
DESK = dict(user="demo-hub", name="Desk", role="hub", scope=HUB)
LANTERN = dict(user="demo-shelter", name="Lantern House", role="shelter", scope="place-001")
MEERA = dict(user="demo-admin", name="Meera", role="admin", scope="-")
GIFT = dict(hub_id=HUB, items={"blanket": 20}, used=True, day=1, slot="morning", how="collect", name="Nisha", phone="98000 00000", place="12 Example Lane")


# ---------- things coming in ----------

def test_a_donation_from_booking_to_shelf(net):
    ref = call("POST", "/donate", None, GIFT)[1]["ref"]
    seen = call("GET", "/volunteer", ASHA)[1]["pickups"]
    p = next(p for p in seen["open"] if p["items"] == {"blanket": 20})
    assert "98000" not in json.dumps(seen) and "Example Lane, near" not in json.dumps(seen) and "Nisha" not in json.dumps(seen)
    path = f"/pickups/{p['pickup_id']}"
    assert call("POST", path + "/take", ASHA)[0] == 200 and call("POST", path + "/take", RAVI)[0] == 409
    mine = call("GET", "/volunteer", ASHA)[1]["pickups"]["mine"][0]
    assert mine["place"] == "12 Example Lane" and mine["ref"] == ref
    assert "Example Lane" not in json.dumps(call("GET", "/volunteer", RAVI)[1]["pickups"]["mine"])
    assert call("POST", path + "/count-in", {**DESK, "scope": "narela"}, {"items": {"blanket": 20}})[0] == 403
    was = net.get("HUBS", HUB)
    assert call("POST", path + "/count-in", DESK, {"items": {"blanket": 18}})[1] == {"total": 18}
    hub, row = net.get("HUBS", HUB), net.get("PICKUPS", p["pickup_id"])
    assert hub["wash"]["blanket"] == was["wash"]["blanket"] + 18 and hub["stock"] == was["stock"]      # used, so washed first
    assert (row["name"], row["phone"], row["place"]) == ("", "", "")
    assert "20 were promised" in max(net.scan("LEDGER"), key=lambda e: e["entry_id"])["note"]
    assert call("POST", path + "/count-in", DESK, {"items": {"blanket": 18}})[0] == 409
    books_balance(net)


def test_donation_forms_are_checked(net):
    for bad in (dict(items={}), dict(items={"blanket": -1}), dict(items={"sofa": 1}), dict(items={"blanket": 501}), dict(slot="night"), dict(day=9), dict(day=-1),
                dict(how="fly"), dict(name=""), dict(phone=""), dict(phone="call me maybe"), dict(place="x"), dict(hub_id="nowhere"), dict(items={"blanket": "two"})):
        assert call("POST", "/donate", None, {**GIFT, **bad})[0] in (400, 404), bad
    brought = call("POST", "/donate", None, {**GIFT, "how": "bring", "phone": "", "place": ""})
    assert brought[0] == 200 and next(p for p in pickups.for_hub(HUB) if p["ref"] == brought[1]["ref"])["status"] == "COMING"


def test_one_hub_cannot_be_flooded_with_bookings(net):
    codes = [call("POST", "/donate", None, GIFT)[0] for _ in range(26)]
    assert codes.count(200) == 23 and codes[-1] == 409                                        # two are in the demo already


def test_a_shelter_gives_back_and_no_one_else_learns_which(net):
    call("POST", "/admin/season", MEERA, {"on": True})
    assert call("GET", "/shelter", LANTERN)[1]["season"] is True
    back = dict(items={"blanket": 9}, day=2, slot="evening")
    assert call("POST", "/shelter/give-back", LANTERN, back)[0] == 200 and call("POST", "/shelter/give-back", LANTERN, back)[0] == 409
    p = next(p for p in pickups.for_volunteer("x", {h["hub_id"]: h["name"] for h in net.scan("HUBS")})["open"] if p["kind"] == "shelter")
    assert "Lantern" not in json.dumps(p)
    pickups.take(ASHA, p["pickup_id"])
    pickups.count_in(DESK, p["pickup_id"], {"blanket": 9}); books_balance(net)
    assert net.scan("LEDGER") and any(e["kind"] == "GIVEN_BACK" for e in net.scan("LEDGER"))


def test_missed_pickups_are_noticed_and_can_be_planned_again(net, monkeypatch):
    p = pickups.for_hub(HUB)[0]
    pickups.take(ASHA, p["pickup_id"])
    with pytest.raises(Problem):
        pickups.put_back(RAVI, p["pickup_id"])
    monkeypatch.setattr(pickups, "now", lambda: p["end"] + 3600)
    pickups.notice_missed()
    assert net.get("PICKUPS", p["pickup_id"])["status"] == "TAKEN"                            # two hours of grace
    monkeypatch.setattr(pickups, "now", lambda: p["end"] + 7300)
    assert pickups.notice_missed() >= 1 and net.get("PICKUPS", p["pickup_id"])["status"] == "MISSED"
    pickups.again(DESK, p["pickup_id"])
    row = net.get("PICKUPS", p["pickup_id"])
    assert row["status"] == "OPEN" and row["start"] > p["end"] and row["start"] % 86400 == p["start"] % 86400 and not row["volunteer"]


def test_a_volunteer_holds_three_pickups_at_most(net):
    for _ in range(4):
        pickups.donate(GIFT)
    ids = [p["pickup_id"] for p in pickups.for_hub(HUB) if p["status"] == "OPEN"]
    for i in ids[:3]:
        pickups.take(ASHA, i)
    with pytest.raises(Problem):
        pickups.take(ASHA, ids[3])
    pickups.put_back(ASHA, ids[0]); pickups.take(ASHA, ids[3])
    # with a volunteer's own list in the table, everyone else's pages still work
    assert call("POST", "/donate", None, GIFT)[0] == 200 and call("POST", "/shelter/give-back", LANTERN, dict(items={"blanket": 2}, day=1, slot="morning"))[0] == 200
    assert call("GET", "/hub", DESK)[0] == call("GET", "/shelter", LANTERN)[0] == call("GET", "/volunteer", RAVI)[0] == 200
    with pytest.raises(Problem):
        pickups.cancel(DESK, "DESK#demo-asha")


# ---------- forecast ----------

def test_the_forecast_follows_level_and_trend():
    assert forecast.predict([5] * 6) is None and forecast.predict([20] * 20) == [20, 20, 20] and forecast.predict([0] * 10) == [0, 0, 0]
    up = forecast.predict(list(range(10, 40)))
    assert up == sorted(up) and up[0] >= 36 and min(forecast.predict(list(range(60, 0, -2)))) >= 0
    assert forecast.off_by([20] * 20) == (0, 0)


def test_the_forecast_never_takes_from_tonight(net):
    hubs, drops = net.scan("HUBS"), net.scan("DROPS")
    plain, more = allocator.suggest(hubs, drops), allocator.suggest(hubs, drops, None, {h["hub_id"]: 120 for h in hubs})
    assert [s for s in more if not s["ahead"]] == plain
    full = [{**h, "stock": {**h["stock"], "blanket": 4000 if h["hub_id"] == "narela" else 0}} for h in hubs]
    idle = [{**d, "need": {"blanket": 0}, "incoming": {}} for d in drops]
    early = allocator.suggest(full, idle, None, {"azadpur": 90, "narela": 100})
    assert [(s["to_hub"], s["items"], s["ahead"]) for s in early] == [("azadpur", {"blanket": 90}, True)]
    assert allocator.suggest(full, idle, {("azadpur", "blanket"): 90}, {"azadpur": 90}) == []          # already on the road


def test_an_early_move_can_be_approved(net):
    net.adjust("a", "narela", "blanket", 2000, "a big donation")
    s = [s for s in views.admin_view()["suggestions"] if s["ahead"]]
    if s:
        net.approve("a", s[0]["id"]); books_balance(net)


def test_demand_is_written_down_once_a_day(net, monkeypatch):
    assert net.record_demand() is False                                                       # yesterday is there already
    before = net.history()[HUB]
    r = next(o for o in net.offers_now()[0] if o["hub_id"] == HUB)
    run = net.claim("asha", "Asha", "33333333-0000-4000-8000-000000000001", r["drop_id"], HUB, [r["lines"][0]], "tempo")
    net.handover(HUB, "hub", run["run_id"], [run["total"]])
    real = net.now()
    monkeypatch.setattr(net, "now", lambda: real + 86400)
    assert net.record_demand() is True and net.record_demand() is False
    assert net.history()[HUB] == (before + [run["total"]])[-60:]


# ---------- roads ----------

@pytest.fixture
def mapped(net, monkeypatch):
    """Stands in for Amazon Location Service. Boto checks every request against the real service's definition."""
    from botocore.stub import ANY, Stubber
    monkeypatch.setenv("ROADS", "on")
    c = boto3.client("geo-routes", region_name="ap-south-1")
    stub, asked = Stubber(c), []
    monkeypatch.setattr(roads, "_client", c)

    def answer(size, bad=False):
        cells = [[{"Distance": 0 if i == j else 1000 * (1 + (3 * i + j) % 5), "Duration": 60, **({"Error": "NoRoute"} if bad and i != j else {})} for j in range(size)] for i in range(size)]
        asked.append(size)
        stub.add_response("calculate_route_matrix", {"ErrorCount": 0, "RouteMatrix": cells, "RoutingBoundary": {"Unbounded": True}, "PricingBucket": "Core"},
                          {"Origins": ANY, "Destinations": ANY, "TravelMode": "Car", "OptimizeRoutingFor": "ShortestRoute", "RoutingBoundary": {"Unbounded": True}})
    stub.activate()
    return stub, answer


def test_road_distances_are_used_once_found_and_never_asked_for_twice(net, mapped):
    stub, answer = mapped
    straight = net.preview_trip(HUB, [], "car")                                               # nothing queued: the service fails
    assert straight["by_road"] is False and straight["km"] > 0
    answer(len(straight["stops"]) + 1)
    ids = [s["drop_id"] for s in straight["stops"]]
    plan = net.preview_trip(HUB, ids, "car")
    assert plan["by_road"] is True and plan["km"] == int(plan["km"]) and plan["km"] <= plan["apart_km"]
    again = net.preview_trip(HUB, ids, "car")                                                 # would fail if it asked again
    assert again == plan
    net.claim_trip("asha", "Asha", HUB, ids, "car")
    runs = sorted((r for r in net.scan("RUNS") if r["kind"] == "run"), key=lambda r: r["stop"])
    assert [r["drop_id"] for r in runs] == [s["drop_id"] for s in plan["stops"]] and runs[0]["trip_km"] == plan["km"]


def test_no_road_or_too_many_lookups_falls_back_to_straight_lines(net, mapped, monkeypatch):
    stub, answer = mapped
    ids = [s["drop_id"] for s in net.preview_trip(HUB, [], "car")["stops"]]
    answer(len(ids) + 1, bad=True)
    assert net.preview_trip(HUB, ids, "car")["by_road"] is False
    monkeypatch.setattr(roads, "DAY_LIMIT", 2)
    answer(len(ids) + 1)
    assert net.preview_trip(HUB, ids, "car")["by_road"] is False and stub._queue                # the limit is reached, so it was not asked


def test_one_way_roads_change_the_order():
    hub, a, b = dict(lat=0, lng=0), dict(drop_id="a", lat=0, lng=1), dict(drop_id="b", lat=0, lng=2)
    cost = {("hub", "a"): 9, ("a", "b"): 1, ("b", "hub"): 1, ("hub", "b"): 1, ("b", "a"): 1, ("a", "hub"): 1}
    order, length = allocator.route(hub, [a, b], lambda x, y: cost[x.get("drop_id", "hub"), y.get("drop_id", "hub")])
    assert [s["drop_id"] for s in order] == ["b", "a"] and length == 3


# ---------- one hub's plan ----------

def test_one_hubs_plan_is_the_same_as_its_part_of_the_whole(net):
    whole = net.offers_now()[0]
    for h in net.scan("HUBS"):
        assert net.hub_plan(h["hub_id"])[0] == [o for o in whole if o["hub_id"] == h["hub_id"]]


def test_a_claim_is_safe_when_the_index_is_behind(net, monkeypatch):
    stale = {h["hub_id"]: net.drops_of(h["hub_id"]) for h in net.scan("HUBS")}
    monkeypatch.setattr(net, "drops_of", lambda h: json.loads(json.dumps(stale[h])))           # as if the index had stopped
    o = next(o for o in net.offers_now()[0] if o["total"] == o["need"] <= 10)
    args = (o["drop_id"], o["hub_id"], o["lines"], "bike")
    net.claim("asha", "Asha", "33333333-0000-4000-8000-000000000001", *args)
    with pytest.raises(Problem):
        net.claim("ravi", "Ravi", "33333333-0000-4000-8000-000000000002", *args)
    books_balance(net)


def test_screens_are_light_and_remembered_for_a_moment(net, monkeypatch):
    assert len(json.dumps(call("GET", "/volunteer", ASHA)[1])) < 40000
    one = app.handler({"rawPath": "/volunteer", "queryStringParameters": {"hub": HUB}, "requestContext": {"http": {"method": "GET"}, "authorizer": {"jwt": {"claims": {
        "cognito:username": "demo-asha", "cognito:groups": "[volunteer]"}}}}})
    offers = json.loads(one["body"])["offers"]
    assert offers and {o["hub_id"] for o in offers} == {HUB} and len(one["body"]) < 25000
    assert len(call("GET", "/areas", ASHA)[1]["areas"]) > 190
    monkeypatch.setattr(store, "PLAN_SECONDS", 60)
    reads = []
    real = store.scan
    monkeypatch.setattr(store, "scan", lambda t: reads.append(t) or real(t))
    store.offers_lately(); store.offers_lately()
    assert reads.count("DROPS") <= 1
    net.take_in(HUB, "h", "blanket", 1, False)
    store.offers_lately()
    assert reads.count("DROPS") >= 1 and store._recent


# ---------- messages ----------

def test_the_right_people_are_told_and_only_once(net):
    o = next(o for o in net.offers_now()[0] if o["hub_id"] == HUB)
    ask = dict(run_id="33333333-0000-4000-8000-000000000001", drop_id=o["drop_id"], hub_id=HUB, lines=o["lines"][:1], vehicle="tempo", key="key-12345678")
    call("POST", "/runs", ASHA, ask); call("POST", "/runs", ASHA, ask)
    assert [to for to, _ in notify.SENT] == [f"hub:{HUB}"]
    people.tell_safety(lambda *_: None)
    texts = dict(notify.SENT)
    assert f"safety:{HUB}" in texts and "volunteers" in texts and "Raju" not in json.dumps(notify.SENT)


def test_messages_go_out_filtered_and_never_break_a_change(net, monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "off")
    topic = boto3.client("sns").create_topic(Name="t")["TopicArn"]
    monkeypatch.setenv("MESSAGES_TOPIC", topic)
    assert call("POST", "/alerts", ASHA, {"where": "asha@example.com"})[0] == 200
    subs = boto3.client("sns").list_subscriptions_by_topic(TopicArn=topic)["Subscriptions"]
    rule = json.loads(boto3.client("sns").get_subscription_attributes(SubscriptionArn=subs[0]["SubscriptionArn"])["Attributes"]["FilterPolicy"])
    assert rule == {"to": ["user:demo-asha", "volunteers"]}
    call("POST", "/alerts", ASHA, {"where": "98000 00000"})
    assert [s["Endpoint"] for s in boto3.client("sns").list_subscriptions_by_topic(TopicArn=topic)["Subscriptions"]] == ["+919800000000"]
    assert call("GET", "/alerts", ASHA)[1] == {"kind": "sms", "hint": "+9...0000"}
    for bad in ("+1 900 555 0100", "hello", "a@b"):
        assert call("POST", "/alerts", ASHA, {"where": bad})[0] == 400
    monkeypatch.setenv("MESSAGES_TOPIC", "arn:aws:sns:ap-south-1:123456789012:gone")
    notify.tell("volunteers", "still fine")                                                   # logged, not raised
    monkeypatch.setenv("DEMO_MODE", "on")
    assert call("POST", "/alerts", ASHA, {"where": "asha@example.com"})[0] == 403


# ---------- sign-in ----------

def test_signing_in_with_a_password(monkeypatch):
    with mock_aws():
        c = boto3.client("cognito-idp")
        pool = c.create_user_pool(PoolName="p", Schema=[{"Name": "scope", "AttributeDataType": "String"}])["UserPool"]["Id"]
        app_id = c.create_user_pool_client(UserPoolId=pool, ClientName="c", ExplicitAuthFlows=["ALLOW_ADMIN_USER_PASSWORD_AUTH"])["UserPoolClient"]["ClientId"]
        monkeypatch.setenv("USER_POOL_ID", pool); monkeypatch.setenv("CLIENT_ID", app_id)
        c.create_group(UserPoolId=pool, GroupName="hub")
        c.admin_create_user(UserPoolId=pool, Username="farid", TemporaryPassword="First-pass1", UserAttributes=[{"Name": "name", "Value": "Farid"}])
        c.admin_add_user_to_group(UserPoolId=pool, Username="farid", GroupName="hub")
        wrong = call("POST", "/login", None, {"user": "farid", "password": "nope"}), call("POST", "/login", None, {"user": "nobody", "password": "nope"})
        assert wrong[0] == wrong[1] and wrong[0][0] == 401
        first = call("POST", "/login", None, {"user": "farid", "password": "First-pass1"})[1]
        assert first["new_password"] and "token" not in first
        done = call("POST", "/new-password", None, {"user": "farid", "password": "Second-pass2", "session": first["session"]})
        assert done[0] == 200 and (done[1]["role"], done[1]["user"]) == ("hub", "farid")          # the simulator leaves the name out of its tokens
        assert call("POST", "/login", None, {"user": "farid", "password": "Second-pass2"})[1]["role"] == "hub"
        assert call("POST", "/login", None, {"user": "", "password": ""})[0] == 400


# ---------- Hindi ----------

def test_every_error_a_shelter_can_meet_is_in_hindi():
    """Each message written in people.py, pickups.py and app.py, and the general ones in store.py, has a Hindi line."""
    hindi = (ROOT / "web" / "hindi.js").read_text()
    exact = set(json.loads(f'"{m}"') for m in re.findall(r'^\s*"((?:[^"\\]|\\.)*)":', hindi, re.M)) | set(re.findall(r'"((?:[^"\\]|\\.)*)": "', hindi))
    rules = [re.compile(m) for m in re.findall(r"^\s*\[/(.*?)/,", hindi, re.M)]
    missing = []
    for f in ("people.py", "pickups.py", "notify.py", "app.py", "store.py"):
        source = (ROOT / "backend" / f).read_text()
        if f == "store.py":                                      # its volunteer, hub and admin parts have no Hindi page
            source = source.split("# ---------- volunteer ----------")[0] + source.split("# ---------- shelter supplies ----------")[1].split("# ---------- admin ----------")[0]
        for kind, message in re.findall(r'raise Problem\((f?)"((?:[^"\\]|\\.)*)"', source):
            plain = re.sub(r"\{[^}]*\}", "7", message)
            if plain not in exact and not any(r.fullmatch(plain) for r in rules):
                missing.append(f"{f}: {message}")
    assert not missing, "\n".join(missing)
