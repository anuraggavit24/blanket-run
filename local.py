"""Run the whole thing on your own computer. No AWS account needed.

    pip install -r requirements-dev.txt
    python local.py            then open http://localhost:8000

DynamoDB is replaced by an in-memory copy, so every restart begins fresh.
Signing in is simplified here. On AWS, Cognito issues the tokens and API Gateway checks them.
"""
import json, os, sys, threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "scripts")]
os.environ.update(AWS_ACCESS_KEY_ID="local", AWS_SECRET_ACCESS_KEY="local", AWS_DEFAULT_REGION="ap-south-1")
from moto import mock_aws
mock_aws().start()
import app, people, seed_data, store                                                     # noqa: E402

USERS = {u: {"cognito:username": u, "name": n, "cognito:groups": f"[{r}]", "custom:scope": s}
         for u, n, r, s in seed_data.USERS}
lock = threading.Lock()                                                          # the in-memory copy is not thread-safe


class Web(SimpleHTTPRequestHandler):
    def __init__(self, *a):
        super().__init__(*a, directory=str(ROOT / "web"))

    def end_headers(self):
        self.send_header("cache-control", "no-store")
        super().end_headers()

    def api(self):
        path = self.path.split("?")[0]
        body = self.rfile.read(int(self.headers.get("content-length") or 0)).decode()
        if path == "/demo-login":
            user = json.loads(body or "{}").get("user")
            r = app.reply(200, {"token": user}) if user in USERS else app.reply(400, {"error": "Choose one of the demo accounts."})
        else:
            claims = USERS.get((self.headers.get("authorization") or "").removeprefix("Bearer "))
            ctx = {"http": {"method": self.command}}
            if claims:
                ctx["authorizer"] = {"jwt": {"claims": claims}}
            with lock:
                r = app.handler({"rawPath": path, "requestContext": ctx, "body": body})
        out = r["body"].encode()
        self.send_response(r["statusCode"])
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def do_GET(self):
        page = self.path.split("?")[0].strip("/")
        super().do_GET() if not page or (ROOT / "web" / page).is_file() else self.api()

    do_POST = api

    def log_message(self, *a):
        pass


def timer():
    while True:
        threading.Event().wait(30)
        with lock:
            store.expire_old_claims()
            people.follow_up_moves()


if __name__ == "__main__":
    for t, name in store.T.items():
        store.db().create_table(TableName=name, BillingMode="PAY_PER_REQUEST",
                                KeySchema=[{"AttributeName": store.KEY[t], "KeyType": "HASH"}],
                                AttributeDefinitions=[{"AttributeName": store.KEY[t], "AttributeType": "S"}])
    for t, items in seed_data.rows().items():
        for i in items:
            store.db().put_item(TableName=store.T[t], Item=store._pack(i))
    threading.Thread(target=timer, daemon=True).start()
    print("Blanket Run is at http://localhost:8000  (Ctrl+C to stop)")
    ThreadingHTTPServer(("127.0.0.1", 8000), Web).serve_forever()
