"""Put the website on AWS Amplify Hosting and print its address. Run it again after changing web/."""
import io
import time
import urllib.request
import zipfile
from pathlib import Path

from common import STACK, client, outputs

WEB = Path(__file__).resolve().parent.parent / "web"
amplify = client("amplify")

app = next((a for page in amplify.get_paginator("list_apps").paginate() for a in page["apps"] if a["name"] == STACK), None)
if not app:
    app = amplify.create_app(name=STACK, platform="WEB")["app"]
    amplify.create_branch(appId=app["appId"], branchName="main", stage="PRODUCTION")

buffer = io.BytesIO()
with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
    for f in sorted(WEB.iterdir()):
        text = f.read_bytes()
        if f.name == "config.js":
            text = f'window.BLANKET_API = "{outputs()["ApiUrl"]}";\n'.encode()
        z.writestr(f.name, text)

job = amplify.create_deployment(appId=app["appId"], branchName="main")
urllib.request.urlopen(urllib.request.Request(job["zipUploadUrl"], data=buffer.getvalue(), method="PUT",
                                              headers={"Content-Type": "application/zip"})).read()
amplify.start_deployment(appId=app["appId"], branchName="main", jobId=job["jobId"])
print("Publishing", end="", flush=True)
while True:
    status = amplify.get_job(appId=app["appId"], branchName="main", jobId=job["jobId"])["job"]["summary"]["status"]
    if status in ("SUCCEED", "FAILED", "CANCELLED"):
        break
    print(".", end="", flush=True)
    time.sleep(3)
if status != "SUCCEED":
    raise SystemExit(f"\nAmplify says {status}. Open the Amplify console to see why.")
print(f"\n\nYour site is live:  https://main.{app['defaultDomain']}\n")
