"""Create the demo accounts and fill the tables with the simulated network.

    python3 scripts/seed.py            first time (leaves existing data alone)
    python3 scripts/seed.py --reset    wipe everything and start the night again
"""
import secrets
import sys
from pathlib import Path

import boto3
sys.path.append(str(Path(__file__).resolve().parent.parent / "backend"))
import seed_data                                        # noqa: E402
from common import REGION, STACK, client, outputs      # noqa: E402

out = outputs()
cognito, pool = client("cognito-idp"), out["UserPoolId"]
password = "Aa1!" + secrets.token_urlsafe(24)           # nobody needs to know it; the API reads it from SSM
for role in seed_data.ROLES:
    try:
        cognito.create_group(UserPoolId=pool, GroupName=role)
    except cognito.exceptions.GroupExistsException:
        pass
for user, name, role, scope in seed_data.USERS:
    attrs = [{"Name": "name", "Value": name}, {"Name": "custom:scope", "Value": scope}]
    try:
        cognito.admin_create_user(UserPoolId=pool, Username=user, UserAttributes=attrs, MessageAction="SUPPRESS")
    except cognito.exceptions.UsernameExistsException:
        cognito.admin_update_user_attributes(UserPoolId=pool, Username=user, UserAttributes=attrs)
    cognito.admin_set_user_password(UserPoolId=pool, Username=user, Password=password, Permanent=True)
    cognito.admin_add_user_to_group(UserPoolId=pool, Username=user, GroupName=role)
client("ssm").put_parameter(Name=f"/{STACK}/demo-password", Value=password, Type="SecureString", Overwrite=True)
# A running copy of the API may still hold the old password. Touching its settings restarts it.
fn = client("cloudformation").describe_stack_resource(StackName=STACK, LogicalResourceId="ApiFunction")
fn = fn["StackResourceDetail"]["PhysicalResourceId"]
client("lambda").update_function_configuration(FunctionName=fn, Description=f"Blanket Run API ({secrets.token_hex(3)})")
print("Demo accounts ready.")

db = boto3.resource("dynamodb", region_name=REGION)
tables = {t: db.Table(out[f"{t.capitalize()}Table"]) for t in ("HUBS", "DROPS", "PRIVATE", "RUNS", "LEDGER", "PEOPLE", "MOVES", "CHECKS", "ACCESS", "META", "DONE", "PICKUPS")}


def wipe():
    for t in tables.values():
        key = t.key_schema[0]["AttributeName"]
        page = t.scan(ProjectionExpression="#k", ExpressionAttributeNames={"#k": key})
        while True:
            with t.batch_writer() as w:
                for row in page["Items"]:
                    w.delete_item(Key=row)
            if "LastEvaluatedKey" not in page:
                break
            page = t.scan(ProjectionExpression="#k", ExpressionAttributeNames={"#k": key}, ExclusiveStartKey=page["LastEvaluatedKey"])


def made_by_us():
    """Only this script writes "opening stock", so real data is never mistaken for an old demo."""
    page = tables["LEDGER"].scan(ProjectionExpression="actor")
    while True:
        if any(r.get("actor") == "opening stock" for r in page["Items"]):
            return True
        if "LastEvaluatedKey" not in page:
            return False
        page = tables["LEDGER"].scan(ProjectionExpression="actor", ExclusiveStartKey=page["LastEvaluatedKey"])


found = bool(tables["HUBS"].scan(Limit=1)["Items"])
mark = tables["META"].get_item(Key={"meta_id": "demo"}).get("Item") or {}
if "--reset" in sys.argv:
    wipe()
    found = False
elif found and mark.get("format") != seed_data.FORMAT:
    if not made_by_us():
        raise SystemExit("There is data here that this script did not make, so it was left alone.")
    print("This is demo data from an older version. Replacing it.")
    wipe()
    found = False
if found:
    print("Data already there, left alone. Use --reset to start again.")
else:
    from concurrent.futures import ThreadPoolExecutor
    from decimal import Decimal

    def write(job):
        table, part = job
        with boto3.session.Session().resource("dynamodb", region_name=REGION).Table(table).batch_writer() as w:
            for r in part:
                w.put_item(Item={k: Decimal(str(v)) if isinstance(v, float) else v for k, v in r.items()})
        print(".", end="", flush=True)
    made = seed_data.rows()
    jobs = [(tables[t].name, made[t][i:i + 1000]) for t in sorted(made, key=lambda t: t == "HUBS") for i in range(0, len(made[t]), 1000) if t != "HUBS"]
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(write, jobs))
    write((tables["HUBS"].name, made["HUBS"]))              # last, so a half-finished load is never mistaken for a full one
    print()
    print("Simulated network loaded.")
