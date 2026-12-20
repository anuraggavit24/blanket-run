"""The once-a-minute timer. Nobody has to have a page open for this to happen.

Each job, and each row inside a job, is kept apart: one bad row never stops the
others. If anything failed, the run ends in an error, which sets off an alarm.
"""
import os

import boto3

import people
import pickups
import store


def send(subject, message):
    topic = os.environ.get("ALERT_TOPIC")
    if topic:
        boto3.client("sns").publish(TopicArn=topic, Subject=subject[:100], Message=message)


JOBS = [("expire claims", store.expire_old_claims), ("overdue runs", store.let_go_overdue), ("moves", people.follow_up_moves),
        ("checks", people.chase_checks), ("tell safety", lambda: people.tell_safety(send)), ("pickups", pickups.notice_missed), ("demand", store.record_demand), ("summary", people.refresh_summary)]


def handler(event=None, context=None):
    store.FAILED.clear()
    done = {}
    for name, job in JOBS:
        store.each([{"job": name}], lambda _, name=name, job=job: done.update({name: job()}), name)
    if store.FAILED:
        raise RuntimeError(f"Some jobs failed: {sorted(set(store.FAILED))}")
    return done
