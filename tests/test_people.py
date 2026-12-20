import json
import pytest
import allocator
import app
import people
import tick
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
NAMES = ("Kanta", "Suresh", "Bablu", "Raju", "Salma", "Grey shawl", "Steps by the old bridge")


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
    row = net.get("DROPS", B)
    net.db().put_item(TableName=net.T["DROPS"], Item=net._pack({**row, "held": row["free_beds"] - 1}))   # one bed left
    people.request_move(ASHA, {"near": A, "to": B, "women": 1, "agreed": True})
    with pytest.raises(Problem) as e:
        move(net)
    assert e.value.status == 409


def test_no_answer_frees_the_beds(net, monkeypatch):
    move(net)
    later = net.now() + 3601
    monkeypatch.setattr(people, "now", lambda: later)
    assert people.follow_up_moves() == 1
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


def test_every_role_is_kept_to_its_own_routes(net, monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "off")                       # alerts refuse everyone in the demo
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
    assert {(a["name"], a["why"]) for a in views.shelter_view(LANTERN)["alerts"]} >= {("Suresh", "medicine"), ("Bablu", "missed_visit")}
    p = net.get("PEOPLE", BABLU)
    soon = {**p, "last_seen": net.now() - 40 * people.DAY}                    # comes about every 30 days: not yet odd
    assert people.alert_for(soon) is None and people.alert_for({**p, "dont_look": True}) is None
    assert people.alert_for({**p, "visits": p["visits"][:2]}) is None         # no pattern yet
    assert people.alert_for({**p, "last_seen": net.now() - 200 * people.DAY}) is None   # long gone: stop asking


# ---------- cards and counts ----------

def test_cards(net):
    good = dict(name="", stays="men", years=40, needs=["no_stairs"], agreed=True)
    for bad in ({"agreed": False}, {"needs": ["tb"]}, {"years": 17}, {"years": None}, {"child_ages": [18]}, {"child_ages": "4"}, {"stays": "x"}, {"contact_phone": "call me"}):
        with pytest.raises(Problem):
            people.add_card(LANTERN, {**good, **bad})
    pid = people.add_card(LANTERN, good)["person_id"]
    assert pid in json.dumps(views.shelter_view(LANTERN)["people"])
    people.remove_card(LANTERN, pid)
    assert net.get("PEOPLE", pid) is None


def test_one_tap_count_and_turned_away(net):
    people.tonight(B, {"same": True})
    assert not people.beds_stale(net.get("DROPS", B))
    spot = next(d["drop_id"] for d in net.scan("DROPS") if d["type"] == "street")
    m = people.request_move(ASHA, {"near": spot, "to": B, "women": 1, "agreed": True})["move_id"]
    for me in (ASHA, RAVI):
        with pytest.raises(Problem):
            people.turned_away(me, m)                                        # the shelter has not said yes
    people.answer_move(MARIGOLD, m, True)
    with pytest.raises(Problem):
        people.turned_away(RAVI, m)
    people.turned_away(ASHA, m)
    with pytest.raises(Problem):
        people.turned_away(ASHA, m)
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
    assert call("POST", "/people/check-in", LANTERN, {"card": ["x"]})[0] == 400
    assert call("POST", "/beds/said-no", ASHA, {"shelter": B, "why": ["x"]})[0] == 400
    assert call("POST", "/shelter/tonight", LANTERN, {"children": 1})[0] == 400


# ---------- families, children and where people have been ----------

def test_a_family_is_shown_together_and_a_split_one_is_noticed_without_saying_where(net):
    seen = {p["name"]: p for p in views.shelter_view(LANTERN)["people"]}
    assert seen["Geeta"]["family_id"] == seen["Mohan"]["family_id"] and seen["Geeta"]["child_ages"] == [4, 7]
    assert not seen["Geeta"]["family_apart"]
    m = people.request_move(LANTERN, {"to": B, "people": [GEETA], "agreed": True})["move_id"]
    people.answer_move(MARIGOLD, m, True)
    people.arrived(MARIGOLD, m, {"people": [GEETA]})
    view = views.shelter_view(LANTERN)
    assert next(p for p in view["people"] if p["name"] == "Mohan")["family_apart"]
    assert "Marigold" not in json.dumps(view["people"])


def test_a_family_joins_up_when_cards_are_made(net):
    pid = people.add_card(LANTERN, dict(name="Meena", stays="women", years=30, child_ages=[2], agreed=True, family_with="H2CF7W5Y"))["person_id"]
    a, b = net.get("PEOPLE", pid), net.get("PEOPLE", "H2CF7W5Y")
    assert a["family_id"] == b["family_id"] and a["family_adults"] == b["family_adults"] == 2


def test_each_stay_is_kept_with_its_dates(net):
    people.mark(LANTERN, KAMLA, "left")
    people.check_in(MARIGOLD, KAMLA)
    past = net.get("PEOPLE", KAMLA)["history"]
    assert [x["shelter"] for x in past[-2:]] == ["Lantern House", "Marigold House"] and past[-2]["to"] and not past[-1]["to"]


def test_the_made_up_people_add_up(net):
    """Every shelter's headcount comes from the people in it, and nobody is under 18 with a card of their own."""
    everyone = list(net.everyone())
    for d in (d for d in net.scan("DROPS") if d["type"] == "shelter"):
        cards = [p for p in everyone if p["shelter_id"] == d["drop_id"] and p["status"] == "here"]
        assert sum(1 + p["children"] for p in cards) <= allocator.people_in(d) == d["beds_total"] - d["free_beds"]
        if d["shelter_for"] in ("men", "women"):
            assert {p["stays"] for p in cards} <= {d["shelter_for"]}
    for p in everyone:
        assert p["years"] >= 18 and p["children"] == len(p["child_ages"]) and all(0 <= a < 18 for a in p["child_ages"])
        assert all(x["from"] <= (x["to"] or net.now()) for x in p["history"]) and p["visits"] == sorted(p["visits"])


def test_the_summary_holds_totals_only(net):
    text_ = json.dumps(net.get("META", "people"))
    assert not any(name in text_ for name in NAMES) and KAMLA not in text_
    assert all(f["people"] >= people.FEWEST for f in net.get("META", "people")["flows"])


# ---------- bed counts ----------

def test_bed_counts_follow_people_in_and_out(net):
    count = lambda place: (allocator.people_in(net.get("DROPS", place)), net.get("DROPS", place)["free_beds"])
    a, b = count(A), count(B)
    people.mark(LANTERN, KAMLA, "left")
    assert count(A) == (a[0] - 1, a[1] + 1)
    people.mark(LANTERN, KAMLA, "seen"); people.mark(LANTERN, KAMLA, "seen")
    assert count(A) == a
    people.check_in(MARIGOLD, KAMLA)                                         # walked there without telling anyone
    assert count(A) == (a[0] - 1, a[1] + 1) and count(B) == (b[0] + 1, b[1] - 1)
    people.add_card(MARIGOLD, dict(stays="women", years=30, child_ages=[3], agreed=True, new_tonight=True))
    assert count(B) == (b[0] + 3, b[1] - 3)


def test_a_missed_move_then_coming_back_leaves_the_count_right(net, monkeypatch):
    before = net.get("DROPS", A)
    people.answer_move(MARIGOLD, move(net), True)
    later = net.now() + people.ARRIVE_MINUTES * 60 + 1
    monkeypatch.setattr(people, "now", lambda: later)
    people.follow_up_moves()
    assert net.get("DROPS", A)["free_beds"] == before["free_beds"] + 1
    people.check_in(LANTERN, KAMLA)
    after = net.get("DROPS", A)
    assert (after["free_beds"], allocator.people_in(after), after["women"]) == (before["free_beds"], allocator.people_in(before), before["women"])


# ---------- what the review found ----------

def test_one_volunteer_cannot_hold_the_citys_beds(net):
    near = [d["drop_id"] for d in net.scan("DROPS") if d["type"] == "shelter" and d["shelter_for"] == "men" and people.beds_left(d) >= 6][:4]
    ask = lambda to, men=1: people.request_move(ASHA, {"near": A, "to": to, "men": men, "agreed": True})["move_id"]
    with pytest.raises(Problem):
        ask(near[0], 7)
    first = ask(near[0]); ask(near[1])
    with pytest.raises(Problem) as e:
        ask(near[2])
    assert e.value.status == 409
    people.cancel_move(ASHA, first)
    ask(near[2])


def test_women_only_shelters_and_childrens_homes_stay_unnamed_until_pickup(net):
    hidden = {d["drop_id"]: d["name"] for d in net.scan("DROPS") if d.get("shelter_for") == "women" or d["type"] == "home"}
    text_ = json.dumps(call("GET", "/volunteer", ASHA))
    assert not [n for n in hidden.values() if n in text_]
    offer = next(o for o in net.offers_now()[0] if net.get("DROPS", o["drop_id"]).get("shelter_for") == "women")
    name, place = hidden[offer["drop_id"]], net.get("PRIVATE", offer["drop_id"])["place"]
    run = "22222222-0000-4000-8000-000000000001"
    said = call("POST", "/runs", ASHA, {"run_id": run, "drop_id": offer["drop_id"], "hub_id": offer["hub_id"], "lines": offer["lines"][:1], "vehicle": "tempo"})
    assert said[0] == 200
    for text_ in (json.dumps(said), json.dumps(call("GET", "/volunteer", ASHA))):
        assert name not in text_ and place not in text_
    net.handover(offer["hub_id"], "hub", run, [offer["lines"][0]["qty"]])
    assert place in json.dumps(call("GET", "/volunteer", ASHA))


def test_a_checker_who_vanishes_does_not_block_the_check(net, monkeypatch):
    people.accept_check(ASHA, CHECK)
    people.reassign(FARIDA, CHECK)                                           # by hand
    people.accept_check(RAVI, CHECK); people.brief(FARIDA, CHECK, True)
    assert people.chase_checks() == 0
    later = net.now() + people.CHECK_HOURS * 3600 + 1
    monkeypatch.setattr(people, "now", lambda: later)
    assert people.chase_checks() == 1                                        # or by itself
    people.accept_check(ASHA, CHECK)
    with pytest.raises(Problem):
        people.report_check(RAVI, CHECK, "safe")


def test_one_broken_row_does_not_stop_the_timer(net, monkeypatch):
    m = move(net)
    people.answer_move(MARIGOLD, m, True)
    bad = people.request_move(ASHA, {"near": A, "to": next(d["drop_id"] for d in net.scan("DROPS") if d["type"] == "shelter" and d["shelter_for"] == "men" and d["free_beds"] > 2),
                                     "men": 1, "agreed": True})["move_id"]
    net.db().delete_item(TableName=net.T["DROPS"], Key={"drop_id": {"S": net.get("MOVES", bad)["to_id"]}})
    later = net.now() + people.ARRIVE_MINUTES * 60 + 1
    monkeypatch.setattr(people, "now", lambda: later)
    with pytest.raises(RuntimeError) as e:                                   # loud, so the alarm goes off
        tick.handler()
    assert "follow up move" in str(e.value)
    assert net.get("MOVES", m)["status"] == "NO_SHOW" and net.get("PEOPLE", KAMLA)["check_id"]


def test_a_claim_is_released_even_if_its_place_was_deleted(net, monkeypatch):
    o = next(o for o in net.offers_now()[0] if o["hub_id"] == HUB)
    stock = net.get("HUBS", HUB)["stock"]
    net.claim("asha", "Asha", "22222222-0000-4000-8000-000000000002", o["drop_id"], HUB, o["lines"], "tempo")
    net.db().delete_item(TableName=net.T["DROPS"], Key={"drop_id": {"S": o["drop_id"]}})
    later = net.now() + 3600
    monkeypatch.setattr(net, "now", lambda: later)
    assert net.expire_old_claims() == 1 and net.get("HUBS", HUB)["stock"] == stock


def test_the_safety_person_is_emailed_once_per_step_with_no_personal_details(net):
    sent = []
    people.tell_safety(lambda s, m: sent.append(s + m)); people.tell_safety(lambda s, m: sent.append(s + m))
    assert len(sent) == 1 and "Kashmere Gate" in sent[0]
    assert not any(x in sent[0] for x in (*NAMES, "Lantern", RAJU))
    people.accept_check(ASHA, CHECK); people.hand_back(ASHA, CHECK)
    people.tell_safety(lambda s, m: sent.append(s + m))
    assert len(sent) == 2


def test_if_the_email_fails_it_is_tried_again(net):
    def broken(s, m):
        raise RuntimeError("no network")
    assert people.tell_safety(broken) == 0 and net.FAILED
    sent = []
    assert people.tell_safety(lambda s, m: sent.append(s)) == 1


def test_a_reason_counts_once_a_day_from_each_volunteer(net):
    before = net.get("DROPS", B)["said_no"].get("theft", 0)
    people.said_no(ASHA, B, "theft")
    with pytest.raises(Problem):
        people.said_no(ASHA, B, "theft")
    people.said_no(RAVI, B, "theft")
    assert net.get("DROPS", B)["said_no"]["theft"] == before + 2


def test_every_field_survives_nonsense(net):
    """Each field in turn gets every kind of wrong value, on every route. Never a crash."""
    import re
    ids = {"runs": CHECK, "checks": CHECK, "people": KAMLA, "moves": "old-move-0001"}
    scope = {"hub": HUB, "safety": HUB, "shelter": A}
    junk = ([], {}, [[]], [{}], "x" * 5000, "", -1, 1.5, 10 ** 30, True, {"a": [1]})
    for verb, pattern, role, _ in app.ROUTES:
        if verb != "POST" or not role:
            continue
        role = role if isinstance(role, str) else role[0]
        path = pattern.replace("(seen|left)", "seen")
        path = re.sub(r"\(\[\\w-\]\+\)|\(\\w\+\)", ids.get(path.split("/")[1], "x1"), path)
        me = dict(user="u", name="u", role=role, scope=scope.get(role, "-"))
        for value in junk:
            for extra in ({}, {"item": "blanket", "vehicle": "bike", "run_id": CHECK, "agreed": True}):
                assert call("POST", path, me, {**dict.fromkeys(app.SHAPES, value), **extra})[0] < 500, (path, value)
        for field in app.SHAPES:
            assert call("POST", path, me, {"item": "blanket", "vehicle": "bike", "agreed": True, field: {"a": 1}})[0] < 500, (path, field)


def test_year_and_tonight_are_kept_apart(net):
    s = net.get("META", "people")
    assert s["men"] + s["women"] == s["here"] and s["year_men"] <= s["cards"] and s["here_children"] <= s["children"]


# ---------- the same request, sent twice ----------

KEY = "33333333-0000-4000-8000-000000000001"
DESK = dict(user="demo-hub", name="Kashmere Gate hub", role="hub", scope=HUB)
FIFTY = {"item": "blanket", "qty": 50, "used": False, "key": KEY}


def ready(net):
    return net.get("HUBS", HUB)["stock"]["blanket"]


def test_a_donation_sent_twice_is_counted_once(net):
    start = ready(net)
    first, second = call("POST", "/hub/take-in", DESK, FIFTY), call("POST", "/hub/take-in", DESK, FIFTY)
    assert first[0] == second[0] == 200 and "repeated" not in first[1] and second[1]["repeated"]
    assert ready(net) == start + 50
    call("POST", "/hub/take-in", DESK, {**FIFTY, "key": KEY[:-1] + "2"})         # a real second donation still counts
    assert ready(net) == start + 100


def test_the_reply_was_lost_but_the_donation_was_saved(net, monkeypatch):
    start, real = ready(net), net.db().transact_write_items

    def saved_then_dropped(**kw):
        real(**kw)
        raise ConnectionError("reply lost")
    with monkeypatch.context() as m:
        m.setattr(net.db(), "transact_write_items", saved_then_dropped)
        assert call("POST", "/hub/take-in", DESK, FIFTY)[0] == 500
    assert call("POST", "/hub/take-in", DESK, FIFTY)[1]["repeated"] and ready(net) == start + 50


def test_two_copies_arriving_together_are_counted_once(net, monkeypatch):
    start, real, raced = ready(net), net.db().transact_write_items, []

    def slow(**kw):
        if not raced:
            raced.append(1)
            import contextvars
            contextvars.copy_context().run(call, "POST", "/hub/take-in", DESK, FIFTY)
        return real(**kw)
    monkeypatch.setattr(net.db(), "transact_write_items", slow)
    assert call("POST", "/hub/take-in", DESK, FIFTY)[1]["repeated"] and ready(net) == start + 50


def test_a_changed_number_with_the_same_key_is_questioned_not_swallowed(net):
    start = ready(net)
    call("POST", "/hub/take-in", DESK, FIFTY)
    assert call("POST", "/hub/take-in", DESK, {**FIFTY, "qty": 60})[0] == 409 and ready(net) == start + 50


def test_a_refused_request_can_be_corrected_and_sent_again(net):
    worn = {"item": "blanket", "clean": 4999, "worn": 0, "key": KEY}
    assert call("POST", "/hub/washed", DESK, worn)[0] == 400
    assert call("POST", "/hub/washed", DESK, {**worn, "clean": 1})[0] == 200


def test_other_entries_are_safe_to_repeat_too(net):
    admin = dict(user="demo-admin", name="Meera", role="admin", scope="-")
    wash = net.get("HUBS", HUB)["wash"]["blanket"]
    cards = sum(1 for _ in net.everyone())
    spot = next(d["drop_id"] for d in net.scan("DROPS") if d["type"] == "street")
    spots = len(net.scan("DROPS"))
    start = ready(net)
    for _ in range(2):
        assert call("POST", "/hub/washed", DESK, {"item": "blanket", "clean": 2, "worn": 1, "key": KEY})[0] == 200
        assert call("POST", "/admin/adjust", admin, {"hub_id": HUB, "item": "blanket", "change": 5, "why": "recount", "key": KEY})[0] == 200
        status, made = call("POST", "/people", LANTERN, {"name": "Zoya", "stays": "women", "years": 30, "agreed": True, "key": KEY})
        assert status == 200 and made["person_id"]
        assert call("POST", "/spots", ASHA, {"near": spot, "type": "street", "place": "By the wall", "condition": "open", "children": 0, "adults": 4, "seniors": 0, "covered": 0, "key": KEY})[0] == 200
        assert call("POST", "/moves", LANTERN, {"to": B, "people": [KAMLA], "agreed": True, "key": KEY})[0] == 200
    assert net.get("HUBS", HUB)["wash"]["blanket"] == wash - 3 and ready(net) == start + 7
    assert sum(1 for _ in net.everyone()) == cards + 1 and len(net.scan("DROPS")) == spots + 1 and net.get("DROPS", B)["held"] == 1
    assert "Zoya" not in json.dumps(net.scan("DONE"))


def test_one_persons_key_means_nothing_to_another(net):
    start = ready(net)
    call("POST", "/hub/take-in", DESK, FIFTY)
    assert "repeated" not in call("POST", "/hub/take-in", {**DESK, "user": "other"}, FIFTY)[1] and ready(net) == start + 100


def test_trips_keep_private_places_private_until_pickup(net):
    hidden = {d["drop_id"]: (d["name"], net.get("PRIVATE", d["drop_id"])["place"]) for d in net.scan("DROPS") if d.get("shelter_for") == "women" or d["type"] == "home"}
    offer = next(o for o in net.offers_now()[0] if o["drop_id"] in hidden and o["total"] == o["need"] <= 40)
    name, place = hidden[offer["drop_id"]]
    ask = {"hub_id": offer["hub_id"], "places": [offer["drop_id"]], "vehicle": "car", "key": KEY}
    plan = call("POST", "/trips/plan", ASHA, ask)
    assert plan[0] == 200 and plan[1]["stops"][0]["at"] is None
    first, again = call("POST", "/trips", ASHA, ask), call("POST", "/trips", ASHA, ask)
    assert first[0] == again[0] == 200 and again[1]["repeated"]
    seen = call("GET", "/volunteer", ASHA)
    for x in (plan, first, seen):
        assert name not in json.dumps(x) and place not in json.dumps(x)
    trip_id = seen[1]["trip"][0]["trip_id"]
    assert call("POST", f"/trips/{trip_id}/handover", {**DESK, "scope": offer["hub_id"]})[0] == 200
    assert place in json.dumps(call("GET", "/volunteer", ASHA))
