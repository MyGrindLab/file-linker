# File Linker

FastAPI service for uploading , storing, and retrieving files via S3-compatible storage. Supports anonymous and paid user tiers with TTL-based file expiry.

## Architecture

Clean architecture with 4 layers:
- `app/src/api/` — HTTP endpoints (controllers)
- `app/src/domain/` — Business logic (services) and data models (schemas)
- `app/src/infrastructure/` — External dependencies (S3 client, MongoDB, scheduler)
- `app/src/core/` — Cross-cutting concerns (settings, exceptions, JWT security)

**File upload flow:** POST `/file/upload/` → optional auth → body capped by `BodyLimitMiddleware` before it is spooled → validate extension + plan size limit → upload to S3 (8 MB parts) under a random key → store metadata in MongoDB (with TTL) → return shareable link

**Terms of Service:** `TERMS_VERSION` (and `AUDIT_RETENTION_DAYS`) live in `app/src/core/legal.py`
and must equal `frontend/src/data/legal.js` (`make check-terms-version`). Upload and replace need
form field `terms_version == TERMS_VERSION`, or a signed-in account already on it; otherwise 428
(checked before anything is written to storage). Accepting on the form records it on the account.
Register needs `terms_version` in the body (428 otherwise). Bump the version when the Terms change.

**Upload records (`upload_audit`):** every upload/replace writes one, before the file record goes
live, with uploader IP + user agent. `purge_at` = `expires_at` + 90 days; for permanent (Pro)
files it is null until delete/replace sets it to now + 90 days. A TTL index removes them.
Uploader IP/UA and `terms_accepted_ip` must never appear in any response.

**Abuse reports:** `POST /file/{short_id}/report/` works for expired, deleted and password-protected
files (looked up in `files`, then `upload_audit`) and reveals nothing about the file.

**File retrieval flow:** GET `/file/{short_id}/` → checks (active, not expired, password) → stream from S3 in 64 KB chunks. A single `Range` is passed through to S3 and answered with 206.

**Storage is private:** files are only reachable through the API. The storage key is random and can't be derived from `short_id`. "No such file" is a 404; storage being down is a 503.

**TTL cleanup:** APScheduler job runs every `CLEANUP_INTERVAL_HOURS`, finds expired records in MongoDB, deletes the object from S3 and then the record from MongoDB. If S3 fails, the record stays and the next run retries.

## User Tiers

| Tier | Max file size | TTL | Price |
|---|---|---|---|
| Anonymous (no token) | 10 MB | 1 day | Free |
| Registered (not paid) | 10 MB | 10 days | Free |
| Pro | 100 MB | Permanent | $2/month (Stripe subscription) |

## Tech Stack

- **Python 3.13**, **FastAPI**, **Uvicorn** (ASGI)
- **aioboto3** — async S3 client
- **motor** — async MongoDB driver
- **python-jose** — JWT auth
- **passlib[bcrypt]** — password hashing
- **stripe** — payment processing
- **httpx** — OAuth HTTP calls (Google, GitHub)
- **apscheduler** — in-process background job for TTL cleanup
- **pydantic-settings** — config management
- **uv** — package manager
- **Ruff** + **mypy** — linting/type checking
- **Docker** + **Docker Compose** — deployment

## Development

```bash
make startd    # Build and start in detached mode (port 10000)
make logs      # Stream container logs
make down      # Stop containers
make ruff      # Run linter
make mypy      # Run type checker
```

App runs on `http://localhost:10000`. Swagger UI at `/docs`.

## Environment Variables

Copy `build/.env.example` to `build/.env`:

| Variable | Description |
|---|---|
| `APP_NAME` | Application name |
| `DEBUG` | Debug mode (enables CORS allow-all) |
| `DOMAIN` | Domain for generating shareable links and OAuth redirect URIs |
| `STORAGE_PATH` | S3 endpoint URL |
| `STORAGE_USER` | AWS Access Key ID |
| `STORAGE_PASS` | AWS Secret Access Key |
| `STORAGE_BUCKET` | S3 bucket name |
| `MONGODB_URL` | MongoDB connection string (default: `mongodb://mongodb:27017`) |
| `MONGODB_DB` | Database name (default: `file_linker`) |
| `REDIS_HOST` | Redis host (default: `redis`) |
| `REDIS_PORT` | Redis port (default: `6379`) |
| `REDIS_USERNAME` | Redis username (optional) |
| `REDIS_PASSWORD` | Redis password (optional) |
| `JWT_SECRET` | Secret for signing JWTs, 16+ characters |
| `STRIPE_SECRET_KEY` | Stripe secret API key |
| `STRIPE_WEBHOOK_SECRET` | Stripe webhook signing secret |
| `STRIPE_SUCCESS_URL` | Redirect URL after successful payment |
| `STRIPE_CANCEL_URL` | Redirect URL on payment cancel |
| `GOOGLE_CLIENT_ID` | Google OAuth app client ID |
| `GOOGLE_CLIENT_SECRET` | Google OAuth app client secret |
| `GITHUB_CLIENT_ID` | GitHub OAuth app client ID |
| `GITHUB_CLIENT_SECRET` | GitHub OAuth app client secret |
| `FORWARDED_ALLOW_IPS` | Proxies whose `X-Forwarded-For` is trusted (default in the Dockerfile: private networks). Rate limits key on the resulting IP |
| `USER_RATE_LIMIT`, `USER_RATE_INTERVAL_SECONDS` | Requests per signed-in user and endpoint (60 per 60 s) |
| `ATTEMPT_LIMIT`, `ATTEMPT_LIMIT_ALL_IPS`, `ATTEMPT_WINDOW_SECONDS` | Wrong passwords/codes before a lockout (5 per IP, 50 overall, 900 s) |

With `DEBUG` off the app refuses to start unless `JWT_SECRET`, `STORAGE_USER`,
`STORAGE_PASS` and `STRIPE_WEBHOOK_SECRET` are set. `DEBUG` also turns off rate limits.

OAuth redirect URIs are auto-constructed as `{DOMAIN}/api/auth/{provider}/callback/`.

**OAuth sign-in:** the redirect sets a random `state` cookie that the callback checks. The
callback puts the JWT in a 60-second HttpOnly cookie and redirects to `/auth/callback`; the
frontend trades it in at `POST /auth/oauth/exchange/`. The JWT is never in a URL. Accounts are
linked by email only when the provider says the email is verified.

**Emails** use the `Email` type from `schemas/email.py` (validated, trimmed, lower-cased), and
`users.email` has a unique index (`infrastructure/database/indexes.py`).

## Key Files

| File | Role |
|---|---|
| `app/main.py` | App setup, lifespan (DB init, scheduler), CORS, routers |
| `app/src/api/file.py` | Upload, list/manage own files, and download (`GET /file/{short_id}/`) |
| `app/src/api/auth.py` | Register, login, Google/GitHub OAuth |
| `app/src/api/payment.py` | Stripe checkout (`POST /payment/checkout/`) and webhook |
| `app/src/core/legal.py` | `TERMS_VERSION`, audit retention, user-agent helper |
| `app/src/domain/services/report.py` | Abuse reports |
| `app/src/core/security.py` | JWT encode/decode, `get_optional_user` / `get_current_user` deps |
| `app/src/core/body_limit.py` | Rejects oversized request bodies before they reach disk |
| `app/src/core/rate_limit.py` | Request rate limits and wrong-password/code lockouts (Redis) |
| `app/src/domain/services/file.py` | Tier-aware upload (size check, TTL), retrieval |
| `app/src/domain/services/auth.py` | Register, login, OAuth find-or-create user |
| `app/src/domain/services/payment.py` | Stripe session creation, webhook handler |
| `app/src/infrastructure/database/mongo.py` | Motor client init/close/get |
| `app/src/infrastructure/storage/client.py` | Async S3 operations (upload, retrieve, delete) |
| `app/src/infrastructure/scheduler/cleanup.py` | APScheduler TTL cleanup job |

## MongoDB Collections

### `users`
```
{ _id, email, password, oauth_provider, oauth_id, is_paid, stripe_customer_id, created_at,
  terms_version, terms_accepted_at, terms_accepted_ip }   # terms_* absent = never accepted
```

### `files`
```
{
  _id, filename, short_id, original_filename, user_id, size_bytes,
  password_hash, expires_at, uploaded_at,
  is_active, deactivated_at, updated_at
}
```

### `upload_audit`
```
{
  _id, file_id, short_id, user_id, event ("upload"|"replace"), storage_key,
  original_filename, size_bytes, uploader_ip, uploader_user_agent,
  terms_version, terms_accepted_via ("form"|"account"), created_at, purge_at
}
```
Indexes: TTL on `purge_at` (expireAfterSeconds=0; nulls kept), `short_id`, `file_id`.

### `reports`
```
{ _id, short_id, file_id, reason, details, reporter_email, reporter_ip,
  reporter_user_agent, created_at, status ("open") }
```
Index: `short_id`. No TTL yet.

## API Endpoints

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/file/upload/` | Optional | Upload file (tier limits apply; Terms consent or 428) |
| GET | `/file/my/` | Required | List the current user's files (paginated) |
| PUT | `/file/{short_id}/content/` | Required | Replace a file's content (keeps `short_id`) |
| PUT | `/file/{short_id}/password/` | Required | Set/update the file's password |
| DELETE | `/file/{short_id}/password/` | Required | Remove the file's password |
| DELETE | `/file/{short_id}/` | Required | Soft-delete a file (deactivate + remove from storage) |
| POST | `/file/{short_id}/report/` | None | Report a file (5 per 10 min per IP) → 202 |
| GET | `/file/{short_id}/` | None | Download file |
| POST | `/auth/register/` | None | Email/password registration |
| POST | `/auth/verify-email/` | None | Confirm the emailed code → JWT |
| POST | `/auth/resend-code/` | None | Email a new code |
| POST | `/auth/login/` | None | Email/password login → JWT |
| POST | `/auth/oauth/exchange/` | Cookie | Finish OAuth sign-in → JWT |
| GET | `/auth/google/` | None | Redirect to Google OAuth |
| GET | `/auth/google/callback/` | None | Google OAuth callback |
| GET | `/auth/github/` | None | Redirect to GitHub OAuth |
| GET | `/auth/github/callback/` | None | GitHub OAuth callback |
| POST | `/payment/checkout/` | Required | Create Stripe checkout session |
| POST | `/payment/webhook/` | Stripe sig | Stripe webhook (marks user paid) |
| GET | `/health/` | None | Health check |

## Supported File Types

- **Images:** jpg, jpeg, png, gif, webp
- **Videos:** mp4, webm, ogg
- **Documents:** pdf
- **Text:** html, txt, log, csv, json, xml

## CI/CD

GitHub Actions (`.github/workflows/backend-docker.yml`, at the monorepo root) builds and pushes a multi-arch Docker image to `ghcr.io` on push to `master`. Production image uses 4 Uvicorn workers.

## Pre-commit Hooks

Ruff and mypy run automatically on commit. Install with:

```bash
uv run pre-commit install
```
