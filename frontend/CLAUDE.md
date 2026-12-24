# File Linker Frontend

React 18 SPA for the File Linker service. Handles file upload (with tier limits), viewing, auth (JWT + OAuth), file management, account settings, and Stripe payment upgrade.

## Tech Stack

- **React 18**, **React Router DOM v7**
- **styled-components** — all component styling
- **Vite 5** — build tooling and dev server (`vite.config.js`, ESM: `"type": "module"`)
- **Vitest 2 + @testing-library/react + jsdom** — tests (`test` block in `vite.config.js`, `vitest.setup.js`)
- **ESLint 9 flat config** — `eslint.config.js` (plain JS/JSX, no TypeScript)
- **Docker** — everything runs in a container; there is no host toolchain

## Dev Commands

Driven from the **root** `Makefile` — never run `npm` on the host.

```bash
make up-frontend     # build + start the dev server on http://localhost:13000
make sh-frontend     # shell into the container (falls back to a one-shot container)
make test-frontend   # vitest run, in the container
make lint-frontend   # eslint . + production build, in containers
make e2e             # bring the full stack up for Playwright-MCP-driven E2E
```

`make check` (lint + test for the whole repo, backend included) is the pre-PR gate.

Inside the container the underlying scripts are `npm start` (Vite dev server,
port 3000 → published as 13000), `npm run build`, `npm run test`, `npm run lint`.

## Project Structure

Entry point is `index.html` → `src/main.jsx` (`ReactDOM.createRoot`).

```
src/
├── main.jsx                  # Vite entry — mounts <App /> in StrictMode
├── App.jsx                   # AuthProvider + Toast + router
├── styles.css                # Global styles
├── context/
│   └── AuthContext.jsx       # Global JWT auth state (token, user, login, logout, refresh)
├── services/
│   └── api.js                # Fetch wrapper with auto Authorization header
├── hooks/
│   ├── useMyFiles.js         # "My files" list: paging, fetch lifecycle, optimistic row edits
│   └── useTermsAcceptance.js # Terms checkbox state for upload surfaces (see "Terms of Service")
├── components/
│   ├── Navbar.jsx            # Sticky top nav — auth state, upgrade link, My files, Settings
│   ├── FileUploader.jsx      # Upload via file picker, drag & drop, or clipboard paste
│   ├── FileViewer.jsx        # Render images, video, audio, PDF, text from URL
│   ├── Modal.jsx             # Generic accessible dialog (portal, focus trap, Esc, aria-*)
│   ├── Toast.jsx             # Transient messages, fed by utils/toast
│   ├── Seo.jsx               # Imperative <head> tags (title, description, og:, canonical)
│   ├── SiteFooter.jsx        # Site-wide footer: Terms, Privacy, abuse email (if set)
│   ├── TermsCheckbox.jsx     # Required "I agree" checkbox + TermsNotice one-liner
│   ├── LegalLayout.jsx       # Shell for /terms and /privacy ("Last updated", AbuseContact)
│   ├── ReportFileDialog.jsx  # "Report this file" form (reason, details, optional email)
│   └── files/                # /files page building blocks
│       ├── FileCard.jsx          # One file row: meta, copy link, action buttons
│       ├── Pagination.jsx        # Prev / "Page N of M" / Next; renders nothing on one page
│       ├── ReplaceFileDialog.jsx # Swap the stored bytes, keep the link
│       ├── PasswordDialog.jsx    # Set / change / remove the download password
│       └── DeleteFileDialog.jsx  # Destructive confirm
├── pages/
│   ├── HomePage.jsx          # Upload page with tier info + upgrade banner
│   ├── ViewPage.jsx          # File preview page
│   ├── FilesPage.jsx         # File management (see below)
│   ├── LoginPage.jsx         # Email/password + Google/GitHub OAuth
│   ├── RegisterPage.jsx      # Registration + email verification code
│   ├── AuthCallbackPage.jsx  # Finishes OAuth: exchanges the login cookie for the JWT
│   ├── SettingsPage.jsx      # Account info, change password, cancel subscription
│   ├── UpgradePage.jsx       # Free vs Pro comparison + Stripe checkout
│   ├── TermsPage.jsx         # Terms of Service (starter text, needs lawyer review)
│   ├── PrivacyPage.jsx       # Privacy Policy (starter text, needs lawyer review)
│   └── MarketingPage.jsx     # Static content page renderer (src/data/marketingPages.js)
├── utils/
│   ├── apiError.js           # Response → always-safe message (FastAPI detail shapes)
│   ├── format.js             # formatBytes, formatDate, expiryLabel, fileExtension
│   ├── fileTypes.js          # Upload allowlist + preview kind (mirrors backend FileService)
│   ├── staleChunks.js        # Reload once when a deploy removed a lazy page chunk
│   └── toast.js              # subscribeToToasts / emitToast pub-sub
├── data/
│   ├── marketingPages.js     # Marketing page definitions
│   └── legal.js              # TERMS_VERSION (must match backend core/legal.py), ABUSE_EMAIL
└── __tests__/
    └── toolchain.smoke.test.jsx  # Harness smoke test — owned by the test setup
```

Component tests live next to what they test; only `src/**/*.{test,spec}.{js,jsx}` is collected.

## Auth Flow

1. **Email/password:** form → `POST /auth/login/` or `POST /auth/register/` → receive JWT → `AuthContext.login(token)`
2. **OAuth:** button → redirect to `{API}/auth/google/` → provider → backend callback → redirect to `/auth/callback` with a short-lived HttpOnly cookie → `AuthCallbackPage` trades it for the JWT via `POST /auth/oauth/exchange/`
3. **JWT storage:** `localStorage` key `token`; decoded on load via `atob(token.split('.')[1])`
4. **Auth expiry:** checked on mount — expired tokens are cleared automatically
5. **Refresh:** `AuthContext.refresh()` calls `POST /auth/refresh/` and swaps in the new `access_token`

## User Tiers

The JWT payload includes `is_paid`. The frontend uses this to:
- Show tier limits in `FileUploader` (anonymous `10 MB / 1-day`, registered `10 MB / 10-day`, paid `100 MB / permanent`)
- Enforce the same size ceiling client-side in `ReplaceFileDialog`
- Show "Upgrade" CTA in `Navbar` and `HomePage`
- Gate `FilesPage`, `SettingsPage` and `UpgradePage` (redirect to `/login` if unauthenticated)

## API Service (`src/services/api.js`)

All authenticated requests go through `apiFetch()`, which injects
`Authorization: Bearer <token>` when logged in. A `401` clears the token and
reloads the page — those calls resolve to `undefined`, so callers must handle it.
A non-OK response emits its `error` field as a toast; callers add their own
inline messaging via `readApiError`.

Named exports:

| Export | Endpoint |
|---|---|
| `uploadFile(file, password?, termsVersion?)` | `POST /file/upload/` |
| `listMyFiles(limit?, offset?, { signal }?)` | `GET /file/my/` |
| `replaceFileContent(shortId, file, termsVersion?)` | `PUT /file/{short_id}/content/` |
| `setFilePassword(shortId, password)` | `PUT /file/{short_id}/password/` |
| `removeFilePassword(shortId)` | `DELETE /file/{short_id}/password/` |
| `deleteFile(shortId)` | `DELETE /file/{short_id}/` |
| `reportFile(shortId, { reason, details?, reporter_email? })` | `POST /file/{short_id}/report/` |
| `loginUser(email, password)` | `POST /auth/login/` |
| `registerUser(email, password, termsVersion?)` | `POST /auth/register/` |
| `verifyEmail(email, code)` | `POST /auth/verify-email/` |
| `resendCode(email)` | `POST /auth/resend-code/` |
| `exchangeOAuthLogin()` | `POST /auth/oauth/exchange/` |
| `refreshToken()` | `POST /auth/refresh/` |
| `googleOAuthUrl()` / `githubOAuthUrl()` | `{API}/auth/google/`, `{API}/auth/github/` (URL builders) |
| `getMe()` | `GET /user/me/` |
| `changePassword(old_password, new_password)` | `PUT /user/password/` |
| `createCheckoutSession()` | `POST /payment/checkout/` |
| `cancelSubscription()` | `POST /payment/cancel/` |

The `FileInfo` / `FileListPage` shapes are documented as JSDoc typedefs in the
same file — keep them in sync with the backend schema.

## File Management (`/files`)

`FilesPage` lists the signed-in user's uploads and lets them act on each one. It
is `noindex` and redirects to `/login` when there is no user.

- **List** — `useMyFiles` (page size 20) owns fetching, paging, and in-place row
  edits. Every fetch has its own `AbortController` and a request id, so
  StrictMode double-invokes and fast paging can't write stale state.
- **States** — loading skeleton (`aria-busy`), error card with a retry button,
  empty card with an upload link, and the populated list.
- **Row actions** (`FileCard`) — copy link (with an `execCommand` fallback for
  insecure contexts), open, replace, password, delete.
- **Dialogs** are mounted only while open, so no state (a selected file, a typed
  password) survives a close. Each maps `404` to "file no longer exists" and
  tells the page to drop the stale row and refetch.
- **Delete** refetches rather than splicing, because the list is offset
  paginated; removing the last row of the last page steps back a page.

Endpoints consumed: `GET /file/my/`, `PUT /file/{short_id}/content/`,
`PUT /file/{short_id}/password/`, `DELETE /file/{short_id}/password/`,
`DELETE /file/{short_id}/`.

## Environment Variables

Copy `build/.env.example` to `build/.env`:

| Variable | Description |
|---|---|
| `VITE_API_BASE_URL` | Backend base URL (e.g. `http://localhost:10000`) |
| `VITE_ABUSE_EMAIL` | Optional abuse/copyright contact shown in the footer and legal pages. Empty → the pages point to the in-app Report button; never hard-code a fallback address |

Read in code as `import.meta.env.VITE_API_BASE_URL`. Vite only exposes variables
prefixed `VITE_`, and it inlines them **at build time** — changing it requires a
rebuild, not just a restart.

## Routes

| Path | Component | Description |
|---|---|---|
| `/` | `HomePage` | Upload + tier info |
| `/view/:filename` | `ViewPage` | File preview |
| `/login` | `LoginPage` | Sign in |
| `/register` | `RegisterPage` | Sign up + email verification |
| `/auth/callback` | `AuthCallbackPage` | Finishes OAuth sign-in |
| `/upgrade` | `UpgradePage` | Stripe checkout |
| `/pricing` | `UpgradePage` | Same page, marketing-facing path |
| `/files` | `FilesPage` | Manage uploaded files (auth required) |
| `/settings` | `SettingsPage` | Account settings (auth required) |
| `/terms` | `TermsPage` | Terms of Service (indexable) |
| `/privacy` | `PrivacyPage` | Privacy Policy (indexable) |

## Terms of Service & abuse reports

- `TERMS_VERSION` in `src/data/legal.js` must equal the backend's
  `core/legal.py` (`make check-terms-version`). Bumping it re-prompts everyone.
- Upload and replace send `terms_version`; the backend answers **428** when
  acceptance is missing or stale. `useTermsAcceptance(user)` owns the rule:
  anonymous → checkbox until one successful ticked upload, then
  `localStorage.terms_accepted_version` and only a `TermsNotice` line (the field is
  still sent every time); signed in → `GET /user/me/` once, no checkbox and no field
  when `terms_version` is current. A 428 clears the stored key and forces the
  checkbox back. One checkbox is shared by the file and paste paths.
- Register requires the checkbox and sends `terms_version`; OAuth buttons show a
  notice only (the first upload records acceptance).
- `ViewPage` renders "Report this file" outside `FileViewer`, so it works for
  expired, deleted and password-protected links too.

## Loading speed

Only `HomePage` is in the main bundle. Every other page is a `React.lazy` chunk in
`App.jsx`; keep it that way, `ViewPage` alone pulls in pdf.js. `nginx.conf` gzips text,
caches hashed `/assets/*` for a year and makes `index.html` revalidate.

## CI/CD

GitHub Actions (`.github/workflows/frontend-docker.yml`, at the monorepo root) builds and pushes the Docker image to `ghcr.io` on push to `master`.
