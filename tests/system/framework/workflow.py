"""Scenario fixtures: create synthetic records and perform business *actions* only.

Scenario expected values and assertions remain in test modules.
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import secrets
import time


@dataclass(frozen=True)
class Case:
    user_id: int
    treatment_id: int
    patient_process_id: str
    clinic_process_id: str
    patient_email: str
    # Generated sandbox-only secret, omitted from pytest object repr/logging.
    patient_password: str = field(default="", repr=False)


class WorkflowDriver:
    def __init__(self, api):
        self.api = api

    def create_case(self, *, kind="Routine Check Up / Consultancy", minutes=None):
        token = secrets.token_hex(8)
        email = f"system-{token}@example.invalid"
        password = "synthetic-only-" + secrets.token_urlsafe(12)
        user = {"email": email, "userName": "Synthetic system fixture",
                "password": password, "phoneNumber": "0000000000"}
        reg = self.api.post("/client/register", user)
        if not isinstance(reg, dict) or type(reg.get("id")) is not int:
            raise AssertionError("Registration response missing user ID")
        login = self.api.post("/client/login", {"email": email, "password": password})
        if not isinstance(login, dict) or not login.get("processInstanceId"):
            raise AssertionError("Login response missing patient BPMN process")
        if minutes is None:
            date = datetime.now(timezone.utc) + timedelta(days=2)
        else:
            date = datetime.now(timezone.utc) + timedelta(minutes=minutes)
        date = date.replace(second=0, microsecond=0)
        payload = {"userId": reg["id"], "type": kind,
                   "date": date.strftime("%Y-%m-%dT00:00:00.000Z"),
                   "time": date.strftime("%H:%M:00"),
                   "notes": "Synthetic independent system test"}
        created = self.api.post("/client/request-treatment", payload)
        record = created["data"]
        if not record.get("processInstanceId") or not record.get("patientProcessInstanceId"):
            raise AssertionError("New treatment missing correlated BPMN process IDs")
        if type(record.get("id")) is not int:
            raise AssertionError("New treatment has no ID")
        return Case(reg["id"], record["id"], record["patientProcessInstanceId"],
                    record["processInstanceId"], email, password)

    def review(self, case, actor_id, approved=True):
        return self.api.post(f"/client/treatments/{case.treatment_id}/clinic-review",
                             {"approved": approved}, actor_id=actor_id)

    def decide(self, case, actor_id, comments="Synthetic clinic confirmation",
               proposed_date=None, proposed_time=None):
        payload = {"comments": comments}
        if proposed_date is not None or proposed_time is not None:
            payload.update({"proposedDate": proposed_date,
                            "proposedTime": proposed_time})
        return self.api.post(f"/client/treatments/{case.treatment_id}/clinic-decision",
                             payload, actor_id=actor_id)

    def respond(self, case, accepted=True, user_id=None, expected=200):
        return self.api.post(f"/client/treatments/{case.treatment_id}/patient-response",
                             {"userId": case.user_id if user_id is None else user_id,
                              "accepted": accepted}, expected=expected)

    def treatment(self, case, user_id=None, expected=200):
        uid = case.user_id if user_id is None else user_id
        return self.api.get(f"/client/treatments/{case.treatment_id}?userId={uid}",
                            expected=expected)

    def feedback_available(self, case, user_id=None, expected=200):
        uid = case.user_id if user_id is None else user_id
        return self.api.get(
            f"/client/treatments/{case.treatment_id}/feedback-availability?userId={uid}",
            expected=expected)

    def submit_feedback(self, case, user_id=None, rating="Excellent",
                        comments="Synthetic quality check", expected=204):
        uid = case.user_id if user_id is None else user_id
        return self.api.post(f"/client/treatments/{case.treatment_id}/feedback",
                             {"userId": uid, "rating": rating, "comments": comments},
                             expected=expected)

    def invoice(self, case, user_id=None, expected=200):
        uid = case.user_id if user_id is None else user_id
        return self.api.get(f"/client/treatments/{case.treatment_id}/invoice?userId={uid}",
                            expected=expected)

    def notifications(self, case, user_id=None):
        uid = case.user_id if user_id is None else user_id
        return self.api.get(f"/client/notifications?userId={uid}")

    def mark_notification_read(self, notification_id, user_id, expected=204):
        if type(notification_id) is not int or notification_id <= 0:
            raise ValueError("Invalid notification ID")
        if type(user_id) is not int or user_id < 0:
            raise ValueError("Invalid notification owner ID")
        return self.api.request("POST",
                                f"/client/notifications/{notification_id}/read?userId={user_id}",
                                expected=expected)


def wait_until(read, matches, *, label, timeout=30, interval=0.5):
    """Bounded eventual-consistency polling; exceptions are never silently hidden."""
    if timeout <= 0 or interval <= 0:
        raise ValueError("Poll deadline and interval must be positive")
    deadline = time.monotonic() + timeout
    last = None
    while True:
        last = read()
        if matches(last):
            return last
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise AssertionError(f"{label} did not reach expected condition; "
                                 f"last observation: {repr(last)[:180]}")
        time.sleep(min(interval, remaining))
