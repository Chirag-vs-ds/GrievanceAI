"""Opt-in MySQL integration tests. Never migrate the application's database."""
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from alembic.config import CommandLine, Config
from alembic.util import CommandError
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from backend.app.database.connection import DATABASE_URL
from backend.app.database.models import Base, Grievance
from backend.app.services import grievance_service

CONFIG = str(Path(__file__).with_name("alembic.ini"))
COMPLAINT = "Fictional \u0936\u093f\u0915\u093e\u092f\u0924 \U0001f600"
PREDICTION = {"predicted_category": "General Query", "suggested_department": "Demo"}


@unittest.skipUnless(os.getenv("RUN_MYSQL_MIGRATIONS") == "1", "Opt-in disposable MySQL tests")
class MigrationTests(unittest.TestCase):
    def setUp(self):
        # Identifiers come exclusively from uuid4, never from user input.
        self.name = "grievanceai_test_" + uuid4().hex
        server = create_engine(DATABASE_URL.set(database="information_schema"))
        self.addCleanup(server.dispose)
        with server.connect() as conn:
            conn.exec_driver_sql(
                f"CREATE DATABASE {self.name} CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
        # Register cleanup only after CREATE succeeds (never reuse a database).
        self.addCleanup(self.drop_created_database, server, self.name)
        self.engine = create_engine(DATABASE_URL.set(database=self.name))
        self.addCleanup(self.engine.dispose)

    def drop_created_database(self, server, name):
        self.assertTrue(name.startswith("grievanceai_test_"))
        self.assertNotEqual(name.lower(), DATABASE_URL.database.lower())
        with server.connect() as conn:
            conn.exec_driver_sql(f"DROP DATABASE {name}")

    def migrate(self, *args):
        cli = CommandLine()
        opts = cli.parser.parse_args(["--raiseerr", "-x", "database=" + self.name, *args])
        cli.run_cmd(Config(CONFIG, cmd_opts=opts), opts)

    def revision(self):
        with self.engine.connect() as conn:
            return conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one()

    def test_fresh_install_and_rollback(self):
        self.migrate("upgrade", "head")
        self.assertEqual(self.revision(), "0002")
        self.assertEqual(set(inspect(self.engine).get_table_names()),
                         set(Base.metadata.tables) | {"alembic_version"})
        self.migrate("check")
        self.migrate("upgrade", "head")
        with self.assertRaises(CommandError):
            self.migrate("downgrade", "base")
        self.assertEqual(self.revision(), "0002")
        self.migrate("downgrade", "0001")
        self.assertEqual(self.revision(), "0001")
        self.migrate("upgrade", "head")
        self.assertEqual(self.revision(), "0002")

    def test_legacy_stamp_preserves_rows(self):
        self.migrate("upgrade", "0001")
        # Exercise today's submission path on an unversioned V1 schema.
        with self.engine.begin() as conn:
            conn.exec_driver_sql("DROP TABLE alembic_version")
            conn.exec_driver_sql("INSERT INTO activity_logs (admin_username, action_type) "
                                 "VALUES ('fictional', 'TEST')")
            conn.exec_driver_sql("INSERT INTO admin_sessions VALUES ('fictional', 0)")
        with Session(self.engine) as session:
            grievance_service.save_grievance(session, COMPLAINT, PREDICTION)

        def snapshot():
            with self.engine.connect() as conn:
                return [dict(conn.exec_driver_sql(f"SELECT * FROM {name}").mappings().one())
                        for name in ("grievances", "activity_logs", "admin_sessions")]

        before = snapshot()
        self.assertEqual(before[0]["complaint_text"], COMPLAINT)
        with self.assertRaises(CommandError):
            self.migrate("upgrade", "head")
        with self.assertRaises(CommandError):
            self.migrate("stamp", "head")
        self.assertNotIn("alembic_version", inspect(self.engine).get_table_names())
        self.migrate("stamp", "0001")
        self.assertEqual(self.revision(), "0001")
        self.migrate("upgrade", "head")
        after = snapshot()
        self.assertIsNone(after[0].pop("tracking_secret_hash"))
        self.assertEqual(after, before)
        self.migrate("downgrade", "0001")
        self.assertEqual(snapshot(), before)

    def test_reject_schema_drift(self):
        self.migrate("upgrade", "0001")
        with self.engine.begin() as conn:
            conn.exec_driver_sql("DROP TABLE alembic_version")
            conn.exec_driver_sql("ALTER TABLE grievances ALTER status SET DEFAULT 'Other'")
        with self.assertRaisesRegex(CommandError, "schema mismatch"):
            self.migrate("stamp", "0001")
        self.assertNotIn("alembic_version", inspect(self.engine).get_table_names())

    def test_public_id_collision(self):
        self.migrate("upgrade", "head")
        with Session(self.engine) as session:
            first = grievance_service.save_grievance(session, COMPLAINT, PREDICTION)
            original = first.grievance_id
            following = grievance_service.generate_grievance_id(session)
            with patch.object(grievance_service, "generate_grievance_id",
                              side_effect=[original, following]) as generate:
                second = grievance_service.save_grievance(session, COMPLAINT, PREDICTION)
                self.assertEqual(generate.call_count, 2)
                self.assertEqual(second.grievance_id, following)
            with patch.object(grievance_service, "generate_grievance_id",
                              return_value=original) as generate:
                with self.assertRaises(DBAPIError) as error:
                    grievance_service.save_grievance(session, COMPLAINT, PREDICTION)
                self.assertEqual(error.exception.orig.args[0], 1062)
                self.assertEqual(generate.call_count, 3)
            self.assertEqual(session.query(Grievance).count(), 2)

    def test_concurrent_submissions(self):
        self.migrate("upgrade", "head")
        ready = Barrier(2, timeout=10)
        generate = grievance_service.generate_grievance_id

        def generate_together(session):
            reference = generate(session)
            if reference.endswith("-0001"):
                ready.wait()  # Both transactions have read the same empty queue.
            return reference

        def submit(index):
            with Session(self.engine) as session:
                return grievance_service.save_grievance(
                    session, f"Fictional case {index}", PREDICTION
                ).grievance_id

        with patch.object(grievance_service, "generate_grievance_id", generate_together):
            with ThreadPoolExecutor(max_workers=2) as workers:
                references = list(workers.map(submit, [1, 2]))
        self.assertEqual(len(set(references)), 2)
        with Session(self.engine) as session:
            self.assertEqual(session.query(Grievance).count(), 2)

    def test_relationships_checks_and_rollback_guard(self):
        self.migrate("upgrade", "head")
        with self.engine.begin() as conn:
            execute = conn.exec_driver_sql
            execute("INSERT INTO grievances (grievance_id, complaint_text, category, department) "
                    "VALUES ('A','Demo A','Query','Test'), ('B','Demo B','Query','Test')")
            execute("UPDATE grievances SET tracking_secret_hash='fixture' WHERE id=1")
        with self.assertRaisesRegex(CommandError, "tracking hashes"):
            self.migrate("downgrade", "0001")
        with self.engine.begin() as conn:
            execute = conn.exec_driver_sql
            execute("UPDATE grievances SET tracking_secret_hash=NULL")
            execute("INSERT INTO roles (name) VALUES ('test')")
            execute("INSERT INTO users (username, password_hash, role_id) VALUES ('demo','fixture',1)")
            execute("INSERT INTO grievance_history (grievance_id,actor_id,new_status) "
                    "VALUES (1,1,'Pending')")
            prediction = ("INSERT INTO model_predictions (grievance_id, suggested_category, "
                          "score, model_version, latency_ms, manual_review_required) VALUES ")
            execute(prediction + "(1,'Query',80.10,'test',3,0)")
            execute("INSERT INTO model_feedback (prediction_id,reviewer_id,corrected_category,reason) "
                    "VALUES (1,1,'Enrolment','demo')")
            self.assertEqual(execute("SELECT verified FROM model_feedback").scalar_one(), 0)
            pair = ("INSERT INTO grievance_duplicates "
                    "(grievance_id,related_id,similarity,model_version) VALUES ")
            execute(pair + "(1,2,0.8,'test')")
            for statement, code in [
                (pair + "(1,2,0.9,'test')", 1062),
                (pair + "(2,1,0.9,'test')", 3819),
                (pair + "(1,1,0.9,'test')", 3819),
                (pair + "(1,3,0.9,'test')", 1452),
                (prediction + "(1,'Query',101,'test',3,0)", 3819),
                ("DELETE FROM grievances WHERE id=1", 1451),
                ("INSERT INTO roles (name) VALUES ('test')", 1062),
                ("INSERT INTO users (username,password_hash,role_id) VALUES ('demo','x',1)", 1062),
            ]:
                with self.subTest(statement=statement), self.assertRaises(DBAPIError) as error:
                    execute(statement)
                self.assertEqual(error.exception.orig.args[0], code)
        with self.assertRaisesRegex(CommandError, "populated"):
            self.migrate("downgrade", "0001")
        self.assertEqual(self.revision(), "0002")
        self.migrate("check")
