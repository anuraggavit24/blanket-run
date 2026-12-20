"""The API. Works out who is asking and what they may do, then calls store.py."""
import base64
import hashlib
import json
import os
import re

import boto3

import accounts
import notify
import people
import pickups
import store
import views
from accounts import ROLES
from store import Problem

_demo_password = None


def who(event):
    """Identity comes from the Cognito token, which API Gateway has already checked."""
    claims = event.get("requestContext", {}).get("authorizer", {}).get("jwt", {}).get("claims", {})
    if not claims:
        raise Problem("Please sign in.", 401)
    groups = re.findall(r"[a-z]+", str(claims.get("cognito:groups", "")))
    role = next((r for r in ROLES if r in groups), None)
    if not role:
        raise Problem("This account has no role yet. Ask an admin.", 403)
    return {"user": claims["cognito:username"], "role": role,
            "name": claims.get("name", claims["cognito:username"]), "scope": claims.get("custom:scope", "")}


def demo_login(body):
    """One-click sign-in for the demo accounts. Turn off with DEMO_MODE=off."""
    global _demo_password
    if os.environ.get("DEMO_MODE", "on") != "on":
        raise Problem("Demo sign-in is switched off.", 403)
    user = str(body.get("user", ""))
    if not re.fullmatch(r"demo-[a-z0-9-]{2,30}", user):
        raise Problem("Choose one of the demo accounts.")
    if _demo_password is None:
        _demo_password = boto3.client("ssm").get_parameter(
            Name=os.environ["DEMO_PASSWORD_PARAM"], WithDecryption=True)["Parameter"]["Value"]
    r = boto3.client("cognito-idp").admin_initiate_auth(
        UserPoolId=os.environ["USER_POOL_ID"], ClientId=os.environ["CLIENT_ID"],
        AuthFlow="ADMIN_USER_PASSWORD_AUTH",
        AuthParameters={"USERNAME": user, "PASSWORD": _demo_password})
    return {"token": r["AuthenticationResult"]["IdToken"]}


# What each field must look like. Checked once here, so nothing further in meets a surprise.
SHAPES = {str: """id run_id drop_id hub_id item vehicle near type place condition shelter why outcome reason card to name stays size looks usual_spot
                  contact_name contact_phone family_with user key password hub hub_id slot how phone where""",
          int: "day change children adults seniors covered men women free_beds years leave_by clean worn c02 c37 c813 as am al",
          bool: """agreed in_danger id_seen police_told yes same near_hospital new_tonight contact_safe dont_look
                   on toilet female_guard lockers parking womens_room"""}
SHAPES = {field: (kind,) for kind, fields in SHAPES.items() for field in fields.split()}
SHAPES.update(qty=(int, list), used=(bool, list), given=(list,), lost=(list,), unused=(list,), received=(list,), child_ages=(list,),
              lines=(list,), needs=(list,), people=(list,), places=(list,), items=(dict,))
LONG = {"session": 4000}                                                                # everything else is at most 300 letters
SHAPES["session"] = (str,)
INSIDE = {"lines": dict, "needs": str, "people": str, "places": str}                    # every other list holds whole numbers


def right(value, kind, longest=300):
    if kind is int:
        return isinstance(value, int) and not isinstance(value, bool) and abs(value) < 10 ** 11
    return isinstance(value, kind) and (kind is not str or len(value) <= longest)


def read(event):
    """The request as a tidy dict: known fields only, each the right kind, or a clear message."""
    try:
        raw = event.get("body") or json.dumps(event.get("queryStringParameters") or {})
        body = json.loads(base64.b64decode(raw) if event.get("isBase64Encoded") else raw)
    except (ValueError, RecursionError):
        body = None
    if not isinstance(body, dict):
        raise Problem("That request was not readable.")
    out = {}
    for field, value in body.items():
        if field not in SHAPES or value is None:
            continue
        good = any(right(value, kind, LONG.get(field, 300)) for kind in SHAPES[field])
        if good and isinstance(value, list):
            good = len(value) <= 100 and all(right(x, INSIDE.get(field, int)) for x in value)
        if good and field == "lines":
            good = all(right(x.get("item"), str) and right(x.get("want"), str) and right(x.get("qty"), int) for x in value)
        if not good:
            raise Problem(f"Check this and try again: {field.replace('_', ' ')}.")
        out[field] = value
    return out


def only(row, *keys):
    """Send back just these fields. A whole run would give away a private place too early."""
    return {k: row[k] for k in (*keys, "repeated") if k in row}


def then(result, tell, *keys):
    """Let someone know, but only the first time. A repeated tap sends no second message."""
    if not result.get("repeated"):
        tell(result)
    return only(result, *keys)


def coming(me, hub_id, result):
    """Tell the hub to start packing."""
    notify.tell(f"hub:{hub_id}", f"Blanket Run: {me['name']} is coming for {result['total']} items within {store.CLAIM_MINUTES} minutes.")


def alerts(me, b):
    if os.environ.get("DEMO_MODE", "on") == "on":              # anyone can open a demo account, so it could be used to pester strangers
        raise Problem("Messages are off in the demo, because anyone can open these accounts.", 403)
    return notify.subscribe(me["role"], me["user"], me["scope"], b.get("where")) if b.get("where") else notify.stop(me["user"])


# (method, path pattern, role or roles, action). Role None means no sign-in needed.
ROUTES = [
    ("GET", r"/stats", None, lambda me, b: views.public_view()),
    ("POST", r"/demo-login", None, lambda me, b: demo_login(b)),
    ("POST", r"/login", None, lambda me, b: accounts.sign_in(b)),
    ("POST", r"/new-password", None, lambda me, b: accounts.new_password(b)),
    ("POST", r"/donate", None, lambda me, b: pickups.donate(b)),
    ("GET", r"/alerts", ROLES, lambda me, b: notify.current(me["user"])),
    ("POST", r"/alerts", ROLES, alerts),

    ("GET", r"/admin", "admin", lambda me, b: views.admin_view()),
    ("GET", r"/admin/hub/([\w-]+)", "admin", lambda me, b, h: views.admin_places(h)),
    ("POST", r"/admin/approve", "admin", lambda me, b: store.approve(me["user"], b.get("id"))),
    ("POST", r"/admin/adjust", "admin", lambda me, b: store.adjust(
        me["user"], b.get("hub_id"), b.get("item"), b.get("change"), b.get("why"))),
    ("POST", r"/admin/season", "admin", lambda me, b: pickups.season(b.get("on"))),

    ("POST", r"/runs/([\w-]+)/write-off", "admin", lambda me, b, r: only(store.write_off(me["user"], r), "missing")),

    ("GET", r"/volunteer", "volunteer", lambda me, b: views.volunteer_view(me, b.get("hub"))),
    ("GET", r"/areas", "volunteer", lambda me, b: views.areas()),
    ("POST", r"/runs", "volunteer", lambda me, b: then(store.claim(
        me["user"], me["name"], b.get("run_id"), b.get("drop_id"), b.get("hub_id"), b.get("lines"), b.get("vehicle")),
        lambda r: coming(me, b["hub_id"], r), "total", "asked")),
    ("POST", r"/runs/([\w-]+)/cancel", "volunteer", lambda me, b, r: only(store.release(r, me["user"], "CANCELLED", me["user"]), "status")),
    ("POST", r"/runs/([\w-]+)/deliver", "volunteer", lambda me, b, r: only(store.deliver(me["user"], r, b), "to_return")),
    ("POST", r"/runs/([\w-]+)/could-not", "volunteer", lambda me, b, r: only(store.could_not_deliver(me["user"], r, b.get("why")), "to_return")),
    ("POST", r"/trips/plan", "volunteer", lambda me, b: store.preview_trip(b.get("hub_id"), b.get("places") or [], b.get("vehicle"))),
    ("POST", r"/trips", "volunteer", lambda me, b: then(store.claim_trip(
        me["user"], me["name"], b.get("hub_id"), b.get("places"), b.get("vehicle")), lambda r: coming(me, b["hub_id"], r), "stops", "gone", "total")),
    ("POST", r"/pickups/([\w-]+)/take", "volunteer", lambda me, b, p: then(pickups.take(me, p), lambda r: notify.tell(
        f"hub:{r['hub_id']}", f"Blanket Run: {me['name']} will collect {r['total']} donated items and bring them to you."), "total")),
    ("POST", r"/pickups/([\w-]+)/put-back", "volunteer", lambda me, b, p: pickups.put_back(me, p)),
    ("POST", r"/trips/([\w-]+)/cancel", "volunteer", lambda me, b, t: store.cancel_trip(me["user"], t)),
    ("POST", r"/trips/([\w-]+)/handover", "hub", lambda me, b, t: store.hand_over_trip(me["scope"], me["user"], t)),
    ("POST", r"/spots", "volunteer", lambda me, b: store.report_spot(me["user"], b)),
    ("POST", r"/beds/said-no", "volunteer", lambda me, b: people.said_no(me, b.get("shelter"), b.get("why"))),
    ("POST", r"/moves/([\w-]+)/turned-away", "volunteer", lambda me, b, m: people.turned_away(me, m)),
    ("POST", r"/checks/([\w-]+)/accept", "volunteer", lambda me, b, c: people.accept_check(me, c)),
    ("POST", r"/checks/([\w-]+)/report", "volunteer", lambda me, b, c: people.report_check(me, c, b.get("outcome"))),
    ("POST", r"/checks/([\w-]+)/hand-back", "volunteer", lambda me, b, c: people.hand_back(me, c)),

    ("GET", r"/hub", "hub", lambda me, b: views.hub_view(me["scope"])),
    ("POST", r"/hub/take-in", "hub", lambda me, b: store.take_in(me["scope"], me["user"], b.get("item"), b.get("qty"), b.get("used"))),
    ("POST", r"/hub/washed", "hub", lambda me, b: store.washed(me["scope"], me["user"], b.get("item"), b.get("clean"), b.get("worn"))),
    ("POST", r"/hub/received/([\w-]+)", "hub", lambda me, b, r: store.receive_transfer(me["scope"], me["user"], r, b.get("items"))),
    ("POST", r"/pickups/([\w-]+)/count-in", "hub", lambda me, b, p: pickups.count_in(me, p, b.get("items"))),
    ("POST", r"/pickups/([\w-]+)/cancel", "hub", lambda me, b, p: pickups.cancel(me, p)),
    ("POST", r"/pickups/([\w-]+)/again", "hub", lambda me, b, p: pickups.again(me, p)),
    ("POST", r"/runs/([\w-]+)/handover", "hub", lambda me, b, r: store.handover(me["scope"], me["user"], r, b.get("qty"))),
    ("POST", r"/runs/([\w-]+)/return", "hub", lambda me, b, r: store.take_return(
        me["scope"], me["user"], r, b.get("unused"), b.get("used"))),

    ("GET", r"/safety", "safety", lambda me, b: views.safety_view(me["scope"])),
    ("POST", r"/checks/([\w-]+)/card", "safety", lambda me, b, c: people.check_card(me, c)),
    ("POST", r"/checks/([\w-]+)/ask", "safety", lambda me, b, c: people.ask_volunteers(me, c, b.get("in_danger"))),
    ("POST", r"/checks/([\w-]+)/brief", "safety", lambda me, b, c: people.brief(me, c, b.get("id_seen"))),
    ("POST", r"/checks/([\w-]+)/reassign", "safety", lambda me, b, c: people.reassign(me, c)),
    ("POST", r"/checks/([\w-]+)/close", "safety", lambda me, b, c: people.close_check(me, c, b.get("outcome"), b.get("police_told"))),

    ("GET", r"/shelter", "shelter", lambda me, b: views.shelter_view(me)),
    ("POST", r"/shelter/tonight", "shelter", lambda me, b: people.tonight(me["scope"], b)),
    ("POST", r"/shelter/give-back", "shelter", lambda me, b: pickups.give_back(me, b)),
    ("POST", r"/runs/([\w-]+)/received", "shelter", lambda me, b, r: store.confirm_receipt(me["scope"], me["user"], r, b.get("received"))),
    ("POST", r"/people", "shelter", lambda me, b: people.add_card(me, b)),
    ("POST", r"/people/check-in", "shelter", lambda me, b: people.check_in(me, b.get("card"))),
    ("POST", r"/people/(\w+)/open", "shelter", lambda me, b, p: people.open_card(me, p)),
    ("POST", r"/people/(\w+)/edit", "shelter", lambda me, b, p: people.edit_card(me, p, b)),
    ("POST", r"/people/(\w+)/remove", "shelter", lambda me, b, p: people.remove_card(me, p)),
    ("POST", r"/people/(\w+)/(seen|left)", "shelter", lambda me, b, p, what: people.mark(me, p, what)),
    ("POST", r"/people/(\w+)/check", "shelter", lambda me, b, p: people.start_check(me, p, b.get("reason"))),

    ("POST", r"/beds", ("shelter", "volunteer"), lambda me, b: people.find_beds(me, b)),
    ("POST", r"/moves", ("shelter", "volunteer"), lambda me, b: then(people.request_move(me, b), lambda r: notify.tell(
        f"shelter:{b['to']}", f"Blanket Run: someone needs a bed tonight. Please answer in the app within {people.HOLD_MINUTES} minutes."), "move_id")),
    ("POST", r"/moves/([\w-]+)/cancel", ("shelter", "volunteer"), lambda me, b, m: people.cancel_move(me, m)),
    ("POST", r"/moves/([\w-]+)/answer", "shelter", lambda me, b, m: then(people.answer_move(me, m, b.get("yes") is True), lambda r: notify.tell(
        r["to"], "Blanket Run: the shelter said yes. Open the app to see where to go." if b.get("yes") is True else "Blanket Run: the shelter said no. Open the app to find another bed."), "ok")),
    ("POST", r"/moves/([\w-]+)/arrived", "shelter", lambda me, b, m: people.arrived(me, m, b)),
]


def reply(status, body):
    return {"statusCode": status, "body": json.dumps(body),
            "headers": {"content-type": "application/json", "cache-control": "no-store"}}


def handler(event, context=None):
    store.REQUEST.set(None)
    try:
        method = event["requestContext"]["http"]["method"]
        path = event["rawPath"].rstrip("/") or "/"
        for verb, pattern, role, action in ROUTES:
            found = re.fullmatch(pattern, path)
            if verb != method or not found:
                continue
            me = None
            if role:
                me = who(event)
                allowed = role if isinstance(role, tuple) else (role,)
                if me["role"] not in allowed:
                    raise Problem(f"Only a {' or '.join(allowed)} account can do that.", 403)
            if any(len(part) > 64 for part in found.groups()):
                raise Problem("Not found.", 404)
            body = read(event)
            key = body.pop("key", "")
            if me and key:
                if not re.fullmatch(r"[\w-]{8,64}", key):
                    raise Problem("Refresh and try again.")
                prints = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
                store.REQUEST.set({"id": f"{me['user']} {path} {key}", "body": prints})
            return reply(200, action(me, body, *found.groups()))
        raise Problem("Not found.", 404)
    except Problem as p:
        return reply(p.status, {"error": p.message, **p.extra})
    except Exception as e:                             # details go to the log, not to the browser
        print(json.dumps({"level": "error", "type": type(e).__name__, "message": str(e)}))
        return reply(500, {"error": "Something broke on our side. Try again."})
