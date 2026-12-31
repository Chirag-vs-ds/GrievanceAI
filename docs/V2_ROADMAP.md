# GrievanceAI 2.0 roadmap

Day 1 closes with a [measured baseline](../reports/baseline_metrics.json). This independent prototype uses fictional complaints only. Its routing suggestions have no official UIDAI standing.

The table below preserves the Day 1 proposal. The [original Notion planner](https://app.notion.com/p/442786bf7cb881d9b7b3d4a59db4543a) schedules [MySQL schema and Alembic](DAY_02_MYSQL.md) for Day 2 and secure tracking for Day 3.

## What runs today

- Next.js App Router pages provide submission, tracking, admin login and a dashboard. `frontend/next.config.ts` proxies same-origin API requests to FastAPI. `backend/app/main.py` registers routes and exposes a process health check.
- `POST /api/grievances/predict` both classifies and saves a grievance. Model B combines TF-IDF unigrams and bigrams with balanced Logistic Regression across six categories. The service returns three ranked predictions and suggests review below a 50% top score or a 10 percentage point margin. Department mappings are illustrative. Priority uses separate keyword and category rules. Decisions remain with people.
- SQLAlchemy and PyMySQL persist grievances, admin sessions and activity logs in MySQL. Public tracking retrieves a grievance by ID. Admins can filter grievances, change status, inspect paginated activity and view counts by status, category, department and priority. Status updates and their audit entries commit together.
- One administrator signs in with Argon2id verification. Protected requests require a signed HttpOnly cookie and a live database session. Origin checks protect mutations. Logout revokes the session. The local [reset utility](../backend/ADMIN_AUTH.md) rotates the signing secret and requires all workers to restart.

## Priorities and acceptance checks

Address privacy and data integrity first. Run write-based checks only in disposable environments with synthetic fixtures. Paths below are relative to the repository root.

| Day | Priority and current limitation | Proposed outcome and verification | Relevant files |
| --- | --- | --- | --- |
| 2 | P0 · Public tracking returns complaint text for a predictable ID | Design a separate proof of access and a minimal public response. Test missing and incorrect proof, authorized tracking and a transition for existing IDs. | `backend/app/routes/prediction.py`, `backend/app/services/grievance_service.py`, `frontend/src/app/submit/page.tsx`, `frontend/src/app/track/page.tsx` |
| 3 | P0 · Concurrent submissions can read the same latest ID | Make allocation safe under concurrency. Exercise parallel inserts and rollback on disposable MySQL. Verify unique IDs and one row per successful request. | `backend/app/services/grievance_service.py`, `backend/app/database/models.py`, `backend/app/database/connection.py` |
| 4 | P0 · Throttling is process-local and reset coverage is manual | Test rotation with temporary settings, old-cookie rejection and new login. Verify origin checks and secure cookies. Keep a single worker until shared throttling is tested. | `backend/reset_admin.py`, `backend/app/services/admin_auth.py`, `backend/app/routes/admin_auth.py`, `backend/test_admin_auth.py` |
| 5 | P1 · Process health can pass while MySQL is down | Separate readiness from liveness. Test unavailable and restored MySQL, sanitized failures and transaction rollback. Document service diagnostics and schema migration prerequisites. | `backend/app/main.py`, `backend/app/database/connection.py`, `backend/app/database/models.py`, `docs/DEMO_GUIDE.md` |
| 6 | P1 · The dashboard fetches every matching grievance | Add bounded pagination with stable ordering. Verify filters, empty pages and consistent totals after a status change. | `backend/app/routes/prediction.py`, `backend/app/services/analytics_service.py`, `frontend/src/app/admin/page.tsx` |
| 7 | P1 · Development validation influenced model selection | Freeze the evaluation protocol and obtain independent labels before scoring. Check the artifact digest and report per-category errors and review rates only after labels are frozen. Keep Model B unchanged. | `backend/app/services/ml_service.py`, `models/grievance_classifier.joblib`, `docs/PROJECT_LIMITATIONS.md` |
| 8 | P1 · Review thresholds and priority rules are provisional | Review ambiguous synthetic cases with a human. Check visible review flags and routing explanations, including close scores and mixed intents. Verify no automatic approval or assignment. | `backend/app/services/ml_service.py`, `backend/app/services/priority_service.py`, `frontend/src/app/submit/page.tsx`, `frontend/src/app/admin/page.tsx` |
| 9 | P1 · SQLite tests leave browser workflows unverified | Exercise submission, tracking, login, status audit, analytics and logout end to end. Check keyboard navigation, errors and small screens. Remove unused Phone and Mail imports. | `frontend/src/app/page.tsx`, `frontend/src/app/admin/login/page.tsx`, `frontend/src/app/admin/page.tsx`, `docs/DEMO_GUIDE.md` |
| 10 | P2 · Release checks are manual and the test client emits a deprecation warning | Check compatible dependency versions and automate isolated tests, lint and build. Compare against Day 1. Document HTTPS, monitoring, backup, restore and rollback checks before deployment. | `backend/requirements.txt`, `backend/test_admin_auth.py`, `frontend/package.json`, `backend/ADMIN_AUTH.md`, `README.md` |

## Day 1 handoff

The current read-only database probe succeeded. A successful login after the reported reset and a complete browser workflow remain unverified. Independent evaluation still requires reviewed labels. Keep those checks separate from the automated baseline.
