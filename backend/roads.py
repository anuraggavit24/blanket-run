"""Road distances for trips, from Amazon Location Service.

Each distance is asked for once, then kept, because hubs and places do not move. If the service is off,
slow, or over the day's limit, the trip is planned with straight lines instead and the page says so.
Only positions are sent: never a name, or what kind of place it is.
"""
import os

import boto3
from botocore.config import Config

import allocator
import store

DAY_LIMIT = int(os.environ.get("ROADS_A_DAY", "100"))            # requests to the service. A ceiling on the bill
_client = None


def client():
    global _client
    if _client is None:
        _client = boto3.client("geo-routes", config=Config(connect_timeout=1, read_timeout=3, retries={"total_max_attempts": 1}))
    return _client


def _id(p):
    return p.get("drop_id", "hub")


def _pairs(points):
    return [(a, b) for a in points for b in points if a is not b]


def _ask(points):
    """Every distance between these points, in metres. Roads can be longer one way than the other."""
    spots = [{"Position": [p["lng"], p["lat"]]} for p in points]
    r = client().calculate_route_matrix(Origins=spots, Destinations=spots, TravelMode="Car", OptimizeRoutingFor="ShortestRoute",
                                        RoutingBoundary={"Unbounded": True})
    return {f"{_id(a)}>{_id(b)}": int(cell["Distance"]) for a, row in zip(points, r["RouteMatrix"]) for b, cell in zip(points, row)
            if a is not b and not cell.get("Error")}


def _may_ask():
    today = store.now() // 86400
    used = store.get("META", "roads-used") or {}
    count = used.get("count", 0) if used.get("day") == today else 0
    if count >= DAY_LIMIT:
        return False
    store.note({"meta_id": "roads-used", "day": today, "count": count + 1})
    return True


def between(hub, stops, ask=False):
    """(a function giving the km from one point to another, whether those are real roads)"""
    if os.environ.get("ROADS", "off") != "on" or not stops:
        return allocator.km, False
    key, points = f"roads#{hub['hub_id']}", [hub, *stops]
    known = (store.get("META", key) or {}).get("metres", {})
    missing = [p for p in _pairs(points) if f"{_id(p[0])}>{_id(p[1])}" not in known]
    if missing and ask:
        try:
            if _may_ask():
                known.update(_ask(points))
                store.note({"meta_id": key, "metres": known})
        except Exception as e:                                   # a trip must never fail because a map service did
            print(f'{{"level": "warning", "doing": "road distances", "type": "{type(e).__name__}"}}')
        missing = [p for p in _pairs(points) if f"{_id(p[0])}>{_id(p[1])}" not in known]
    if missing:
        return allocator.km, False
    return (lambda a, b: known[f"{_id(a)}>{_id(b)}"] / 1000), True
