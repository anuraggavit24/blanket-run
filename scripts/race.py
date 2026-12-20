"""Prove it on the real thing: Asha and Ravi tap Claim on the same place, 10 times each, at the same moment.

    python3 scripts/race.py                          your app on AWS (run in CloudShell after deploy.sh)
    python3 scripts/race.py http://localhost:8000    local.py

Uses the demo accounts, and cancels what it claimed at the end.
"""
import json
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor

if len(sys.argv) > 1:
    API = sys.argv[1].rstrip("/")
else:
    from common import outputs
    API = outputs()["ApiUrl"]


def call(method, path, token=None, body=None):
    for _ in range(6):
        r = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                   headers={"content-type": "application/json", **({"authorization": f"Bearer {token}"} if token else {})})
        try:
            with urllib.request.urlopen(r, timeout=30) as out:
                return out.status, json.load(out)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503):                              # the API's own speed limit: wait and go again
                return e.code, json.loads(e.read() or b"{}")
        except OSError:
            pass
        time.sleep(.5)
    return 0, {"error": "No answer"}


people = {name: call("POST", "/demo-login", body={"user": f"demo-{name.lower()}"})[1]["token"] for name in ("Asha", "Ravi")}


def let_go(token):
    run = call("GET", "/volunteer", token)[1]["run"]
    if run and run["status"] != "CLAIMED":
        raise SystemExit("A demo volunteer is in the middle of a run. Finish it, or run: python3 scripts/seed.py --reset")
    if run:
        call("POST", f"/trips/{run['trip_id']}/cancel" if run["trip_id"] else f"/runs/{run['run_id']}/cancel", token, {"key": str(uuid.uuid4())})
    return run


for t in people.values():
    let_go(t)
offers = call("GET", "/volunteer", people["Asha"])[1]["offers"]
place = next(o for o in offers if o["total"] == o["need"] <= 10)
print(f"{place['name']} needs {place['need']} items. One bike can carry them all, so only one person should get it.\n")
line = threading.Barrier(20)


def tap(n):
    who = ("Asha", "Ravi")[n % 2]
    body = {"run_id": str(uuid.uuid4()), "drop_id": place["drop_id"], "hub_id": place["hub_id"], "vehicle": "bike", "key": str(uuid.uuid4()),
            "lines": [{k: x[k] for k in ("item", "want", "qty")} for x in place["lines"]]}
    line.wait()
    status, answer = call("POST", "/runs", people[who], body)
    return who, status, f"got {answer['total']} items" if status == 200 else answer.get("error", "")


with ThreadPoolExecutor(20) as pool:
    results = list(pool.map(tap, range(20)))
for who, status, text in sorted(results, key=lambda r: r[1]):
    print(f"  {who}  {status}  {text}")
won = [r for r in results if r[1] == 200]
for t in people.values():
    let_go(t)
print(f"\n20 taps at once, {len(won)} claim went through." if len(won) == 1 else f"\nUNEXPECTED: {len(won)} claims went through.")
sys.exit(len(won) != 1)
