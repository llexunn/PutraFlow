# PutraFlow / StopLess — Dispatcher Authentication Setup (Supabase Auth, JWKS)

This guide explains, step by step, how to set up secure dispatcher sign-in.
It is written for someone who has never used Supabase before.

## How it works (plain English)

1. **Students never sign in.** The student page (`index-v2.html`) works exactly
   as before — check-ins, road reports, bookings and the occupancy view need no
   account.
2. **Dispatchers sign in** on the driver page (`driver-v2.html`) with an email
   and password. The password goes directly to Supabase (a hosted
   authentication service) over HTTPS — your Python server never sees the
   password, and it is never stored in this app's code or on the device
   beyond a temporary session token.
3. Supabase returns a **JWT** (a signed, short-lived access token). With
   asymmetric signing keys (Supabase's current default), that token is signed
   with a private key held by Supabase and can be checked by anyone using the
   matching **public** key, which Supabase publishes at
   `https://YOUR_PROJECT.supabase.co/auth/v1/jwks`.
4. **Your Python backend verifies every dispatcher request itself**: it fetches
   those public keys (and refreshes them hourly), checks the signature, the
   issuer, the expiry time, and that the account carries the `dispatcher`
   role. A stolen, expired, tampered, wrong-project or role-less token is
   refused with HTTP 401 — the frontend is never trusted.
5. **No secret key is needed on the server.** Because verification uses only
   *public* keys, the legacy symmetric `SUPABASE_JWT_SECRET` is NOT required.
   There is nothing secret on this server to leak.

## What you need

- A Supabase project (free tier is fine) with **asymmetric JWT signing keys** —
  this is the default for all new projects. Check under
  **Project Settings → API Keys → JWT Settings**: signing algorithm should be
  ES256/RS256 (asymmetric), not a shared secret.
- Your two configuration values (Step 5 below).

## Step 1 — Create a Supabase project

1. Go to <https://supabase.com>, create an account, click **New project**,
   give it a name (e.g. `putraflow`), pick a nearby region, set a database
   password (not needed again for this feature).
2. Wait ~1 minute for provisioning.

## Step 2 — Allow email/password sign-in

1. Choose **Authentication → Sign In / Providers**.
2. Make sure **Email** is enabled (it is by default). You may disable
   **Confirm email** for a campus demo so dispatchers can sign in immediately;
   keep it enabled in production.

## Step 3 — Create a dispatcher account

1. Go to **Authentication → Users → Add user → Create new user**.
2. Enter the dispatcher's email and a strong password, tick **Auto Confirm
   User**, and click **Create user**.

## Step 4 — Give the account the `dispatcher` role

The role must live in the user's **app_metadata**, which only server-side
administrators can change — a signed-in user cannot edit their own role.

**Option A (Dashboard, easiest):**

1. Go to **Authentication → Users**, click your new user, and edit the raw
   JSON so that `app_metadata` contains:

   ```json
   "app_metadata": { "role": "dispatcher" }
   ```

2. Save.

**Option B (SQL Editor):**

Run in **SQL Editor → New query** (replace the email):

```sql
update auth.users
set raw_app_meta_data = coalesce(raw_app_meta_data, '{}'::jsonb) || '{"role": "dispatcher"}'::jsonb
where email = 'dispatcher@upm.example';
```

Repeat Steps 3–4 for each dispatcher.

## Step 5 — Collect the two configuration values

In **Project Settings → API Keys**:

| Environment variable | Where to find it | Secret? |
|---|---|---|
| `SUPABASE_URL` | **Project URL**, e.g. `https://abcd1234.supabase.co` | No — public project identifier |
| `SUPABASE_PUBLISHABLE_KEY` | **Publishable key** (`sb_publishable_...`) | No — public client key; Supabase enforces real permissions server-side |

These are the only values required. The JWT secret and service-role key are
NOT needed for this setup and should never be placed in any HTML/JS file.

## Step 6 — Set the environment variables and start the server

**Windows (PowerShell):**

```powershell
$env:SUPABASE_URL = "https://abcd1234.supabase.co"
$env:SUPABASE_PUBLISHABLE_KEY = "sb_publishable_..."
py server.py
```

**Windows (Command Prompt):**

```bat
set SUPABASE_URL=https://abcd1234.supabase.co
set SUPABASE_PUBLISHABLE_KEY=sb_publishable_...
py server.py
```

**Linux / macOS:**

```bash
export SUPABASE_URL=https://abcd1234.supabase.co
export SUPABASE_PUBLISHABLE_KEY=sb_publishable_...
python3 server.py
```

The startup banner prints `Dispatcher auth: Supabase Auth (JWKS/asymmetric key
verification active).` when the values are read correctly, or a warning if
they are missing. If auth is not configured, the server still runs — students
are unaffected — but every dispatcher action is refused (fail-closed).

No extra Python packages are needed: ES256 signature verification is
implemented with Python's standard library, so it also works where
third-party crypto packages are blocked by policy.

## Step 7 — Sign in and test (simple way)

1. Open `http://localhost:8000/driver-v2.html`.
2. In **Dispatcher sign-in**, enter the dispatcher email/password and click
   **Sign in**. The badge changes to **Dispatcher** and Accept/Decline
   bookings, Mark cleared and the occupancy ±/Reset buttons now work.
3. Open `http://localhost:8000/index-v2.html` in another (or the same)
   browser — everything on the student page works with no account.

**Quick API test** (PowerShell, after signing in once in the browser — the
browser holds the token, so the simplest test is just clicking the buttons;
for a command-line test):

```powershell
# 1. Ask Supabase for a token (fill in your values):
$r = Invoke-RestMethod -Method Post -Uri "https://YOUR_PROJECT.supabase.co/auth/v1/token?grant_type=password" `
  -Headers @{ apikey = "sb_publishable_..." } `
  -Body (@{ email = "dispatcher@upm.example"; password = "YOUR_PASSWORD" } | ConvertTo-Json)
$token = $r.access_token

# 2. Authorized request -> should return the occupancy snapshot:
Invoke-RestMethod -Method Post -Uri "http://localhost:8000/api/occupancy" `
  -Headers @{ Authorization = "Bearer $token" } `
  -Body (@{ passengers = 1 } | ConvertTo-Json)

# 3. Unauthorized (no token) -> should fail with 401:
Invoke-RestMethod -Method Post -Uri "http://localhost:8000/api/occupancy" `
  -Body (@{ passengers = 1 } | ConvertTo-Json)
```

## Environment variables summary

| Variable | Required | Purpose |
|---|---|---|
| `SUPABASE_URL` | Yes | Supabase project URL (public) |
| `SUPABASE_PUBLISHABLE_KEY` | Yes | Public publishable key, used by the login form only |
| `STOPLESS_PORT` | No | Server port (default 8000) |
| `SUPABASE_AUTH_BASE_URL` | No | Testing override for the JWKS endpoint location; leave unset in production |

## Protected endpoints (all verified in Python on every request)

| Endpoint | Method | Who |
|---|---|---|
| `POST /api/occupancy` | adjust occupancy | dispatcher |
| `PATCH /api/hazards/<id>` | clear road report | dispatcher |
| `PATCH /api/bookings/<id>` | accept/decline booking | dispatcher |
| `POST /api/route-status` | update route position | dispatcher |
| `GET /api/auth/session` | check own session | anyone (validates token) |
| `GET /api/config` | project URL + publishable key | anyone (public values only) |

Everything else — queue check-in/checkout, student occupancy ±1, hazard
reports, new bookings, and all read-only views — needs no account.

## Security notes and limits

- Passwords never touch this server; they go browser → Supabase over HTTPS.
- No secret keys exist anywhere in this app: verification uses Supabase's
  **public** JWKS keys. The publishable key in the frontend is an identifier,
  not a credential.
- Every token is checked for signature (against the fetched JWKS), issuer
  (must be your project's auth endpoint), expiry, and the `dispatcher` role in
  `app_metadata` (server-managed — users cannot self-assign it). Verified
  tokens are cached in memory for up to 5 minutes; JWKS keys are refreshed
  hourly and immediately on an unknown `kid` (key rotation).
- This is still a LAN/campus prototype: run it behind HTTPS for true public
  deployment (e.g. a reverse proxy), and keep Supabase email confirmation +
  strong passwords enabled in production.
