"""Make an account for a real person, or give them a new password. Run in CloudShell.

    python3 scripts/add_user.py farid  "Farid Khan"  hub        kashmere-gate
    python3 scripts/add_user.py sunita "Sunita"      volunteer
    python3 scripts/add_user.py farid  --reset

Roles: admin, volunteer, hub (which hub), safety (which hub), shelter (its ID, like place-001).
It prints a password that works once. Give it to them in person or by phone. They choose their own when they sign in.
"""
import re
import secrets
import string
import sys

import boto3
from common import REGION, client, outputs

args, out, cognito = sys.argv[1:], outputs(), client("cognito-idp")
pool = out["UserPoolId"]
once = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(10)) + "a9A!"
if len(args) == 2 and args[1] == "--reset":
    cognito.admin_set_user_password(UserPoolId=pool, Username=args[0], Password=once, Permanent=False)
elif len(args) in (3, 4) and args[2] in ("admin", "volunteer", "hub", "safety", "shelter"):
    user, name, role = args[:3]
    scope = args[3] if len(args) == 4 else "-"
    if not re.fullmatch(r"[a-z0-9._-]{2,30}", user) or user.startswith("demo-"):
        raise SystemExit("A username is 2 to 30 small letters, numbers, dots or dashes, and does not start with demo-.")
    if role in ("hub", "safety", "shelter"):
        table, key = ("DropsTable", "drop_id") if role == "shelter" else ("HubsTable", "hub_id")
        if "Item" not in boto3.resource("dynamodb", region_name=REGION).Table(out[table]).get_item(Key={key: scope}):
            raise SystemExit(f"Say which {'shelter' if role == 'shelter' else 'hub'} they look after. {scope!r} does not exist.")
    try:
        cognito.create_group(UserPoolId=pool, GroupName=role)
    except cognito.exceptions.GroupExistsException:
        pass
    cognito.admin_create_user(UserPoolId=pool, Username=user, TemporaryPassword=once, MessageAction="SUPPRESS",
                              UserAttributes=[{"Name": "name", "Value": name}, {"Name": "custom:scope", "Value": scope}])
    cognito.admin_add_user_to_group(UserPoolId=pool, Username=user, GroupName=role)
else:
    raise SystemExit(__doc__)
print(f"Username: {args[0]}\nPassword, for the first time only: {once}")
