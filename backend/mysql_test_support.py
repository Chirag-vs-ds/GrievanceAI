"""Shared disposable MySQL fixture. Use only in explicitly enabled tests."""
from pathlib import Path
from uuid import uuid4

from alembic.config import CommandLine, Config
from sqlalchemy import create_engine

from backend.app.database.connection import DATABASE_URL

CONFIG = str(Path(__file__).with_name("alembic.ini"))


class DisposableMySQL:
    def create_database(self):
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
        self.engine = create_engine(DATABASE_URL.set(database=self.name), hide_parameters=True)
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
