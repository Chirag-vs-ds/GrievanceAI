"""Day 3 authorization and tracking checks with disposable MySQL."""
import os
import secrets
import time
import unittest
from unittest.mock import patch

from sqlalchemy.exc import SQLAlchemyError

from backend.provision_admin import manage_account
from backend.app.database.models import ActivityLog, Grievance, GrievanceHistory, Role, User
from backend.app.services import admin_auth as auth
from backend.app.services.grievance_service import tracking_digest
from backend.test_admin_auth import StaffTestCase

LOGIN = "/api/admin/login"
SUMMARY = "/api/admin/analytics/summary"
CASES = "/api/grievances/"
TRACK = CASES + "track"
PREDICT = CASES + "predict"


@unittest.skipUnless(os.getenv("RUN_MYSQL_MIGRATIONS") == "1", "Requires disposable MySQL")
class SecurityTests(StaffTestCase):
    def setUp(self):
        super().setUp()
        with self.factory() as db:
            for role, username, scope in [
                (auth.OFFICER, "officer", "North"),
                (auth.ANALYST, "analyst", None),
                ("Unrecognized", "unknown-role", None),
            ]:
                record = Role(name=role)
                db.add(record)
                db.flush()
                db.add(User(username=username, role_id=record.id, department=scope,
                            password_hash=self.password_hash, is_active=True))
            for index, department in enumerate(["North", "South", "north"]):
                db.add(Grievance(grievance_id=f"legacy-{index}", complaint_text="Fictional case",
                                 category="Query", department=department))
            db.commit()

    def test_department_scope_and_audit(self):
        self.login("officer")
        self.assertEqual(self.client.get("/api/admin/me").json()["department"], "North")
        self.assertEqual(self.client.get("/api/admin/activity-logs").status_code, 403)
        summary = self.client.get(SUMMARY).json()
        self.assertEqual(summary["total_grievances"], 1)
        self.assertEqual(summary["department_distribution"], [{"department": "North", "count": 1}])
        self.assertEqual(summary["status_summary"]["pending"], 1)
        listing = self.client.get(CASES, params={"department": "South", "category": "Query"}).json()
        self.assertEqual([g["department"] for g in listing["grievances"]], ["North"])
        for reference in ("legacy-1", "legacy-2", "unknown"):
            url = CASES + reference
            self.assertEqual(self.client.get(url).status_code, 404)
            self.assertEqual(self.client.patch(url + "/status", json={"status": "Resolved"}).status_code, 404)
        own = CASES + "legacy-0"
        self.assertEqual(self.client.get(own).status_code, 200)
        self.assertEqual(self.client.patch(own + "/status", json={"status": "Resolved"}).status_code, 200)
        with self.factory() as db:
            self.assertEqual(db.query(Grievance).filter_by(status="Pending").count(), 2)
            officer = db.query(User).filter_by(username="officer").one()
            history = db.query(GrievanceHistory).one()
            self.assertEqual((history.actor_id, history.new_status), (officer.id, "Resolved"))
            audit = db.query(ActivityLog).filter_by(action_type="STATUS_UPDATE").one()
            self.assertEqual(audit.admin_username, "officer")

    def test_analyst_aggregate_only(self):
        self.login("analyst")
        summary = self.client.get(SUMMARY)
        self.assertEqual(summary.json()["total_grievances"], 3)
        self.assertFalse(any(key in summary.text for key in ("complaint", "grievance_id", "legacy-")))
        for url in (CASES, CASES + "legacy-0", "/api/admin/activity-logs"):
            self.assertEqual(self.client.get(url).status_code, 403)
        response = self.client.patch(CASES + "legacy-0/status", json={"status": "Resolved"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.post("/api/admin/logout").status_code, 200)

    def test_active_account_and_session_revalidation(self):
        for username in ("unknown-role", "absent"):
            self.assertEqual(self.client.post(LOGIN, json={
                "username": username, "password": self.password
            }).status_code, 401)
        self.login("officer")
        with self.factory() as db:
            officer = db.query(User).filter_by(username="officer").one()
            officer.department = None
            db.commit()
        self.assertEqual(self.client.get(CASES).status_code, 401)
        self.assertEqual(self.client.post(LOGIN, json={
            "username": "officer", "password": self.password
        }).status_code, 401)
        self.login()
        with self.factory() as db:
            db.query(User).filter_by(username="test-admin").update({"is_active": False})
            db.commit()
        self.assertEqual(self.client.get(SUMMARY).status_code, 401)
        self.assertEqual(self.client.post(LOGIN, json={
            "username": "test-admin", "password": self.password
        }).status_code, 401)

    def test_server_expiry_and_password_rotation(self):
        self.login()
        with self.factory() as db:
            db.query(auth.AdminSession).update({"expires_at": int(time.time()) - 1})
            db.commit()
        self.assertEqual(self.client.get(CASES).status_code, 401)
        self.login()
        with self.factory() as db:
            db.query(User).filter_by(username="test-admin").update({
                "password_hash": auth.hasher.hash(secrets.token_urlsafe(24))
            })
            db.commit()
        self.assertEqual(self.client.get(CASES).status_code, 401)

    def test_tracking_and_legacy_denial(self):
        complaint = "Fictional update request."
        submitted = self.client.post(PREDICT, json={"complaint": complaint})
        self.assertEqual(submitted.status_code, 200)
        self.assertEqual(submitted.headers["cache-control"], "no-store")
        receipt = submitted.json()
        gid, secret = receipt["grievance_id"], receipt["tracking_secret"]
        self.assertEqual(len(secret), 43)
        with self.factory() as db:
            record = db.query(Grievance).filter_by(grievance_id=gid).one()
            self.assertTrue(record.tracking_secret_hash == tracking_digest(secret))
            self.assertFalse(secret in record.complaint_text)
        self.assertEqual(self.client.get(CASES + gid).status_code, 401)
        self.assertEqual(self.client.get(CASES + "legacy-0").status_code, 401)
        self.assertEqual(self.client.post(TRACK, json={"grievance_id": gid}).status_code, 422)
        errors = []
        for reference, value in [(gid, secrets.token_urlsafe(32)), ("legacy-0", secret), ("absent", secret)]:
            response = self.client.post(TRACK, json={"grievance_id": reference, "tracking_secret": value})
            self.assertEqual(response.status_code, 404)
            self.assertFalse(value in response.text)
            errors.append(response.text)
        self.assertEqual(len(set(errors)), 1)
        response = self.client.post(TRACK, json={"grievance_id": gid, "tracking_secret": secret})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()), {"grievance_id", "status", "created_at", "updated_at"})
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.login()
        for endpoint in (CASES, CASES + gid, "/api/admin/activity-logs"):
            data = self.client.get(endpoint)
            self.assertEqual(data.status_code, 200)
            self.assertFalse(secret in data.text or tracking_digest(secret) in data.text)

    def test_sanitized_errors_and_limits(self):
        marker = secrets.token_urlsafe(32)
        for url, body in [(LOGIN, {"password": marker}), (TRACK, {"tracking_secret": marker * 4})]:
            response = self.client.post(url, json=body)
            self.assertEqual(response.status_code, 422)
            self.assertFalse(marker in response.text)
        with patch("backend.app.routes.admin_auth.issue_session", side_effect=SQLAlchemyError(marker)):
            failure = self.client.post(LOGIN, json={"username": "test-admin", "password": self.password})
        self.assertEqual(failure.status_code, 503)
        self.assertFalse(marker in failure.text)
        for _ in range(20):
            self.client.post(TRACK, json={"grievance_id": "absent", "tracking_secret": marker})
        limited = self.client.post(TRACK, json={"grievance_id": "absent", "tracking_secret": marker})
        self.assertEqual(limited.status_code, 429)
        self.assertEqual(limited.headers["retry-after"], "60")

    def test_failed_status_transaction(self):
        self.login()
        with patch("sqlalchemy.orm.Session.commit", side_effect=SQLAlchemyError("simulated")):
            result = self.client.patch(CASES + "legacy-0/status", json={"status": "Resolved"})
        self.assertEqual(result.status_code, 503)
        with self.factory() as db:
            self.assertEqual(db.query(GrievanceHistory).count(), 0)
            self.assertEqual(db.query(ActivityLog).filter_by(action_type="STATUS_UPDATE").count(), 0)
            self.assertEqual(db.query(Grievance).filter_by(status="Pending").count(), 3)

    def test_interactive_account_creation_and_reset(self):
        def operate(inputs, password, reset=False):
            with self.factory() as db, patch("builtins.input", side_effect=inputs), \
                    patch("getpass.getpass", return_value=password), \
                    patch("backend.provision_admin.ensure_signing_key"):
                manage_account(db, reset=reset)

        operate(["new-officer", auth.OFFICER, "North"], self.password)
        self.login("new-officer")
        self.assertEqual(self.client.get(CASES).json()["total"], 1)
        with self.assertRaises(SystemExit):
            operate(["new-officer"], self.password)
        operate(["new-officer"], secrets.token_urlsafe(32), reset=True)
        self.assertEqual(self.client.get(CASES).status_code, 401)
        self.assertEqual(self.client.post(LOGIN, json={
            "username": "new-officer", "password": self.password
        }).status_code, 401)
        with self.factory() as db:
            for event in ("STAFF_PROVISIONED", "STAFF_PASSWORD_RESET"):
                self.assertEqual(db.query(ActivityLog).filter_by(action_type=event).count(), 1)
