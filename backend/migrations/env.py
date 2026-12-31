"""Online-only migrations with explicit MySQL target selection."""
from alembic import command, context
from alembic.util import CommandError
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool

from backend.app.database.connection import DATABASE_URL
from backend.app.database.models import Base


def run(connection):
    if connection.dialect.is_mariadb or connection.dialect.server_version_info < (8, 0, 16):
        raise CommandError("MySQL 8.0.16+ is required for enforced CHECK constraints.")
    schema, charset, collation, fk = connection.exec_driver_sql(
        "SELECT DATABASE(), @@character_set_database, @@collation_database, "
        "@@foreign_key_checks"
    ).one()
    if schema.lower() != target.lower() or not fk:
        raise CommandError("Check the target database and constraint enforcement.")
    if (charset, collation) != ("utf8mb4", "utf8mb4_unicode_ci"):
        raise CommandError("Expected utf8mb4 with utf8mb4_unicode_ci.")

    # Configure outside a transaction so Alembic owns the version row commit.
    connection.commit()
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    current = context.get_context().get_current_revision()
    options = context.config.cmd_opts
    if not getattr(options, "cmd", None):
        raise CommandError("Use the Alembic CLI so the requested operation can be verified.")
    action = options.cmd[0]
    baseline = context.script.get_revision("0001").module
    if action is command.downgrade and options.revision != "0001":
        raise CommandError("Only downgrade 0001 is supported for this release.")
    if action is command.stamp:
        if current or options.purge or options.revisions != ["0001"]:
            raise CommandError("Only stamp 0001 on a verified, unversioned V1 schema.")
        baseline.verify_v1(connection)
    elif action is not command.current:
        if current is None:
            inspector = inspect(connection)
            if inspector.get_table_names() or inspector.get_view_names():
                raise CommandError("Database is not empty. Verify V1 and stamp 0001 first.")
        elif current == "0001" and action is command.upgrade:
            baseline.verify_v1(connection)

    # Finish the read-only preflight before Alembic manages its transactions.
    connection.commit()
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    raise CommandError("Offline SQL cannot verify the target schema.")
target = context.get_x_argument(as_dictionary=True).get("database")
if not target:
    raise CommandError("Explicitly select the target with -x database=NAME.")
engine = create_engine(DATABASE_URL.set(database=target), poolclass=NullPool, hide_parameters=True)
try:
    with engine.connect() as connection:
        run(connection)
except OperationalError as exc:
    raise CommandError(f"MySQL operation failed (code {exc.orig.args[0]}).") from None
finally:
    engine.dispose()
