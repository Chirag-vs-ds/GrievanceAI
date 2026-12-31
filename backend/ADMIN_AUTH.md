# Staff authentication setup

Use a trusted local terminal. The [Day 3 security report](../docs/DAY_03_SECURITY.md) covers roles, tests, tracking, rollout and limitations. The [Day 2 migration guide](../docs/DAY_02_MYSQL.md) describes the required revision 0002.

## Before setup

- Select the intended, already migrated MySQL target with the root .env settings. Verify the database separately before provisioning. The CLI writes user, role and audit records and never runs migrations. Use a disposable test target first. Changes to the existing application database require explicit approval and verified recovery.
- Use an operator-only backend/.env or injected environment variables. ADMIN_JWT_SECRET must contain a strong randomly generated signing key of at least 43 characters. The local CLI generates a key when missing and leaves existing keys intact. Restrict access to both .env files and never commit them.
- ADMIN_ALLOWED_ORIGINS takes exact comma-separated frontend origins. Local defaults allow http://localhost:3000 and http://127.0.0.1:3000. ADMIN_COOKIE_SECURE defaults to true. Set it to false only for a local HTTP demo. Use HTTPS and Secure cookies for deployment. Restart workers after changing signing or origin settings.
- V1 ADMIN_USERNAME and ADMIN_PASSWORD_HASH no longer authorize requests. Provision a V2 account before access. There is no automatic administrator fallback.

## Create an account

Run from the repository root after installing backend/requirements.txt.

```powershell
.\venv\Scripts\python.exe -m backend.provision_admin
```

Enter a unique fictional username, one exact role and a new unique password of 15-1024 characters twice at hidden prompts. The CLI creates missing roles as needed and refuses to overwrite an account. The supported names are **Super Admin**, **Department Officer** and **Analyst**. For officers enter the exact department label from backend/app/services/ml_service.py. Check spelling and case because only exact matches grant access.

Open /admin/login via Next.js. Login and staff mutations require a trusted Origin header. The frontend proxies /api to FastAPI. The 30-minute HttpOnly cookie is the only client-side staff session credential. Use one backend worker until a shared limiter is available.

## Reset one account

```powershell
.\venv\Scripts\python.exe -m backend.reset_admin
```

Enter the existing username and new password twice. This replaces the account's Argon2id hash, invalidating its old session bindings. Other users and the shared signing key remain unchanged. To invalidate every staff cookie, separately rotate the signing key in protected configuration and restart all workers.
