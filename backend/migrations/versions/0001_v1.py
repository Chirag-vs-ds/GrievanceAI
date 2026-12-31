"""Reproduce the audited V1 MySQL DDL on an empty database only."""
import re

from alembic import op
from alembic.util import CommandError
import sqlalchemy as sa

revision = "0001"
down_revision = None

# Freeze SHOW CREATE TABLE including collations, NULLs and ON UPDATE.
# Never copy rows or the source's next auto-increment counters.
TABLES = {
    "grievances": """CREATE TABLE `grievances` (
  `id` int NOT NULL AUTO_INCREMENT,
  `grievance_id` varchar(30) COLLATE utf8mb4_unicode_ci NOT NULL,
  `complaint_text` text COLLATE utf8mb4_unicode_ci NOT NULL,
  `category` varchar(100) COLLATE utf8mb4_unicode_ci NOT NULL,
  `department` varchar(150) COLLATE utf8mb4_unicode_ci NOT NULL,
  `priority` varchar(20) COLLATE utf8mb4_unicode_ci DEFAULT 'Medium',
  `status` varchar(30) COLLATE utf8mb4_unicode_ci DEFAULT 'Pending',
  `created_at` timestamp NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at` timestamp NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `grievance_id` (`grievance_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
    "activity_logs": """CREATE TABLE `activity_logs` (
  `id` int NOT NULL AUTO_INCREMENT,
  `admin_username` varchar(100) COLLATE utf8mb4_unicode_ci NOT NULL,
  `action_type` varchar(50) COLLATE utf8mb4_unicode_ci NOT NULL,
  `grievance_id` varchar(30) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `previous_status` varchar(30) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `new_status` varchar(30) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `created_at` timestamp NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
    "admin_sessions": """CREATE TABLE `admin_sessions` (
  `id` varchar(64) COLLATE utf8mb4_unicode_ci NOT NULL,
  `expires_at` bigint NOT NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
}


def verify_v1(connection):
    inspector = sa.inspect(connection)
    names = set(inspector.get_table_names()) - {"alembic_version"}
    if names != set(TABLES) or inspector.get_view_names():
        raise CommandError("Expected only the three V1 tables.")
    for name, expected in TABLES.items():
        actual = connection.exec_driver_sql(f"SHOW CREATE TABLE {name}").one()[1]
        # MySQL can spell out the inherited charset after restoring this DDL.
        actual = actual.replace(
            " CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci", " COLLATE utf8mb4_unicode_ci"
        )
        if re.sub(r" AUTO_INCREMENT=[0-9]+", "", actual) != expected:
            raise CommandError(f"V1 schema mismatch in {name}. Review before migration.")


def upgrade():
    for ddl in TABLES.values():
        op.execute(ddl)


def downgrade():
    raise CommandError("V1 is the rollback floor. Existing tables must be preserved.")
