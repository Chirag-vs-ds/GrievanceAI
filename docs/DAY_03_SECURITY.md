# Day 3 security report

**31 December 2026 | feature/grievanceai-v2 | starting commit fb7f630**

The staff API now checks the signed session, active MySQL user and role on every protected request. Public tracking requires a separate secret. The implementation passed isolated MySQL tests, the frontend production build and the Chromium workflow below. The configured application database was not migrated or provisioned.

## Permission matrix

| Operation | Public | Super Admin | Department Officer | Analyst |
| --- | --- | --- | --- | --- |
| Submit a fictional grievance | Yes | Public flow | Public flow | Public flow |
| POST /api/grievances/track | ID and secret | Same | Same | Same |
| GET /api/admin/me and POST /api/admin/logout | No | Own session | Own session | Own session |
| GET /api/grievances/ and GET /api/grievances/{id} | No | All | Own department | No |
| PATCH /api/grievances/{id}/status | No | All | Own department | No |
| GET /api/admin/analytics/summary | No | All aggregates | Own department aggregates | All aggregates |
| GET /api/admin/activity-logs | No | Yes | No | No |

Staff sign-in requires a trusted Origin and credentials. Public routes are independent of staff login. An Analyst cannot use a staff cookie to retrieve a record. The public tracking route requires receipt proof even with a staff cookie.

## Authentication and authorization

- Existing V2 users and roles are authoritative. Password verification uses Argon2id. Unknown, inactive, invalid-role and unscoped officer accounts receive the same login failure as a wrong password. A dummy Argon2 verification runs when no eligible account is found. Login and session responses omit password hashes and JWTs.
- JWTs use HS256, an explicit issuer and audience, expiry, issue time, user ID and a random session identifier. The host-only cookie is HttpOnly, SameSite=Lax and scoped to /api. Secure defaults on. Lifetime is 30 minutes. Trusted origins are required for login, logout and staff mutations.
- The existing admin_sessions table stores a digest bound to the session identifier, account ID, username, password hash, role and department. Each request rechecks the signature, live database expiry and account scope. Password resets invalidate earlier sessions for that account. Logout removes only the current session and commits before best-effort audit logging. Old V1 sessions cannot provide V2 access.
- Missing or invalid sessions return 401. Forbidden roles receive 403. A case outside an officer's department returns the same 404 as an unknown reference. SQL filters include an exact binary department comparison because the existing MySQL collation ignores case and accents. Analytics uses scoped SQL grouping. Staff cannot supply their own effective role or department.
- Status updates lock the authorized row and commit the status, activity log and actor-linked grievance_history entry together. Login successes, failed credential checks and logout remain audited. Provisioning and resets log the affected username. Access to the local operator terminal must be restricted.
- The dashboard checks /me on entry, focus and every 30 seconds. A changed identity or scope remounts the workspace. Analysts do not request case lists. Only Super Admins can load activity logs. FastAPI enforces each permission separately.

The access checks and generic error design follow [OWASP authorization guidance](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html) and [OWASP authentication guidance](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html).

## Citizen tracking and legacy transition

1. POST /api/grievances/predict generates 32 random bytes via secrets.token_urlsafe(32) for each new grievance. The database receives only the SHA-256 digest in tracking_secret_hash in the same insert as the grievance. Model B and its outputs are unchanged.
2. The response includes grievance_id and tracking_secret once. The receipt masks the secret by default, permits explicit reveal or copy and has a clear action. Save both details privately. The app does not persist them in browser storage. Copying uses the operating system clipboard, which may retain history.
3. POST /api/grievances/track accepts those two fields as JSON. No URL parameters or staff cookie are necessary. The API compares digests with compare_digest and returns only the reference, current status, created_at and updated_at. Private complaint text, routing and scores are excluded. GET by ID now requires a case management role.
4. Missing fields receive a generic 422. Unknown IDs, wrong secrets and legacy NULL hashes share a generic 404. Older cases stay available to authorized staff within their scope. There is no automatic backfill, ID-only fallback, or public recovery endpoint. Lost secrets and legacy receipts require a trusted manual process with independent ownership verification before disclosing anything. This prototype has no automated identity verification.
5. API responses use Cache-Control no-store. Validation errors omit input, database failures return a generic 503 and SQLAlchemy parameter display is disabled. Keep request and response body capture, cookies and authorization headers out of proxies, tracing tools and logs.

## Rate limits

Sliding 60-second windows use the request client address and a bounded process-wide ceiling. Every accepted attempt counts towards the limit, including successful requests. Excess requests return 429 with Retry-After 60.

| Endpoint | Per client | Per process |
| --- | ---: | ---: |
| Login | 10 | 60 |
| Submission | 10 | 120 |
| Tracking | 20 | 240 |

Use one worker for this prototype. Restarting resets the counters. Shared networks or reverse proxies may group clients. Configure trusted forwarding at the network boundary, strip untrusted forwarding headers and add shared limits before multi-worker deployment.

## Migration and rollout

Day 3 requires Alembic **0002** from the [Day 2 guide](DAY_02_MYSQL.md). No additional migration is required. Startup never migrates the database. Do not run the new release against V1. Missing V2 tables or columns can produce 503 responses.

- Before changing the application database, obtain explicit approval and verify a protected full backup by restoring it separately. Follow the Day 2 V1 schema check, stamp and upgrade procedure on a restored copy first. A masked rehearsal is insufficient as a recovery backup.
- Only on an approved migrated target, follow [staff setup](../backend/ADMIN_AUTH.md) to create accounts and check trusted origins, signing settings and HTTPS. No accounts or permissions are seeded by an HTTP request. Legacy ADMIN_USERNAME and ADMIN_PASSWORD_HASH entries grant no access. Keep existing records and require staff to sign in again.
- Keep writers stopped during cutover. Exercise positive and negative flows on the restored target. If rollout fails, isolate traffic and recover with a reviewed fix or verified backup. Avoid exposing the V1 ID-only tracking endpoint. Day 2 downgrade refuses populated V2 structures and tracking hashes.

## Verification

Run from the project root on a dedicated local MySQL test server with CREATE DATABASE and DROP DATABASE permissions. Each test creates a new UUID-named database. Cleanup targets only the database created by that test. API dependencies are overridden to use those isolated sessions. No credentials are needed in commands.

```powershell
.\venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements.txt
$env:RUN_MYSQL_MIGRATIONS = '1'
try {
    python -m unittest backend.test_migrations backend.test_admin_auth backend.test_security -v
} finally {
    Remove-Item Env:RUN_MYSQL_MIGRATIONS
}
Set-Location frontend
npm.cmd run lint
npm.cmd run build
```

| Check | Observed result |
| --- | --- |
| Day 2 migration tests | 6 passed, including rollback, V1 adoption, constraints and concurrent references |
| Existing auth regression suite | 10 passed on migrated MySQL with V2 accounts and the revised tracking contract |
| Day 3 security suite | 8 passed on migrated MySQL |
| Combined run | 24 passed in 43.637 seconds, no failures or skips |
| Alembic metadata comparisons | Both reported no new upgrade operations |
| pip check | No broken requirements |
| ESLint | Passed without warnings |
| Next.js 16.4.6 production build | TypeScript passed and 8/8 static pages generated |

The tests cover unauthenticated requests, invalid signatures and expired JWTs, server-side expiry, logout replay, CSRF origins, inactive users, missing officer scope, unknown roles, cross-department reads and updates, scoped counts, aggregate-only Analysts, legacy and invalid tracking, digest storage, sanitized failures, throttling, audit rollback, account provisioning and reset. Staff CLI tests supply synthetic prompts and mock signing-key creation. The existing simulated audit failure emitted expected warnings. Starlette warned about deprecated httpx usage. The first build could not fetch Google Fonts inside the sandbox. The retry with font access passed.

## Browser end-to-end verification

**31 December 2026 · Passed** in headless Chromium 159.0.8154.6 with Playwright Core 1.65.1. This was a separate browser run in addition to the 24 backend tests above.

The existing listener on port 8000 stayed running. A temporary copy of the Next.js production build on loopback port 63786 forwarded API requests to an isolated FastAPI server on port 63785. Only the copy's API destinations changed. The test used a fresh MySQL schema migrated to 0002, three synthetic staff accounts, a legacy case in another department and a new case submitted through the UI. The test process blocked connections through the application database engine. Each staff sign-in used a fresh browser context.

| Browser workflow | Observed result |
| --- | --- |
| Citizen submission and receipt | Submission returned 200. The visible ID matched the receipt. The 43-character secret started masked. Show, Hide and Copy worked with a private in-memory clipboard. Local and session storage were empty. |
| Private tracking | Anonymous ID-only GET returned 401. A wrong secret and a legacy case without a hash both returned 404 with the same message. Valid POST returned only the ID, status and two dates. The form cleared the secret. The citizen saw Pending and later Resolved. |
| Super Admin | Saw both cases and changed the submitted case from Pending to In Progress. |
| Department Officer | Saw one case and one department in the summary. A department query parameter could not expand the list. Direct reads and updates for the other case returned 404. Audit access returned 403. The officer changed the permitted case to Resolved. |
| Analyst | Saw totals for both cases, including one resolved. No case list or audit request ran automatically. Management and audit controls were absent. Direct list, detail, update and audit requests returned 403. |
| Audit trail | A second Super Admin sign-in showed staff login and logout entries. Filtering by STATUS_UPDATE showed exactly two changes in newest-first order with the correct actors, reference and previous and new statuses. |
| Sessions and logout | All four logins delivered expiring HttpOnly, SameSite=Lax cookies scoped to /api. Each logout cleared the cookie. The session endpoint returned 401 and revisiting /admin redirected to login. |

MySQL checks confirmed two history rows, two status audit rows, four login/logout pairs, zero remaining sessions, a 64-character tracking digest and an unchanged Pending status for the legacy case. No tracking secret appeared in request URLs and the final run had no uncaught page errors. The disposable schema was removed and cleanup verified.

Earlier test attempts timed out during startup, sign-in synchronization and audit selection. The final run waited for the initial session check and selected visible audit rows instead of a hidden filter option. No application defect was confirmed. No application code changes were needed.

## Remaining limits

- Browser coverage used Chromium over loopback HTTP. The clipboard was isolated to keep secrets off the system clipboard. Native clipboard permissions, other browsers and production HTTPS cookie delivery remain unverified.
- Small aggregate groups are visible to Analysts. There is no statistical disclosure control. Use fictional data only. The department field is the existing illustrative routing label. There is no separate assignment workflow.
- Disabling a user immediately denies requests. Expired sessions remain stored until an operator retention policy is implemented. Before restoring a disabled account or reverting scope within a session lifetime, reset the password to invalidate previous bindings. There is no session management console.
- The local CLI trusts the operator. Its audit rows identify the affected account, not a separately authenticated operator. Login/logout audit writes are best effort. HTTPS, protected configuration, backup policy, shared throttling and operational monitoring remain deployment work.
- No duplicate detection, training, automated assignment or Day 4 work was added.
