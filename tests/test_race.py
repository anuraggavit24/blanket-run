"""Real threads, all at once. The claim this project makes is that two people can never get the same blankets.

Runs against the in-memory copy by default. That copy does not make a transaction all-or-nothing between threads,
so a lock does it here. To run it against Amazon's own DynamoDB, as GitHub Actions does:

    docker run -p 8001:8000 amazon/dynamodb-local
    AWS_ENDPOINT_URL_DYNAMODB=http://localhost:8001 python -m pytest tests/test_race.py
"""
import os, random, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from store import Problem
from test_stock import books_balance

REAL = os.environ.get("AWS_ENDPOINT_URL_DYNAMODB")


@pytest.fixture
def stage(request, monkeypatch):
    import local_db, seed_data, store
    if not REAL:
        net, one = request.getfixturevalue("net"), threading.Lock()
        db = store.db()

        def guarded(call):
            def run(**k):
                time.sleep(random.uniform(0, .004))              # let the others in between every read and write
                with one:
                    return call(**k)
            return run
        for name in ("transact_write_items", "get_item", "scan", "query", "put_item"):
            monkeypatch.setattr(db, name, guarded(getattr(db, name)))
        return net
    store._client = None
    for name in store.db().list_tables()["TableNames"]:
        store.db().delete_table(TableName=name)
    local_db.create_tables()
    made = seed_data.rows(3000)
    for t in ("HUBS", "DROPS", "PRIVATE", "LEDGER"):
        for row in made[t]:
            store.db().put_item(TableName=store.T[t], Item=store._pack(row))
    return store


def together(work, people):
    """Everyone waits at the same line, then goes."""
    line = threading.Barrier(len(people))

    def go(who):
        line.wait()
        try:
            return who, work(who)
        except Problem as p:
            return who, p
    with ThreadPoolExecutor(len(people)) as pool:
        return list(pool.map(go, people))


def grab(store, offer, vehicle="bike"):
    return lambda who: store.claim(who.split("#")[0], who, str(uuid.uuid4()), offer["drop_id"], offer["hub_id"],
                                   [{k: x[k] for k in ("item", "want", "qty")} for x in offer["lines"]], vehicle)


def test_twenty_people_tap_the_same_small_place_and_one_gets_it(stage):
    for offer in [o for o in stage.offers_now()[0] if o["total"] == o["need"] <= 10][:5]:
        got = [(w, r) for w, r in together(grab(stage, offer), [f"{offer['drop_id']}-{n}" for n in range(20)]) if isinstance(r, dict)]
        assert len(got) == 1 and got[0][1]["total"] == offer["total"]
        place = stage.get("DROPS", offer["drop_id"])
        assert sum(place["incoming"].values()) == offer["total"]
    books_balance(stage)


def test_two_people_tap_ten_times_each_and_get_one_run_each_at_most(stage):
    offer = next(o for o in stage.offers_now()[0] if o["total"] >= 30)
    got = [r for _, r in together(grab(stage, {**offer, "lines": offer["lines"][:1]}, "tempo"), [f"{w}#{n}" for w in ("asha", "ravi") for n in range(10)]) if isinstance(r, dict)]
    assert 1 <= len(got) <= 2 and len({r["volunteer"] for r in got}) == len(got)
    assert sum(r["total"] for r in got) <= offer["need"]
    books_balance(stage)


def test_a_crowd_at_one_hub_never_takes_more_than_it_has(stage):
    hub_id = max(stage.scan("HUBS"), key=lambda h: h["stock"]["blanket"])["hub_id"]
    offers = [o for o in stage.offers_now()[0] if o["hub_id"] == hub_id]

    def work(who):
        mine = random.Random(who).choice(offers)
        return grab(stage, mine, "tempo")(who)
    results = together(work, [f"crowd-{n}" for n in range(16)])
    got = [r for _, r in results if isinstance(r, dict)]
    assert got and min(stage.get("HUBS", hub_id)["stock"].values()) >= 0
    for d in stage.scan("DROPS"):
        assert all(q <= d["need"].get(i, 0) for i, q in d["incoming"].items())
    books_balance(stage)


def test_the_same_request_sent_many_times_at_once_counts_once(stage):
    before = stage.get("HUBS", "azadpur")["stock"]["blanket"]

    def work(_):
        stage.REQUEST.set({"id": "hub /hub/take-in same-key", "body": "x"})
        return stage.take_in("azadpur", "hub", "blanket", 50, False)
    assert all(isinstance(r, dict) for _, r in together(work, range(10)))
    assert stage.get("HUBS", "azadpur")["stock"]["blanket"] == before + 50
