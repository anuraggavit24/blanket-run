"""Run the whole thing on your own computer. No AWS account needed.

    pip install -r requirements-dev.txt
    python local.py            then open http://localhost:8000

DynamoDB is replaced by an in-memory copy, so every restart begins fresh.
Signing in is simplified here. On AWS, Cognito issues the tokens and API Gateway checks them.
"""
import json, os, sys, threading
from urllib.parse import parse_qsl
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "scripts")]
os.environ.update(AWS_ACCESS_KEY_ID="local", AWS_SECRET_ACCESS_KEY="local", AWS_DEFAULT_REGION="ap-south-1")
from moto import mock_aws
mock_aws().start()
import app, local_db, seed_data, tick                                                     # noqa: E402

USERS = {u: {"cognito:username": u, "name": n, "cognito:groups": f"[{r}]", "custom:scope": s}
         for u, n, r, s in seed_data.USERS}
lock = threading.Lock()                                                          # the in-memory copy is not thread-safe


class Server(ThreadingHTTPServer):
    request_queue_size = 128                                                     # the default of 5 drops a burst of requests
    daemon_threads = True


class Web(SimpleHTTPRequestHandler):
    def __init__(self, *a):
        super().__init__(*a, directory=str(ROOT / "web"))

    def end_headers(self):
        self.send_header("cache-control", "no-store")
        super().end_headers()

    def api(self):
        path, _, query = self.path.partition("?")
        body = self.rfile.read(int(self.headers.get("content-length") or 0)).decode()
        if path == "/demo-login":
            user = json.loads(body or "{}").get("user")
            r = app.reply(200, {"token": user}) if user in USERS else app.reply(400, {"error": "Choose one of the demo accounts."})
        elif path == "/login":                                                   # on AWS, Cognito checks the password
            body_ = json.loads(body or "{}")
            user = USERS.get(body_.get("user"))
            r = app.reply(200, {"token": body_["user"], "user": body_["user"], "role": user["cognito:groups"][1:-1], "name": user["name"]}) \
                if user and body_.get("password") == "blanket" else app.reply(401, {"error": "Wrong username or password. After several wrong tries, wait a few minutes."})
        else:
            claims = USERS.get((self.headers.get("authorization") or "").removeprefix("Bearer "))
            ctx = {"http": {"method": self.command}}
            if claims:
                ctx["authorizer"] = {"jwt": {"claims": claims}}
            with lock:
                r = app.handler({"rawPath": path, "requestContext": ctx, "body": body, "queryStringParameters": dict(parse_qsl(query))})
        out = r["body"].encode()
        self.send_response(r["statusCode"])
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(out)))
        self.end_headers()
        try:
            self.wfile.write(out)
        except ConnectionError:                                                  # the page was closed or reloaded
            pass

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
            try:
                tick.handler()
            except RuntimeError as e:
                print(e)


if __name__ == "__main__":
    print("Making up 45,000 people. This takes a few seconds.")
    local_db.create_tables()
    local_db.load(local_db.pack(seed_data.rows()))
    local_db.fast_reads()
    threading.Thread(target=timer, daemon=True).start()
    print("Blanket Run is at http://localhost:8000  (Ctrl+C to stop)")
    Server((os.environ.get("HOST", "127.0.0.1"), 8000), Web).serve_forever()
