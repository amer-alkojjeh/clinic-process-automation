"""AT-09 — clinic staff authorization, state and attributed audit evidence."""
import secrets

from tests.system.framework.audit import assert_audit_row_immutable
from tests.system.framework.clients import ClinicApi, _send


def test_staff_roles_and_disabled_account_are_enforced(
        api, values, staff_id, database):
    path = "/client/clinic/staff"

    # The legacy contract also covers a request with the internal header absent.
    _send(api.base + "/client/clinic/treatments", expected=401)

    # The internal API token and signed active actor are separate boundaries.
    untrusted = ClinicApi(api.base, {
        "CLINIC_INTERNAL_TOKEN": "synthetic-unauthorized-token",
        "CLINIC_STAFF_ASSERTION_SECRET": values["CLINIC_STAFF_ASSERTION_SECRET"],
    })
    untrusted.get("/client/clinic/treatments", expected=401)
    api.get("/client/clinic/treatments", expected=403)
    api.get(path, expected=403)

    # A legitimate staff ID with no signed assertion is still a spoofed actor.
    unsigned_headers = {"X-Clinic-Internal-Token": values["CLINIC_INTERNAL_TOKEN"],
                        "X-Clinic-Staff-Id": str(staff_id)}
    for protected_path in ("/client/clinic/staff",
                           "/client/clinic/treatments",
                           "/client/clinic/treatments/42"):
        _send(api.base + protected_path, headers=unsigned_headers, expected=403)
    # A forged signature does not become valid merely because the ID exists.
    forged = api._headers("GET", "/client/clinic/staff", actor_id=staff_id)
    forged["X-Clinic-Staff-Signature"] = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    _send(api.base + "/client/clinic/staff", headers=forged, expected=403)


    username = "system-staff-" + secrets.token_hex(6)
    password = "Synthetic-" + secrets.token_urlsafe(16)
    payload = {"username": username, "displayName": "Synthetic Clinic Staff",
               "password": password}
    created = api.post(path, payload, actor_id=staff_id, expected=201)
    assert type(created["id"]) is int and created["id"] > 0
    assert created["username"] == username
    assert created["role"] == "CLINIC_STAFF"
    assert created["enabled"] is True
    assert "password" not in created and "passwordHash" not in created

    accounts = api.get(path, actor_id=staff_id)
    matches = [item for item in accounts if item.get("id") == created["id"]]
    assert len(matches) == 1
    assert "password" not in matches[0]
    assert "passwordHash" not in matches[0]
    assert database.audit_count("STAFF_ACCOUNT_CREATED", "CLINIC_STAFF",
                                created["id"], staff_id) == 1

    audit_row_id = database.audit_event_id(
        "STAFF_ACCOUNT_CREATED", "CLINIC_STAFF", created["id"], staff_id)
    assert_audit_row_immutable(database.manifest, values, audit_row_id)
    # Both rejected probes must leave the original audit event intact.
    assert database.audit_event_id(
        "STAFF_ACCOUNT_CREATED", "CLINIC_STAFF", created["id"], staff_id) == audit_row_id


    auth = {"username": username, "password": password}
    assert api.post(path + "/authenticate", auth)["role"] == "CLINIC_STAFF"
    api.get(path, actor_id=created["id"], expected=403)
    api.post(path, {"username": "should-not-be-created",
                    "displayName": "Unauthorized staff",
                    "password": "untrusted-password"},
             actor_id=created["id"], expected=403)
    assert isinstance(api.get("/client/clinic/treatments",
                              actor_id=created["id"]), list)

    disabled = api.request("PATCH", f"{path}/{created['id']}/enabled",
                           {"enabled": False}, actor_id=staff_id)
    assert disabled["enabled"] is False
    api.post(path + "/authenticate", auth, expected=401)
    api.get("/client/clinic/treatments", actor_id=created["id"], expected=403)
    assert database.audit_count("STAFF_ACCOUNT_DISABLED", "CLINIC_STAFF",
                                created["id"], staff_id) == 1

    enabled = api.request("PATCH", f"{path}/{created['id']}/enabled",
                          {"enabled": True}, actor_id=staff_id)
    assert enabled["enabled"] is True
    assert api.post(path + "/authenticate", auth)["id"] == created["id"]
    assert database.audit_count("STAFF_ACCOUNT_ENABLED", "CLINIC_STAFF",
                                created["id"], staff_id) == 1
