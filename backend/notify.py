"""Messages to the people who need to act, by email or SMS, through one SNS topic.

Each subscription has a filter, so a person only gets messages addressed to them. A message never holds
a name, an address or anything about the person it concerns. It says "open the app", and the app checks who is asking.
A message that fails is logged. It never undoes or delays the change it is about.
"""
import json
import os
import re

import boto3

import store
from store import Problem

SENT = []                                                        # the last few, for tests and for running locally


def topic():
    return os.environ.get("MESSAGES_TOPIC", "")


def tell(to, text, subject="Blanket Run"):
    SENT.append((to, text))
    del SENT[:-50]
    if not topic():
        return
    try:
        boto3.client("sns").publish(TopicArn=topic(), Subject=subject[:100], Message=text,
                                    MessageAttributes={"to": {"DataType": "String.Array", "StringValue": json.dumps([to])}})
    except Exception as e:
        print(json.dumps({"level": "error", "doing": "send message", "type": type(e).__name__}))


def audiences(role, user, scope):
    """Whose messages an account gets."""
    return {"volunteer": [f"user:{user}", "volunteers"], "hub": [f"hub:{scope}"], "safety": [f"safety:{scope}"],
            "shelter": [f"shelter:{scope}"], "admin": ["admins"]}[role]


def subscribe(role, user, scope, where):
    """Send this account's messages to an email address or an Indian mobile. Replaces the one before."""
    where = re.sub(r"[ -]", "", str(where or ""))
    if re.fullmatch(r"[^@\s]{1,64}@[^@\s]{1,180}\.[A-Za-z]{2,24}", where):
        kind = "email"
    elif re.fullmatch(r"(\+91)?[6-9]\d{9}", where):              # Indian mobiles only: no premium numbers abroad
        kind, where = "sms", "+91" + where[-10:]
    else:
        raise Problem("Enter an email address or an Indian mobile number.")
    if not topic():
        raise Problem("Messages are not set up here.", 409)
    stop(user)
    arn = boto3.client("sns").subscribe(TopicArn=topic(), Protocol=kind, Endpoint=where, ReturnSubscriptionArn=True,
                                        Attributes={"FilterPolicy": json.dumps({"to": audiences(role, user, scope)})})["SubscriptionArn"]
    store.note({"meta_id": f"alerts#{user}", "arn": arn, "kind": kind, "hint": where[:2] + "..." + where[-4:]})
    return {"kind": kind}


def stop(user):
    old = store.get("META", f"alerts#{user}") or {}
    if old.get("arn"):
        try:
            boto3.client("sns").unsubscribe(SubscriptionArn=old["arn"])
        except Exception as e:                                   # an email that was never confirmed cannot be removed. It expires by itself
            print(json.dumps({"level": "warning", "doing": "stop messages", "type": type(e).__name__}))
        store.note({"meta_id": f"alerts#{user}"})
    return {"kind": ""}


def current(user):
    row = store.get("META", f"alerts#{user}") or {}
    return {"kind": row.get("kind", ""), "hint": row.get("hint", "")}
