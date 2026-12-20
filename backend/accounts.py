"""Signing in with a username and password. Cognito checks them. They are never stored or logged here."""
import base64
import json
import os
import re

import boto3

from store import Problem

ROLES = ("admin", "volunteer", "hub", "safety", "shelter")


def _ids():
    return {"UserPoolId": os.environ["USER_POOL_ID"], "ClientId": os.environ["CLIENT_ID"]}


def _answer(cognito_says):
    if cognito_says.get("ChallengeName") == "NEW_PASSWORD_REQUIRED":                  # the first time, with the password they were given
        return {"new_password": True, "session": cognito_says["Session"]}
    if "AuthenticationResult" not in cognito_says:
        raise Problem("This account needs a kind of sign-in the app does not have yet. Ask an admin.", 403)
    return {"token": cognito_says["AuthenticationResult"]["IdToken"]}


def who_is(token):
    """What the page needs to show. Every later request is checked again by API Gateway."""
    part = token.split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    groups = claims.get("cognito:groups", [])
    role = next((r for r in ROLES if r in groups), None)
    if not role:
        raise Problem("This account has no role yet. Ask an admin.", 403)
    user = claims["cognito:username"]
    return {"token": token, "user": user, "role": role, "name": claims.get("name", user)}


def _try(call, **args):
    cognito = boto3.client("cognito-idp")
    e = cognito.exceptions
    try:
        out = _answer(getattr(cognito, call)(**_ids(), **args))
    except (e.NotAuthorizedException, e.UserNotFoundException):                      # the same words either way: never confirm a username
        raise Problem("Wrong username or password. After several wrong tries, wait a few minutes.", 401)
    except e.InvalidPasswordException:
        raise Problem("Use at least 8 characters, with a capital letter, a small letter, a number and a symbol.")
    except e.PasswordResetRequiredException:
        raise Problem("Ask an admin for a new password.", 403)
    except e.TooManyRequestsException:
        raise Problem("Too many tries. Wait a few minutes.", 429)
    return who_is(out["token"]) if "token" in out else out


def _name(body):
    user = str(body.get("user", "")).strip()
    if not re.fullmatch(r"[\w.@+-]{2,64}", user) or not body.get("password"):
        raise Problem("Enter your username and password.")
    return user


def sign_in(body):
    return _try("admin_initiate_auth", AuthFlow="ADMIN_USER_PASSWORD_AUTH",
                AuthParameters={"USERNAME": _name(body), "PASSWORD": body["password"]})


def new_password(body):
    user = _name(body)
    if not body.get("session"):
        raise Problem("Sign in again with the password you were given.")
    return _try("admin_respond_to_auth_challenge", ChallengeName="NEW_PASSWORD_REQUIRED", Session=body["session"],
                ChallengeResponses={"USERNAME": user, "NEW_PASSWORD": body["password"]})
