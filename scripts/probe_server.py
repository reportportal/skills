#!/usr/bin/env python3
"""Observe server behaviour behind the facts in facts/server/, on a sandbox project.

Usage:
  RP_ENDPOINT=http://localhost:8080 RP_PROJECT=<project key> RP_API_KEY_FILE=<file> \
    python3 scripts/probe_server.py --sandbox [probe ...]   # default: all probes
  python3 scripts/probe_server.py --list

The probes write launches into RP_PROJECT, so the script refuses to run unless
you confirm that RP_PROJECT is a sandbox project (never a project with real data)
with --sandbox or RP_PROBE_SANDBOX=1.

Every launch is named "skills-probe-<run id>-...". At the end the script deletes
the launches it created in this run, and sweeps leftovers of earlier runs: every
launch whose name starts with "skills-probe-" (stopped first if still running).
Nothing else is ever deleted. The API key is read from RP_API_KEY_FILE (or
RP_API_KEY) and is never printed.

Prints one JSON object: per probe ("probe": <name>) what was sent and what the
server answered and stored, plus the cleanup outcome. The output is evidence for
`verified_live` entries (`probe: <name>`); it is not a test suite and decides
nothing by itself. Only the standard library is needed. Exit code 1 if cleanup
failed.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Iterable

PREFIX = "skills-probe-"
POLL_TIMEOUT = 15.0


class ProbeError(RuntimeError):
    pass


# pure helpers (unit-tested) ----------------------------------------------------
def sandbox_confirmed(argv: Iterable[str], env: dict) -> bool:
    return "--sandbox" in argv or env.get("RP_PROBE_SANDBOX") == "1"


def project_path(api: str, project: str, rest: str) -> str:
    return f"/api/{api}/{urllib.parse.quote(project, safe='')}/{rest}"


def launch_name(run_id: str, suffix: str) -> str:
    return f"{PREFIX}{run_id}-{suffix}"


def own_launches(content: Iterable[dict]) -> list[dict]:
    """Keep only launches this script may delete (server-side `cnt` is a substring match)."""
    return [launch for launch in content if str(launch.get("name") or "").startswith(PREFIX)]


def has_next_page(page: dict | None) -> bool:
    page = page or {}
    return int(page.get("number") or 0) < int(page.get("totalPages") or 0)


def chunks(items: list, size: int) -> list[list]:
    return [items[i:i + size] for i in range(0, len(items), size)]


def poll(fetch: Callable[[], Any], done: Callable[[Any], bool], timeout: float = POLL_TIMEOUT,
         interval: float = 0.5, sleep: Callable[[float], None] = time.sleep,
         clock: Callable[[], float] = time.monotonic) -> tuple[Any, bool, float]:
    """Call fetch() until done(value) or timeout; return (last value, condition met, seconds waited)."""
    start = clock()
    while True:
        value = fetch()
        if done(value):
            return value, True, round(clock() - start, 1)
        if clock() - start >= timeout:
            return value, False, round(clock() - start, 1)
        sleep(interval)


def now(delta_ms: int = 0) -> str:
    t = datetime.now(timezone.utc) + timedelta(milliseconds=delta_ms)
    return t.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def short(item: dict | None, *keys: str) -> dict | None:
    if item is None:
        return None
    return {k: item.get(k) for k in keys}


def message(body) -> Any:
    return body.get("message") if isinstance(body, dict) else body


# server ------------------------------------------------------------------------
class Server:
    def __init__(self) -> None:
        self.base = os.environ["RP_ENDPOINT"].rstrip("/")
        self.project = os.environ["RP_PROJECT"]
        key = os.environ.get("RP_API_KEY")
        if not key and os.environ.get("RP_API_KEY_FILE"):
            with open(os.path.expanduser(os.environ["RP_API_KEY_FILE"]), encoding="utf-8") as fh:
                key = fh.read().strip()
        if not key:
            sys.exit("error: set RP_API_KEY_FILE or RP_API_KEY")
        self._key = key
        self.run_id = uuid.uuid4().hex[:8]
        self.created: set[str] = set()  # launch UUIDs created in this run

    def call(self, method: str, path: str, body=None, *, raw: bytes | None = None, ctype: str | None = None):
        """Return (status, parsed body or text)."""
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("Authorization", f"Bearer {self._key}")
        if data is not None:
            req.add_header("Content-Type", ctype or "application/json")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                status, text = resp.status, resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as err:
            status, text = err.code, err.read().decode("utf-8", "replace")
        try:
            return status, json.loads(text) if text else None
        except ValueError:
            return status, text[:300]

    def p(self, api: str, rest: str) -> str:
        return project_path(api, self.project, rest)

    def name(self, suffix: str) -> str:
        return launch_name(self.run_id, suffix)

    # reporting helpers -------------------------------------------------
    def start_launch(self, api: str = "v1", suffix: str = "launch", **extra) -> str:
        rq = {"name": self.name(suffix), "startTime": now(), "mode": "DEFAULT", **extra}
        if api == "v2":
            rq.setdefault("uuid", str(uuid.uuid4()))
            self.created.add(rq["uuid"])
        status, body = self.call("POST", self.p(api, "launch"), rq)
        if status >= 300:
            raise ProbeError(f"start launch: {status} {body}")
        self.created.add(body["id"])
        return body["id"]

    def start_item(self, launch: str, name: str, parent: str | None = None, api: str = "v1", **extra):
        rq = {"name": name, "startTime": extra.pop("startTime", now()), "type": extra.pop("type", "STEP"),
              "launchUuid": launch, **extra}
        if api == "v2":
            rq.setdefault("uuid", str(uuid.uuid4()))
        return self.call("POST", self.p(api, "item" + (f"/{parent}" if parent else "")), rq)

    def finish_item(self, launch: str, item: str, status: str = "PASSED", api: str = "v1", **extra):
        rq = {"endTime": extra.pop("endTime", now()), "status": status, "launchUuid": launch, **extra}
        return self.call("PUT", self.p(api, f"item/{item}"), rq)

    def finish_launch(self, launch: str, api: str = "v1", **extra):
        return self.call("PUT", self.p(api, f"launch/{launch}/finish"), {"endTime": now(), **extra})

    # read-back helpers --------------------------------------------------
    def get_item(self, item_uuid: str) -> dict | None:
        status, body = self.call("GET", self.p("v1", f"item/uuid/{item_uuid}"))
        return body if status == 200 else None

    def item(self, item_uuid: str, wait: float = 0.0) -> dict | None:
        """Read an item back, polling up to `wait` seconds until it exists (v2 is asynchronous)."""
        return poll(lambda: self.get_item(item_uuid), lambda b: b is not None, timeout=wait)[0]

    def item_until(self, item_uuid: str, done: Callable[[dict], bool], timeout: float = POLL_TIMEOUT):
        """Poll an item until done(item); return (item or None, met, waited)."""
        return poll(lambda: self.get_item(item_uuid), lambda b: b is not None and done(b), timeout=timeout)

    def get_launch(self, launch_uuid: str) -> tuple[int, dict | None]:
        status, body = self.call("GET", self.p("v1", f"launch/uuid/{launch_uuid}"))
        return status, body if status == 200 and isinstance(body, dict) else None

    def launch_until(self, launch_uuid: str, done: Callable[[dict], bool], timeout: float = POLL_TIMEOUT):
        value, met, waited = poll(lambda: self.get_launch(launch_uuid)[1],
                                  lambda b: b is not None and done(b), timeout=timeout)
        return value, met, waited

    def logs(self, item_uuid: str, expected: int, timeout: float = POLL_TIMEOUT) -> dict:
        """v1 saves logs after answering: poll until `expected` logs of the item are readable."""
        stored = self.item(item_uuid, wait=timeout)
        if stored is None:
            return {"content": [], "complete": False, "waited_s": timeout, "item_id": None}

        def fetch():
            status, body = self.call("GET", self.p("v1", f"log?filter.eq.item={stored['id']}&page.size=100"))
            if status != 200:
                raise ProbeError(f"list logs: {status} {message(body)}")
            return body.get("content", [])

        content, met, waited = poll(fetch, lambda c: len(c) >= expected, timeout=timeout)
        return {"content": content, "complete": met, "waited_s": waited, "item_id": stored["id"]}

    # cleanup ------------------------------------------------------------
    def list_own_launches(self) -> list[dict]:
        found, page = [], 1
        while True:
            query = urllib.parse.urlencode({"filter.cnt.name": PREFIX, "page.page": page, "page.size": 100,
                                            "page.sort": "id,ASC"})
            status, body = self.call("GET", self.p("v1", f"launch?{query}"))
            if status != 200 or not isinstance(body, dict):
                raise ProbeError(f"list launches: {status} {message(body)}")
            found += own_launches(body.get("content", []))
            if not has_next_page(body.get("page")):
                return found
            page += 1

    def cleanup(self) -> dict:
        """Delete this run's launches and leftovers of earlier runs (names starting with PREFIX only)."""
        report: dict = {"tracked_in_run": len(self.created), "tracked_resolved": 0}
        targets: dict[int, dict] = {}
        for launch_uuid in sorted(self.created):
            launch, met, _ = self.launch_until(launch_uuid, lambda b: True, timeout=5)
            # not found: e.g. a rerun re-keyed to another UUID; the name sweep below finds it
            if met and str(launch.get("name") or "").startswith(PREFIX):
                targets[launch["id"]] = launch
                report["tracked_resolved"] += 1
        swept = self.list_own_launches()
        report["found_by_name_sweep"] = len(swept)
        report["not_from_this_run"] = sum(1 for launch in swept if not launch["name"].startswith(self.name("")))
        for launch in swept:
            targets.setdefault(launch["id"], launch)
        stopped = 0
        for launch_id, launch in targets.items():
            if launch.get("status") == "IN_PROGRESS":
                status, body = self.call("PUT", self.p("v1", f"launch/{launch_id}/stop"),
                                         {"endTime": now(), "status": "STOPPED"})
                # 406: the launch finished between the listing and the stop (its finish is asynchronous)
                if status not in (200, 406):
                    raise ProbeError(f"stop launch {launch_id}: {status} {message(body)}")
                stopped += 1
        report["stopped"] = stopped
        deleted, not_found = [], []
        for batch in chunks(sorted(targets), 50):
            status, body = self.call("DELETE", self.p("v1", "launch?ids=" + ",".join(map(str, batch))))
            if status != 200 or not isinstance(body, dict):
                raise ProbeError(f"delete launches: {status} {message(body)}")
            if body.get("errors"):
                raise ProbeError(f"delete launches: errors {body['errors']}")
            deleted += body.get("successfullyDeleted") or []
            not_found += body.get("notFound") or []
        report.update(deleted=len(deleted), not_found=len(not_found))
        report["remaining_after_cleanup"] = len(self.list_own_launches())
        return report


# probes ----------------------------------------------------------------------
PROBES: dict[str, Callable[[Server], dict]] = {}


def probe(fn):
    PROBES[fn.__name__] = fn
    return fn


def finished(body: dict) -> bool:
    return body.get("status") != "IN_PROGRESS"


@probe
def parent_finish_with_open_child(s: Server) -> dict:
    """Finish a parent while its child is open, then finish the child late (v1 and v2)."""
    out = {}
    for api in ("v1", "v2"):
        launch = s.start_launch(api, suffix=f"open-child-{api}")
        _, parent = s.start_item(launch, "parent", api=api, type="SUITE")
        pid = parent["id"]
        s.item(pid, wait=POLL_TIMEOUT)
        _, child = s.start_item(launch, "child", parent=pid, api=api)
        cid = child["id"]
        s.item(cid, wait=POLL_TIMEOUT)
        parent_finish = s.finish_item(launch, pid, "PASSED", api=api)
        _, parent_done, parent_wait = s.item_until(pid, finished)
        after_parent = short(s.item(cid), "status", "endTime")
        late = s.finish_item(launch, cid, "FAILED", api=api)
        child, child_changed, child_wait = s.item_until(
            cid, lambda b: short(b, "status", "endTime") != after_parent, timeout=10)
        parent_after = short(s.item(pid), "status", "statistics")
        s.finish_launch(launch, api=api)
        launch_body, _, _ = s.launch_until(launch, finished)
        out[api] = {"parent_finish": parent_finish[0], "parent_finished_after_s": parent_wait if parent_done else None,
                    "child_after_parent_finish": after_parent,
                    "late_child_finish": [late[0], message(late[1])],
                    "child_after_late_finish": short(child, "status", "endTime"),
                    "child_changed_by_late_finish": child_changed, "late_finish_waited_s": child_wait,
                    "parent_after_late_finish": parent_after,
                    "launch_status": (launch_body or {}).get("status")}
    return out


@probe
def item_end_before_start(s: Server) -> dict:
    """Finish an item with an endTime one minute before its startTime (v1 and v2)."""
    out = {}
    for api in ("v1", "v2"):
        launch = s.start_launch(api, suffix=f"end-before-start-{api}")
        _, item = s.start_item(launch, "backwards", api=api, startTime=now())
        s.item(item["id"], wait=POLL_TIMEOUT)
        fin = s.finish_item(launch, item["id"], "PASSED", api=api, endTime=now(-60_000))
        got, met, waited = s.item_until(item["id"], finished)
        s.finish_launch(launch, api=api)
        out[api] = {"finish": [fin[0], message(fin[1])], "finish_applied": met, "waited_s": waited,
                    "stored": short(got, "status", "startTime", "endTime")}
    return out


@probe
def child_start_before_parent(s: Server) -> dict:
    """Start a child one minute before its parent's startTime (v1)."""
    launch = s.start_launch("v1", suffix="child-before-parent")
    _, parent = s.start_item(launch, "parent", type="SUITE")
    status, body = s.start_item(launch, "early child", parent=parent["id"], startTime=now(-60_000))
    s.finish_item(launch, parent["id"])
    s.finish_launch(launch)
    return {"v1": [status, (body or {}).get("errorCode"), message(body)]}


@probe
def launch_finish_before_start(s: Server) -> dict:
    """Finish a launch with an endTime one minute before its startTime (v1)."""
    launch = s.start_launch("v1", suffix="launch-backwards")
    status, body = s.call("PUT", s.p("v1", f"launch/{launch}/finish"), {"endTime": now(-60_000)})
    s.finish_launch(launch)
    return {"v1": [status, (body or {}).get("errorCode"), message(body)]}


@probe
def log_levels(s: Server) -> dict:
    """Send logs with known, lower-case, unknown and numeric levels; read the stored level back."""
    launch = s.start_launch("v1", suffix="log-levels")
    _, item = s.start_item(launch, "logs")
    sent = {}
    for level in ("trace", "TRACE", "warn", "WARNING", "verbose", "40000", "1"):
        status, _ = s.call("POST", s.p("v1", "log/entry"),
                           {"launchUuid": launch, "itemUuid": item["id"], "time": now(),
                            "level": level, "message": f"level {level}"})
        sent[level] = status
    s.finish_item(launch, item["id"])
    s.finish_launch(launch)
    accepted = sum(1 for status in sent.values() if status < 300)
    logs = s.logs(item["id"], accepted)
    stored = {log["message"].split(" ", 1)[1]: log.get("level") for log in logs["content"]}
    return {"sent_status": sent, "accepted": accepted, "readable": len(logs["content"]),
            "all_readable": logs["complete"], "waited_s": logs["waited_s"], "stored_level": stored}


@probe
def project_name_vs_key(s: Server) -> dict:
    """Address the project in a launch path by its key, its slug and its display name."""
    status, info = s.call("GET", f"/api/v1/project/{urllib.parse.quote(s.project, safe='')}")
    if status != 200 or not isinstance(info, dict):
        raise ProbeError(f"project info: {status} {message(info)}")
    ids = {"key": s.project, "slug": info.get("projectSlug"), "display_name": info.get("projectName")}
    out: dict = {"project_info": {"projectKey": info.get("projectKey"), "projectSlug": info.get("projectSlug"),
                                  "projectName": info.get("projectName"), "organization": info.get("organization")}}
    for label, value in ids.items():
        if not value:
            out[label] = {"value": value, "status": None}
            continue
        code, body = s.call("GET", project_path("v1", value, "launch?page.size=1"))
        same = [other for other, v in ids.items() if other != label and v == value]
        out[label] = {"value": value, "status": code, "message": None if code == 200 else message(body),
                      "same_string_as": same}
    return out


@probe
def attachment_part_name(s: Server) -> dict:
    """Send a log with an attachment under the part name 'file' and under another name."""
    launch = s.start_launch("v1", suffix="attachments")
    _, item = s.start_item(launch, "attachments")
    out: dict = {"sent": {}}
    for part in ("file", "attachment"):
        rq = [{"launchUuid": launch, "itemUuid": item["id"], "time": now(), "level": "INFO",
               "message": f"part {part}", "file": {"name": "probe.txt"}}]
        boundary = "skillsprobe" + uuid.uuid4().hex
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"json_request_part\"\r\n"
                f"Content-Type: application/json\r\n\r\n{json.dumps(rq)}\r\n"
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"{part}\"; filename=\"probe.txt\"\r\n"
                f"Content-Type: text/plain\r\n\r\nhello\r\n--{boundary}--\r\n").encode()
        status, resp = s.call("POST", s.p("v1", "log"), raw=body, ctype=f"multipart/form-data; boundary={boundary}")
        out["sent"][part] = [status, resp]
    s.finish_item(launch, item["id"])
    s.finish_launch(launch)
    accepted = sum(1 for status, _ in out["sent"].values() if status < 300)

    def with_binaries(content):
        return all(log.get("binaryContent") for log in content)

    logs = s.logs(item["id"], accepted)
    # the binary may be attached after the log row: give it the same time to appear
    if logs["complete"] and not with_binaries(logs["content"]):
        logs = poll(lambda: s.logs(item["id"], accepted, timeout=1), lambda r: with_binaries(r["content"]),
                    timeout=5)[0]
    out.update(accepted=accepted, all_readable=logs["complete"], waited_s=logs["waited_s"],
               stored_has_binary={log["message"]: bool(log.get("binaryContent")) for log in logs["content"]})
    return out


@probe
def limits(s: Server) -> dict:
    """Over-long launch/item names, uniqueId, attribute count and attribute length (v1)."""
    out = {}
    status, body = s.call("POST", s.p("v1", "launch"),
                          {"name": PREFIX + "x" * (257 - len(PREFIX)), "startTime": now()})
    if status < 300:
        s.created.add(body["id"])
    out["launch_name_257"] = status
    launch = s.start_launch("v1", suffix="limits")
    out["item_name_1025"] = s.start_item(launch, "x" * 1025)[0]
    out["unique_id_1025"] = s.start_item(launch, "uid", uniqueId="u" * 1025)[0]
    out["attributes_257"] = s.start_item(launch, "attrs", attributes=[{"key": "k", "value": str(i)} for i in range(257)])[0]
    out["attribute_empty_value"] = s.start_item(launch, "empty", attributes=[{"key": "build", "value": ""}])[0]
    status, item = s.start_item(launch, "long attr", attributes=[{"key": "k" * 600, "value": "v" * 600}])
    stored = s.item(item["id"]) if status < 300 else None
    attrs = (stored or {}).get("attributes") or [{}]
    out["attribute_600_chars"] = {"start": status, "stored_key_len": len(attrs[0].get("key") or ""),
                                  "stored_value_len": len(attrs[0].get("value") or "")}
    if status < 300:
        s.finish_item(launch, item["id"])
    s.finish_launch(launch)
    return out


@probe
def v2_invalid_body(s: Server) -> dict:
    """Send invalid requests to the asynchronous API: answered 400 or accepted and lost?

    A valid item started after the invalid ones (positive control) must become
    readable, so that "not stored" for an invalid one means the server dropped it."""
    launch = s.start_launch("v2", suffix="v2-invalid")
    s.launch_until(launch, lambda b: True)
    cases = {"blank_item_name": {"name": ""},
             "item_name_1025": {"name": "x" * 1025},
             "empty_attribute_value": {"name": "a", "attributes": [{"key": "k", "value": ""}]},
             "start_before_launch": {"name": "early", "startTime": now(-60_000)}}
    sent = {}
    for label, rq in cases.items():
        item_uuid = str(uuid.uuid4())
        status, body = s.start_item(launch, rq.pop("name"), api="v2", uuid=item_uuid, **rq)
        sent[label] = (status, message(body), item_uuid)
    control_uuid = str(uuid.uuid4())
    control_status, _ = s.start_item(launch, "valid control", api="v2", uuid=control_uuid)
    control, control_met, control_wait = s.item_until(control_uuid, lambda b: True)
    out: dict = {"positive_control": {"status": control_status, "readable": control_met, "waited_s": control_wait}}
    for label, (status, msg, item_uuid) in sent.items():
        stored = s.item(item_uuid, wait=5) if status < 300 else None
        out[label] = {"status": status, "message": msg if status >= 300 else None,
                      "stored": (stored is not None) if status < 300 else None}
    if control:
        s.finish_item(launch, control_uuid, api="v2")
    s.finish_launch(launch, api="v2")
    return out


@probe
def items_after_launch_finish(s: Server) -> dict:
    """Leave an item open, finish the launch, then start a new item in the finished launch."""
    launch = s.start_launch("v1", suffix="after-finish")
    _, open_item = s.start_item(launch, "left open")
    fin = s.finish_launch(launch)
    after_finish = short(s.item(open_item["id"]), "status")
    status, body = s.start_item(launch, "late item")
    late = short(s.item(body["id"]), "status") if status < 300 else message(body)
    return {"launch_finish": fin[0], "open_item_after_launch_finish": after_finish,
            "new_item_after_finish": [status, late]}


@probe
def root_retry(s: Server) -> dict:
    """Start a root item with retry: true, and one with only retryOf (pointing at another root)."""
    launch = s.start_launch("v1", suffix="root-retry")
    _, first = s.start_item(launch, "root", uniqueId="probe-root-retry")
    s.finish_item(launch, first["id"], "FAILED")
    status, body = s.start_item(launch, "root", uniqueId="probe-root-retry", retry=True, retryOf=first["id"])
    retry_flag = [status, (body or {}).get("errorCode"), message(body)]
    status2, body2 = s.start_item(launch, "root", uniqueId="probe-root-retry", retryOf=first["id"])
    only_retry_of = [status2, (body2 or {}).get("errorCode") if status2 >= 300 else None]
    if status2 < 300:
        s.finish_item(launch, body2["id"], "PASSED")
        only_retry_of.append(short(s.item(body2["id"]), "status", "path"))
    s.finish_launch(launch)
    return {"retry_true_on_root": retry_flag, "retryOf_only_on_root": only_retry_of}


RETRY_VARIANTS = {
    # name: (retry fields on start of attempts 2 and 3, extra fields on finish of attempts 2 and 3)
    "start_only": (True, lambda first: {}),
    "finish_repeats_retry": (True, lambda first: {"retry": True}),
    "finish_repeats_stale_retryOf": (True, lambda first: {"retryOf": first}),
    "finish_only_retry": (False, lambda first: {"retry": True}),
}


@probe
def retry_chain(s: Server) -> dict:
    """Attempts 1, 2 (retryOf=1) and 3 (retryOf=1, stale), with retry fields on start and/or finish."""
    out = {}
    for variant, (on_start, on_finish) in RETRY_VARIANTS.items():
        launch = s.start_launch("v1", suffix=f"retries-{variant}")
        _, suite = s.start_item(launch, "suite", type="SUITE")
        ids: list[str] = []
        finishes = []
        for n in range(1, 4):
            extra = {"uniqueId": "probe-retry", "testCaseId": "probe-retry"}
            if n > 1 and on_start:
                extra.update(retry=True, retryOf=ids[0])
            status, body = s.start_item(launch, "flaky", parent=suite["id"], **extra)
            if status >= 300:
                raise ProbeError(f"{variant} attempt {n}: {status} {body}")
            ids.append(body["id"])
            fin_extra = on_finish(ids[0]) if n > 1 else {}
            finishes.append(s.finish_item(launch, body["id"], "FAILED" if n < 3 else "PASSED", **fin_extra)[0])
        s.finish_item(launch, suite["id"])
        s.finish_launch(launch)
        launch_body, _, _ = s.launch_until(launch, finished)
        attempts = []
        for n, item_uuid in enumerate(ids, 1):
            it = s.item(item_uuid) or {}
            attempts.append({"n": n, "id": it.get("id"), "status": it.get("status"), "retryOf": it.get("retryOf"),
                             "hasRetries": it.get("hasRetries"), "retries": len(it.get("retries") or []),
                             "path": it.get("path")})
        out[variant] = {"finish_status": finishes, "attempts": attempts,
                        "launch_executions": ((launch_body or {}).get("statistics") or {}).get("executions")}
    return out


@probe
def log_level_filter(s: Server) -> dict:
    """Store info, error and an unknown level; query with equal and greater-or-equal filters."""
    launch = s.start_launch("v1", suffix="log-filter")
    _, item = s.start_item(launch, "logs")
    accepted = 0
    for level in ("info", "error", "bogus"):
        status, _ = s.call("POST", s.p("v1", "log/entry"), {"launchUuid": launch, "itemUuid": item["id"],
                                                           "time": now(), "level": level, "message": level})
        accepted += status < 300
    s.finish_item(launch, item["id"])
    s.finish_launch(launch)
    logs = s.logs(item["id"], accepted)
    out: dict = {"accepted": accepted, "all_readable": logs["complete"], "waited_s": logs["waited_s"],
                 "stored_level": {log["message"]: log.get("level") for log in logs["content"]}}
    for flt in ("filter.eq.level=error", "filter.gte.level=error", "filter.gte.level=40000",
                "filter.in.level=error,unknown", "filter.gte.level=info"):
        status, body = s.call("GET", s.p("v1", f"log?filter.eq.item={logs['item_id']}&{flt}&page.size=50"))
        out[flt] = [status, sorted(log["message"] for log in (body or {}).get("content", []))
                    if status == 200 else message(body)]
    return out


@probe
def rerun_uuid(s: Server) -> dict:
    """Rerun a launch by name, sending a new uuid, on v1 and v2: which UUID does the stored launch have?"""
    out = {}
    for api in ("v1", "v2"):
        suffix = f"rerun-{api}-{uuid.uuid4().hex[:6]}"
        first = s.start_launch(api, suffix=suffix)
        _, readable, first_wait = s.launch_until(first, lambda b: True)
        s.finish_launch(first, api=api)
        _, first_finished, _ = s.launch_until(first, finished)
        sent = str(uuid.uuid4())
        s.created.add(sent)
        status, body = s.call("POST", s.p(api, "launch"),
                              {"name": s.name(suffix), "startTime": now(), "mode": "DEFAULT",
                               "rerun": True, "uuid": sent})
        got = (body or {}).get("id") if isinstance(body, dict) else None
        if got:
            s.created.add(got)

        def both():
            return {"original": s.get_launch(first), "sent": s.get_launch(sent)}

        def rerun_visible(v):
            orig = v["original"][1]
            return v["sent"][0] == 200 or bool(orig and (orig.get("rerun") or orig.get("status") == "IN_PROGRESS"))

        views, visible, waited = poll(both, rerun_visible)

        def view(code_body):
            code, b = code_body
            return {"http": code, **(short(b, "id", "uuid", "number", "status", "rerun") or {})}

        by_orig, by_sent = view(views["original"]), view(views["sent"])
        stored = by_sent.get("uuid") or by_orig.get("uuid")
        out[api] = {"first_readable": readable, "first_readable_after_s": first_wait,
                    "first_finished_before_rerun": first_finished,
                    "rerun_status": status, "answer_is_original": got == first, "answer_is_sent_uuid": got == sent,
                    "rerun_visible": visible, "waited_s": waited,
                    "get_by_original_uuid": by_orig, "get_by_sent_uuid": by_sent,
                    "stored_uuid_is": "sent" if stored == sent else "original" if stored == first else stored}
        if got:
            s.finish_launch(got, api=api)
    return out


def main(argv: list[str]) -> int:
    if "--list" in argv:
        for name, fn in PROBES.items():
            print(f"{name}: {(fn.__doc__ or '').strip().splitlines()[0]}")
        return 0
    if not sandbox_confirmed(argv, os.environ):
        sys.exit("error: the probes write to RP_PROJECT and delete skills-probe-* launches there; "
                 "confirm it is a sandbox project with --sandbox or RP_PROBE_SANDBOX=1")
    names = [a for a in argv if not a.startswith("-")] or list(PROBES)
    unknown = [n for n in names if n not in PROBES]
    if unknown:
        sys.exit(f"error: unknown probe(s): {', '.join(unknown)} (see --list)")
    s = Server()
    status, info = s.call("GET", "/api/info")
    build = (info or {}).get("build") or {} if isinstance(info, dict) else {}
    results: dict = {"server": {"name": build.get("name"), "version": build.get("version")} if status == 200 else status,
                     "date": datetime.now(timezone.utc).date().isoformat(), "run_id": s.run_id,
                     "probes": {}}
    exit_code = 0
    try:
        results["cleanup_before"] = s.cleanup()
    except (ProbeError, urllib.error.URLError, OSError) as err:
        results["cleanup_before"] = {"error": repr(err)}
        names, exit_code = [], 1  # do not write more launches when they cannot be deleted
    try:
        for name in names:
            try:
                results["probes"][name] = {"probe": name, **PROBES[name](s)}
            except Exception as err:  # noqa: BLE001 - record and go on
                results["probes"][name] = {"probe": name, "error": repr(err)}
    finally:
        try:
            results["cleanup"] = s.cleanup()
        except (ProbeError, urllib.error.URLError, OSError) as err:
            results["cleanup"] = {"error": repr(err)}
            print(f"error: cleanup failed: {err!r}", file=sys.stderr)
            exit_code = 1
        json.dump(results, sys.stdout, indent=2, ensure_ascii=False)
        print()
    return exit_code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
