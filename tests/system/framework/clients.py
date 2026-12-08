"""Typed, small HTTP clients for the external clinic and Camunda contracts.

These adapters contain no scenario assertions or application business logic.
All authentication material is taken from the generated disposable test env.
"""
import base64
import hashlib
import hmac
import json
import time
from urllib import error, parse, request


class ApiFailure(AssertionError):
    """Unexpected HTTP status or malformed JSON; no secrets/body in errors."""


def _send(url, method="GET", payload=None, headers=None, expected=200):
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    fields = dict(headers or {})
    if body is not None:
        fields["Content-Type"] = "application/json"
    req = request.Request(url, data=body, headers=fields, method=method)
    try:
        with request.urlopen(req, timeout=12) as response:
            status = response.status
            raw = response.read()
    except error.HTTPError as exc:
        status = exc.code
        raw = exc.read()
    except (OSError, error.URLError, TimeoutError) as exc:
        raise ApiFailure(f"{method} {parse.urlsplit(url).path}: transport failure: "
                         f"{type(exc).__name__}") from exc
    if status != expected:
        raise ApiFailure(f"{method} {parse.urlsplit(url).path}: expected HTTP {expected}, "
                         f"received HTTP {status}")
    # Negative security tests may deliberately receive an HTML error page from
    # a servlet filter. The status, not its representation, is their contract.
    if expected >= 400 or not raw:
        return None
    try:
        return json.loads(raw)
    except (ValueError, UnicodeDecodeError) as exc:
        if expected in (204, 302):
            return None
        raise ApiFailure(f"{method} {parse.urlsplit(url).path}: response was not JSON") from exc


class ClinicApi:
    def __init__(self, base, values):
        self.base = base.rstrip("/")
        self.token = values["CLINIC_INTERNAL_TOKEN"]
        self.signing_key = values["CLINIC_STAFF_ASSERTION_SECRET"].encode()

    def _headers(self, method, path, actor_id=None):
        headers = {"X-Clinic-Internal-Token": self.token}
        if actor_id is not None:
            actor_id = int(actor_id)
            if actor_id < 1:
                raise ValueError("Clinic actor ID must be positive")
            stamp = str(int(time.time()))
            canonical = parse.urlsplit(path).path
            signed = f"{actor_id}\n{stamp}\n{method.upper()}\n{canonical}".encode()
            signature = base64.urlsafe_b64encode(
                hmac.new(self.signing_key, signed, hashlib.sha256).digest()
            ).rstrip(b"=").decode()
            headers.update({"X-Clinic-Staff-Id": str(actor_id),
                            "X-Clinic-Staff-Timestamp": stamp,
                            "X-Clinic-Staff-Signature": signature})
        return headers

    def request(self, method, path, payload=None, actor_id=None, expected=200):
        if not path.startswith("/client/"):
            raise ValueError("Clinic API client accepts /client/ paths only")
        return _send(self.base + path, method, payload,
                     self._headers(method, path, actor_id), expected=expected)

    def get(self, path, actor_id=None, expected=200):
        return self.request("GET", path, actor_id=actor_id, expected=expected)

    def post(self, path, payload, actor_id=None, expected=200):
        return self.request("POST", path, payload=payload,
                            actor_id=actor_id, expected=expected)

    def bootstrap_staff_id(self, values):
        data = self.post("/client/clinic/staff/authenticate",
                         {"username": values["CLINIC_STAFF_USERNAME"],
                          "password": values["CLINIC_STAFF_PASSWORD"]})
        if not isinstance(data, dict) or not isinstance(data.get("id"), int):
            raise ApiFailure("Clinic bootstrap authentication returned no staff ID")
        return data["id"]


class CamundaApi:
    def __init__(self, base, values):
        self.base = base.rstrip("/") + "/engine-rest"
        raw = (values["CAMUNDA_USER"] + ":" + values["CAMUNDA_PASSWORD"]).encode()
        self.headers = {"Authorization": "Basic " + base64.b64encode(raw).decode()}

    def query(self, route, **params):
        if not route.startswith("/") or ".." in route:
            raise ValueError("Invalid Camunda endpoint")
        uri = self.base + route
        if params:
            uri += "?" + parse.urlencode(params)
        return _send(uri, headers=self.headers)

    def tasks(self, process_id, task_key=None):
        params = {"processInstanceId": process_id}
        if task_key is not None:
            params["taskDefinitionKey"] = task_key
        return self.query("/task", **params)

    def variable_values(self, process_id, name):
        return [v.get("value") for v in self.query(
            "/variable-instance", processInstanceId=process_id,
            variableName=name)]

    def process_finished(self, process_id):
        history = self.query("/history/process-instance", processInstanceId=process_id)
        return any(x.get("endTime") for x in history)

    def historic_variable_values(self, process_id, name):
        return [v.get("value") for v in self.query(
            "/history/variable-instance", processInstanceId=process_id,
            variableName=name)]

    def lab_order_history_count(self, order_id):
        events = self.query("/history/variable-instance",
                            processDefinitionKey="lab_process",
                            variableName="orderId")
        return sum(event.get("value") == order_id for event in events)
