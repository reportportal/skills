#!/usr/bin/env python3
"""Prepare a throwaway ReportPortal for scripts/probe_server.py.

Usage (CI, after `docker compose --profile core up` of a release's compose):
  RP_INITIAL_ADMIN_PASSWORD=... python3 scripts/bootstrap_sandbox.py \
      --endpoint http://localhost:8080 --env-file "$RUNNER_TEMP/rp.env"

Logs in as the instance's initial administrator, creates an API key and a
project named skills-probes, and writes RP_ENDPOINT, RP_PROJECT and
RP_API_KEY_FILE to --env-file (the key goes to a separate file next to it,
mode 600). It is meant for an instance that exists only for the probe run:
never point it at a server with real users or data. Nothing secret is
printed. Only the standard library is needed.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

# The initial administrator's login, per server line (service-api AdminPasswordInitializer).
ADMIN_LOGINS = ["admin@reportportal.internal", "superadmin"]
UI_CLIENT = "ui:uiman"  # the public OAuth client of the ReportPortal UI
PROJECT = "skills-probes"


def call(base: str, method: str, path: str, *, token: str | None = None, json_body=None, form=None,
         basic: str | None = None):
    data, headers = None, {"Accept": "application/json"}
    if json_body is not None:
        data, headers["Content-Type"] = json.dumps(json_body).encode(), "application/json"
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if basic:
        headers["Authorization"] = "Basic " + base64.b64encode(basic.encode()).decode()
    req = urllib.request.Request(base + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            status, text = resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as err:
        status, text = err.code, err.read().decode("utf-8", "replace")
    try:
        return status, json.loads(text) if text else None
    except ValueError:  # an HTML page from the gateway while the API is still starting
        return status, text[:200]


def wait_ready(base: str, timeout: float) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            status, body = call(base, "GET", "/api/health")
            if status == 200 and isinstance(body, dict) and body.get("status") == "UP":
                print(f"API healthy after {timeout - (deadline - time.time()):.0f} s")
                return
        except OSError:
            pass
        time.sleep(5)
    sys.exit(f"error: {base}/api/health was not UP within {timeout:.0f} s")


def login(base: str, password: str, timeout: float = 180) -> str:
    """Log in as the initial administrator; the auth service may set the password after it reports UP."""
    deadline = time.time() + timeout
    attempts: list[str] = []
    while True:
        attempts = []
        for path in ("/api/sso/oauth/token", "/uat/sso/oauth/token"):
            for user in ADMIN_LOGINS:
                status, body = call(base, "POST", path, basic=UI_CLIENT,
                                    form={"grant_type": "password", "username": user, "password": password})
                if status == 200 and isinstance(body, dict) and body.get("access_token"):
                    print(f"logged in as the initial administrator ({user}) through {path}")
                    return body["access_token"]
                detail = ({k: body.get(k) for k in ("error", "error_description", "errorCode", "message")}
                          if isinstance(body, dict) else str(body)[:80])
                attempts.append(f"{path} {user}: {status} {detail}")
        if time.time() >= deadline:
            break
        time.sleep(10)
    print("\n".join(attempts))
    sys.exit("error: could not log in as the initial administrator (check RP_INITIAL_ADMIN_PASSWORD)")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--endpoint", required=True)
    ap.add_argument("--env-file", type=Path, required=True)
    ap.add_argument("--timeout", type=float, default=600)
    args = ap.parse_args()
    password = os.environ.get("RP_INITIAL_ADMIN_PASSWORD")
    if not password:
        sys.exit("error: set RP_INITIAL_ADMIN_PASSWORD")
    base = args.endpoint.rstrip("/")
    wait_ready(base, args.timeout)
    token = login(base, password)

    status, me = call(base, "GET", "/api/v1/users", token=token)
    if status != 200:
        status, me = call(base, "GET", "/api/users", token=token)
    if status != 200:
        sys.exit(f"error: reading the current user: {status}")
    user_id = me["id"]

    status, orgs = call(base, "GET", "/api/organizations", token=token)
    if status == 200 and (orgs or {}).get("items"):  # 6.x: projects live in organizations
        org = orgs["items"][0]
        status, body = call(base, "POST", f"/api/organizations/{org['id']}/projects", token=token,
                            json_body={"name": PROJECT})
        if status >= 300:
            sys.exit(f"error: creating the project: {status} {body}")
        project = body["key"]
    else:  # 5.x: projects by name
        status, body = call(base, "POST", "/api/v1/project", token=token,
                            json_body={"projectName": PROJECT, "entryType": "INTERNAL"})
        if status >= 300:
            sys.exit(f"error: creating the project: {status} {body}")
        project = PROJECT
        call(base, "PUT", f"/api/v1/project/{PROJECT}/assign", token=token,
             json_body={"userNames": {me.get("userId") or me.get("login"): "PROJECT_MANAGER"}})

    for path in (f"/api/v1/users/{user_id}/api-keys", f"/api/users/{user_id}/api-keys"):
        status, key = call(base, "POST", path, token=token, json_body={"name": "skills-probes"})
        if status < 300:
            break
    if status >= 300 or not (key or {}).get("api_key"):
        sys.exit(f"error: creating an API key: {status}")

    key_file = args.env_file.with_name(args.env_file.name + ".key")
    key_file.write_text(key["api_key"], encoding="utf-8")
    key_file.chmod(0o600)
    args.env_file.write_text(f"RP_ENDPOINT={base}\nRP_PROJECT={project}\nRP_API_KEY_FILE={key_file}\n",
                             encoding="utf-8")
    print(f"sandbox ready: project {project}; settings in {args.env_file}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
