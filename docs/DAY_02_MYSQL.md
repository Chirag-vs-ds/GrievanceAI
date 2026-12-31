# Day 2 completion report and MySQL migration guide

**31 December 2026 | feature/grievanceai-v2 | starting commit b6631c5**

[Day 2 checklist](https://app.notion.com/p/442786bf7cb881d9b7b3d4a59db4543a) and [technical blueprint](https://app.notion.com/p/442786bf7cb88192be12f0e65855a435)

## Result

Day 2 ka schema aur migrations isolated MySQL par verify ho gaye hain. Existing database par stamp ya migration nahi chalaya. Live rollout se pehle full backup aur restore verify karna baaki hai.

The planner status already said Done, but its checklist and work log were empty. The starting branch had V1 only, with no Alembic dependency, revision files or V2 models. The Day 1 roadmap proposed a different order. This implementation follows the original planner.

## Audit and design

The configured MySQL 8.0.42 database had three InnoDB tables, no Alembic version table, utf8mb4 with utf8mb4_unicode_ci and foreign key checks enabled. The client used utf8mb4. The application uses SQLAlchemy QueuePool with pre-ping. The migration CLI uses NullPool and the existing URL.create configuration from the root .env via backend/app/database/connection.py. It requires an explicit database selection. No credentials belong in the ini, shell history or reports.

| Revision | Changes |
| --- | --- |
| 0001 | Frozen V1 DDL for grievances, activity_logs and admin_sessions. Preserves timestamp nullability, defaults, automatic updated_at changes and the public reference unique key. No source data or next ID values. |
| 0002 | Six new InnoDB tables, a nullable tracking_secret_hash and three grievance indexes. No V1 rows rewritten, account seeds, invented history or automatic decisions. |

The ORM now uses TIMESTAMP for V1 timestamps. AdminSession moved from the auth service to the shared model module and remains importable through that service. The baseline DDL owns MySQL's ON UPDATE clause. The tracking hash is deferred and defaults to NULL so today's submission and tracking queries can run before migration.

| V2 table | Purpose and integrity |
| --- | --- |
| roles, users | Unique role names and usernames. One role per user, optional department, password hash and inactive default. |
| model_predictions | Each prediction references grievances.id. Stores category, 0-100 score in the existing API scale, version, nonnegative latency in ms, manual review flag and time. Scores are uncalibrated. |
| model_feedback | Links a reviewer and a prediction. The prediction identifies the grievance. Stores the correction, reason and timestamp separately from the original suggestion. Verification defaults to false. |
| grievance_history | References a grievance and actor. Keeps previous and new status, reason and time separately from legacy activity logs. |
| grievance_duplicates | Unique ordered pair of internal IDs with smaller ID first. Rejects self-links and reversed pairs. Cosine similarity ranges from -1 to 1. Stores model version, pending/confirmed/rejected decision, optional reviewer and review time. |

InnoDB indexes foreign keys and rejects deletion of referenced parents. The existing unique reference supports tracking. A bounded retry in grievance_service rolls back a MySQL duplicate-reference failure and recomputes the ID, up to three attempts total. Other integrity failures propagate. Status and department/status indexes support global and department queues. The created_at index supports date ranges. History and prediction indexes start with grievance_id for time-ordered case lookups. Query performance at scale remains unmeasured.

## Reproduce the checks

Run PowerShell from the repository root. Use a local MySQL 8.0.16+ test server with permission to create and drop isolated databases. Configure DB_HOST, DB_PORT, DB_USER, DB_PASSWORD and DB_NAME through the existing environment loader. Keep .env private. The backend regression suite also needs a compatible TestClient HTTP dependency (httpx in the tested venv).

```powershell
.\venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt
python -m alembic -c backend/alembic.ini history
$env:RUN_MYSQL_MIGRATIONS = '1'
try {
    python -m unittest backend.test_migrations backend.test_admin_auth -v
} finally {
    Remove-Item Env:RUN_MYSQL_MIGRATIONS
}
```

The six migration tests create unique grievanceai_test_ databases and clean up only databases they created. Without the flag they skip. The ten existing regression tests use isolated SQLite. Avoid broad discovery of local database diagnostics.

## Migration commands

Run one path at a time and stop on any failure. These examples use a separate local database. Create a new empty database for the fresh path only, for example in Workbench.

```sql
CREATE DATABASE grievanceai_day2_demo CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

```powershell
$target = 'grievanceai_day2_demo'
python -m alembic -c backend/alembic.ini -x "database=$target" upgrade head
python -m alembic -c backend/alembic.ini -x "database=$target" current
python -m alembic -c backend/alembic.ini -x "database=$target" check
```

For **existing V1 adoption**, stop writers, make a protected full schema and data backup outside Git and verify restoration into a separate database. Confirm the target, compare table definitions, defaults, keys, row counts and any custom triggers or routines. Use the restored database first. Do not provision admin_sessions separately on a fresh Alembic install.

```powershell
$target = 'grievanceai_v1_restored'
python -m alembic -c backend/alembic.ini -x "database=$target" current
python -m alembic -c backend/alembic.ini -x "database=$target" stamp 0001
python -m alembic -c backend/alembic.ini -x "database=$target" upgrade head
python -m alembic -c backend/alembic.ini -x "database=$target" current
python -m alembic -c backend/alembic.ini -x "database=$target" check
```

Stamping records the baseline without replaying CREATE TABLE. Only an unversioned V1 match can be stamped. The check compares SHOW CREATE TABLE, ignoring the changing auto-increment counter and equivalent explicit utf8mb4 spelling. Extra tables, views or changed defaults prevent adoption. Investigate differences instead of forcing a stamp. An already versioned 0001 database only needs upgrade. Expected head is 0002. Verify legacy rows and application reads after upgrade.

For **rollback** stop all writers first. Only an unused V2 schema can be downgraded. The guard checks for populated V2 tables and tracking hashes before removing any V2 structures.

```powershell
python -m alembic -c backend/alembic.ini -x "database=$target" downgrade 0001
python -m alembic -c backend/alembic.ini -x "database=$target" current
```

0001 is the rollback floor. MySQL DDL can commit individual changes. After an interrupted migration, keep writes stopped, inspect the actual schema and revision, and recover on a separate restored copy or prepare a reviewed repair migration. Preserve any newer V2 data before recovery. Never force a version marker to hide partial DDL. Offline SQL is disabled because the safety checks require a connection.

## Evidence and limits

Final run with Python 3.10.0, SQLAlchemy 2.0.57 and Alembic 1.20.1 passed **16/16 tests in 13.539 seconds**. Both Alembic checks detected no new upgrade operations. pip check found no broken requirements.

- MySQL passed fresh install, repeat upgrade, rollback and re-upgrade, V1 stamp and row preservation, changed-default rejection, Hindi and emoji round-trip, key and range enforcement, rollback refusal with V2 data, bounded duplicate handling and two concurrent submissions racing for one reference.
- A separate rehearsal restored the existing table definitions and an in-memory masked snapshot into a disposable database. All projected fields matched before upgrade, at 0002 and after rollback to 0001. The source still had 27 grievances, 45 activity logs and 0 sessions. No unmasked data backup was retained. This rehearsal does not replace a full recovery backup.
- The existing suite passed with the Starlette/httpx deprecation warning and expected logs from the simulated audit failure. The Model B artifact digest matched the Day 1 baseline.
- No migration or stamp ran on the configured application database. No authentication, frontend or model changes were introduced beyond relocating the existing session mapping. Role enforcement, tracking proof, legacy access policy and writes to V2 workflow tables remain future work. Day 3 starts with RBAC and secure tracking.
