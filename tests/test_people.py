import json
import pytest
import app
import people
import views
from store import Problem

A, B, HUB = "place-001", "place-002", "kashmere-gate"
LANTERN = dict(user="demo-shelter", name="Lantern House", role="shelter", scope=A)
MARIGOLD = dict(user="demo-shelter-2", name="Marigold House", role="shelter", scope=B)
FARIDA = dict(user="demo-safety", name="Farida", role="safety", scope=HUB)
ASHA = dict(user="demo-asha", name="Asha", role="volunteer", scope="-")
RAVI = dict(user="demo-ravi", name="Ravi", role="volunteer", scope="-")
KAMLA, SURESH, BABLU, RAJU, GEETA = "K7MX2P4Q", "R3WH8T6N", "B5QY9C2F", "M9RK6B3T", "N8DV4K7R"
CHECK = "11111111-0000-4000-8000-000000000001"
NAMES = ("Kanta", "Suresh", "Bablu", "Raju", "Salma", "Grey shawl", "old bridge")


def move(net, to=B, **k):
    return people.request_move(LANTERN, {"to": to, "people": [KAMLA], "agreed": True, **k})["move_id"]


def call(method, path, me=None, body=None):
    ctx = {"http": {"method": method}}
    if me:
        ctx["authorizer"] = {"jwt": {"claims": {"cognito:username": me["user"], "name": me["name"],
                                                "cognito:groups": f"[{me['role']}]", "custom:scope": me["scope"]}}}
    r = app.handler({"requestContext": ctx, "rawPath": path, "body": json.dumps(body or {})})
    return r["statusCode"], json.loads(r["body"])


# ---------- where people are sent ----------

def test_a_woman_is_offered_women_only_places_first_and_never_a_mens_shelter(net):
    beds = people.find_beds(ASHA, {"near": next(d["drop_id"] for d in net.scan("DROPS") if d["type"] == "street"), "women": 1})["beds"]
    kinds = [b["shelter_for"] for b in beds]
    assert kinds[0] == "women" and "men" not in kinds and "family" not in kinds
    assert all(b["womens_room"] for b in beds if b["shelter_for"] == "mixed")
    assert kinds == sorted(kinds, key=["women", "mixed"].index)
    mixed = [b["women"] for b in beds if b["shelter_for"] == "mixed"]
    assert mixed == sorted(mixed, reverse=True)


def test_volunteers_do_not_see_which_shelter_is_women_only_until_it_accepts(net):
    spot = next(d["drop_id"] for d in net.scan("DROPS") if d["hub_id"] == HUB and d["type"] == "street")
    beds = people.find_beds(ASHA, {"near": spot, "women": 1})["beds"]
    assert all(b["name"] == "Women-only shelter" and b["km"] is None for b in beds if b["shelter_for"] == "women")
    m = people.request_move(ASHA, {"near": spot, "to": B, "women": 1, "agreed": True})["move_id"]
    assert "Marigold" not in json.dumps(call("GET", "/volunteer", ASHA))
    people.answer_move(MARIGOLD, m, True)
    assert "Marigold" in json.dumps(call("GET", "/volunteer", ASHA))
    assert "Marigold" not in json.dumps(call("GET", "/volunteer", RAVI))


def test_families_and_men(net):
    family = people.find_beds(LANTERN, {"men": 1, "women": 1, "children": 2})["beds"]
    assert family and all(b["shelter_for"] in ("family", "mixed") for b in family) and family[0]["shelter_for"] == "family"
    assert {b["shelter_for"] for b in people.find_beds(LANTERN, {"men": 2})["beds"]} <= {"men", "mixed"}


def test_children_alone_and_childrens_homes_are_refused(net):
    with pytest.raises(Problem) as e:
        people.find_beds(ASHA, {"near": B, "children": 2})
    assert "1098" in e.value.message
    home = next(d["drop_id"] for d in net.scan("DROPS") if d["type"] == "home")
    with pytest.raises(Problem):
        people.request_move(LANTERN, {"to": home, "men": 1, "agreed": True})


def test_nobody_is_moved_without_agreeing(net):
    with pytest.raises(Problem):
        move(net, agreed=False)
    with pytest.raises(Problem):
        people.request_move(ASHA, {"near": A, "to": B, "people": [KAMLA], "agreed": True})


# ---------- a move, start to finish ----------

def test_move_holds_beds_then_updates_both_shelters(net):
    a, b = net.get("DROPS", A), net.get("DROPS", B)
    m = move(net)
    assert net.get("DROPS", B)["held"] == 1 and people.beds_left(net.get("DROPS", B)) == b["free_beds"] - 1
    seen = views.shelter_view(MARIGOLD)["moves_in"][0]
    assert seen["needs"] == ["no_stairs"] and seen["names"] == []            # needs first, name after
    people.answer_move(MARIGOLD, m, True)
    assert views.shelter_view(MARIGOLD)["moves_in"][0]["names"][0]["name"] == "Kanta"
    people.arrived(MARIGOLD, m, {"people": [KAMLA]})
    a2, b2, p = net.get("DROPS", A), net.get("DROPS", B), net.get("PEOPLE", KAMLA)
    assert (p["shelter_id"], p["status"]) == (B, "here")
    assert (b2["held"], b2["free_beds"], b2["seniors"], b2["women"]) == (0, b["free_beds"] - 1, b["seniors"] + 1, b["women"] + 1)
    assert (a2["free_beds"], a2["seniors"], a2["women"]) == (1, a["seniors"] - 1, a["women"] - 1)
    assert b2["need"]["blanket"] == b["need"]["blanket"] + 1                 # supplies follow
    with pytest.raises(Problem):
        people.open_card(LANTERN, KAMLA)                                     # the old shelter can no longer look


def test_last_beds_cannot_be_promised_twice(net):
    free = people.beds_left(net.get("DROPS", B))
    people.request_move(ASHA, {"near": A, "to": B, "women": free, "agreed": True})
    with pytest.raises(Problem) as e:
        move(net)
    assert e.value.status == 409


def test_no_answer_frees_the_beds(net, monkeypatch):
    move(net)
    later = net.now() + 3601
    monkeypatch.setattr(people, "now", lambda: later)
    people.follow_up_moves()
    assert net.get("DROPS", B)["held"] == 0 and net.get("PEOPLE", KAMLA)["status"] == "here"


def test_no_show_opens_a_check_by_itself_once(net, monkeypatch):
    people.answer_move(MARIGOLD, move(net), True)
    later = net.now() + people.ARRIVE_MINUTES * 60 + 1
    monkeypatch.setattr(people, "now", lambda: later)
    people.follow_up_moves(); people.follow_up_moves()
    mine = [c for c in net.scan("CHECKS") if c["person_id"] == KAMLA]
    assert [(c["reason"], c["status"], c["hub_id"]) for c in mine] == [("no_show", "OPEN", HUB)]
    assert net.get("DROPS", B)["held"] == 0
    people.check_in(MARIGOLD, KAMLA.lower())                                 # turns up late: the check ends
    assert net.get("CHECKS", mine[0]["check_id"])["outcome"] == "safe"


def test_one_of_two_arrives(net):
    m = people.request_move(LANTERN, {"to": B, "people": [KAMLA, GEETA], "agreed": True})["move_id"]
    people.answer_move(MARIGOLD, m, True)
    b = net.get("DROPS", B)
    assert people.arrived(MARIGOLD, m, {"people": [GEETA]}) == {"missing": 1}
    assert net.get("DROPS", B)["children"] == b["children"] + 2
    assert net.get("PEOPLE", KAMLA)["check_id"] and not net.get("PEOPLE", GEETA)["check_id"]


# ---------- who can see whom ----------

def test_names_never_reach_admins_hubs_volunteers_or_the_public(net):
    hub = dict(user="h", name="h", role="hub", scope=HUB)
    admin = dict(user="a", name="a", role="admin", scope="-")
    for path, me in (("/stats", None), ("/admin", admin), (f"/admin/hub/{HUB}", admin), ("/hub", hub), ("/volunteer", ASHA),
                     ("/safety", FARIDA), ("/shelter", MARIGOLD)):
        status, body = call("GET", path, me)
        assert status == 200
        for name in NAMES:
            assert name not in json.dumps(body) or (name == "Salma" and me is MARIGOLD), (path, name)


def test_every_role_is_kept_to_its_own_routes(net):
    roles = {r: dict(user="u", name="u", role=r, scope={"hub": HUB, "safety": HUB, "shelter": A}.get(r, "-"))
             for r in ("admin", "volunteer", "hub", "safety", "shelter")}
    for method, pattern, allowed, _ in app.ROUTES:
        if allowed is None:
            continue
        path = pattern.replace(r"([\w-]+)", "x1").replace(r"(\w+)", "x1").replace("(seen|left)", "seen")
        allowed = allowed if isinstance(allowed, tuple) else (allowed,)
        assert call(method, path)[0] == 401
        for r, me in roles.items():
            assert (call(method, path, me)[0] == 403) == (r not in allowed), (path, r)


def test_a_shelter_cannot_open_another_shelters_card_or_learn_it_exists(net):
    missing, other = call("POST", "/people/ZZZZZZZZ/open", MARIGOLD), call("POST", f"/people/{KAMLA}/open", MARIGOLD)
    assert missing == other and other[0] == 404


def test_card_only_opens_during_a_check_and_every_look_is_logged(net):
    card = people.check_card(FARIDA, CHECK)["card"]
    assert card["name"] == "Raju" and "person_id" not in card
    assert [(e["actor"], e["person_id"]) for e in net.scan("ACCESS")] == [("demo-safety", RAJU)]
    with pytest.raises(Problem):
        people.check_card({**FARIDA, "scope": "narela"}, CHECK)
    people.close_check(FARIDA, CHECK, "safe", False)
    with pytest.raises(Problem):
        people.check_card(FARIDA, CHECK)


def test_if_the_look_cannot_be_logged_the_card_is_not_shown(net, monkeypatch):
    def broken(**kw):
        raise RuntimeError("no log")
    monkeypatch.setattr(net.db(), "transact_write_items", broken)
    assert call("POST", f"/people/{KAMLA}/open", LANTERN)[0] == 500


def test_unsafe_contact_is_never_shown_to_the_safety_person(net):
    p = net.get("PEOPLE", RAJU)
    for contact, dont_look, shown in ((("Brother", "000", False), False, False), (("Friend", "000", True), False, True), (("Friend", "000", True), True, False)):
        p.update(contact=dict(zip(("name", "phone", "safe"), contact)), dont_look=dont_look)
        net.db().put_item(TableName=net.T["PEOPLE"], Item=net._pack(p))
        assert bool(people.check_card(FARIDA, CHECK)["card"]["contact"]) == shown


# ---------- safety checks ----------

def test_volunteer_must_visit_the_hub_and_show_id(net):
    people.accept_check(ASHA, CHECK)
    with pytest.raises(Problem):
        people.accept_check(RAVI, CHECK)
    with pytest.raises(Problem):
        people.report_check(ASHA, CHECK, "safe")                             # has not been to the hub
    with pytest.raises(Problem):
        people.brief(FARIDA, CHECK, False)
    people.brief(FARIDA, CHECK, True)
    with pytest.raises(Problem):
        people.report_check(RAVI, CHECK, "safe")
    people.report_check(ASHA, CHECK, "worried")
    with pytest.raises(Problem):
        people.close_check(FARIDA, CHECK, "worried", False)                  # police first
    people.close_check(FARIDA, CHECK, "worried", True)
    assert views.admin_view()["checks"]["police"] == 1


def test_dont_look_for_me_is_respected_unless_in_danger(net):
    p = net.get("PEOPLE", SURESH)
    net.db().put_item(TableName=net.T["PEOPLE"], Item=net._pack({**p, "dont_look": True}))
    people.start_check(LANTERN, SURESH, "worried")
    check = net.get("PEOPLE", SURESH)["check_id"]
    with pytest.raises(Problem):
        people.ask_volunteers(FARIDA, check, False)
    people.ask_volunteers(FARIDA, check, True)


def test_alerts(net):
    assert {(a["name"], a["why"]) for a in views.shelter_view(LANTERN)["alerts"]} == {("Suresh", "medicine"), ("Bablu", "missed_visit")}
    p = net.get("PEOPLE", BABLU)
    soon = {**p, "last_seen": net.now() - 40 * people.DAY}                    # comes about every 30 days: not yet odd
    assert people.alert_for(soon) is None and people.alert_for({**p, "dont_look": True}) is None
    assert people.alert_for({**p, "visits": p["visits"][:2]}) is None         # no pattern yet


# ---------- cards and counts ----------

def test_cards(net):
    good = dict(name="", stays="men", age="adult", needs=["no_stairs"], agreed=True)
    for bad in ({"agreed": False}, {"needs": ["tb"]}, {"age": "child"}, {"stays": "x"}, {"contact_phone": "call me"}):
        with pytest.raises(Problem):
            people.add_card(LANTERN, {**good, **bad})
    pid = people.add_card(LANTERN, good)["person_id"]
    assert pid in json.dumps(views.shelter_view(LANTERN)["people"])
    people.remove_card(LANTERN, pid)
    assert net.get("PEOPLE", pid) is None


def test_one_tap_count_and_turned_away(net):
    people.tonight(B, {"same": True})
    assert not people.beds_stale(net.get("DROPS", B))
    people.bed_feedback({"kind": "turned_away", "shelter": B})
    d = net.get("DROPS", B)
    assert people.beds_stale(d) and d["turned_away"] == 1
    assert any("told there was no bed" in f["title"] for f in views.admin_view()["flags"])


def test_bad_input_is_refused_politely(net):
    hub = dict(user="h", name="h", role="hub", scope=HUB)
    for q in (-1, 0, 1.5, "5", None, True, 10 ** 9):
        assert call("POST", "/hub/take-in", hub, {"item": "blanket", "qty": q, "used": False})[0] == 400
    for lines in (None, [], ["x"], [{"item": "x"}], [{"item": "blanket", "want": "blanket", "qty": "2"}]):
        assert call("POST", "/runs", ASHA, {"lines": lines, "vehicle": "car", "run_id": "x"})[0] == 400
    for body in ({"people": "x"}, {"people": [1], "agreed": True}, {"people": [["a"]], "agreed": True}, {"agreed": True, "men": 1, "to": 5}):
        assert call("POST", "/moves", LANTERN, body)[0] in (400, 404)
    assert call("POST", "/moves/x1/arrived", LANTERN, {"people": [{}]})[0] in (400, 404)
    assert call("POST", "/people/check-in", LANTERN, {"card": ["x"]})[0] == 404
    assert call("POST", "/beds/feedback", ASHA, {"kind": "said_no", "why": ["x"]})[0] == 400
    assert call("POST", "/shelter/tonight", LANTERN, {"children": 1})[0] == 400
