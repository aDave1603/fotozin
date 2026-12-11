# FotoZin

FotoZin is a multi-tenant photography platform. This initial foundation includes
the React/Vite frontend, Django REST API, JWT authentication, account roles,
photographer studios, and database models with UUID identifiers.

## Local setup

### Backend

Run these commands in PowerShell from the project root:

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Set `DJANGO_SECRET_KEY` in `backend\.env` to a unique random value. Generate one
with:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(50))"
```

Then initialize the database and create the platform administrator:

```powershell
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

The default database is SQLite at `backend\db.sqlite3`. To use PostgreSQL, set
`DATABASE_URL` in `backend\.env` to a PostgreSQL connection URL and install the
optional `psycopg[binary]` package listed in `backend\requirements.txt`.

### Frontend

In a second terminal from the project root:

```powershell
cd frontend
npm install
npm run dev
```

Open the Vite URL (normally `http://localhost:5173`). The frontend API client
uses `VITE_API_BASE_URL`, defaulting to `http://127.0.0.1:8000`.

## Authentication API

Account endpoints are under `/api/accounts/`:

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `register/` | Creates a photographer and returns JWTs |
| POST | `login/` | Email/password login; returns access, refresh, and profile |
| POST | `token/refresh/` | Rotates a refresh token |
| POST | `logout/` | Blacklists the submitted refresh token |
| GET/PUT/PATCH | `profile/` | Read or update the authenticated user's profile |
| POST | `change-password/` | Change the authenticated user's password |
| GET/PATCH | `studio/` | Read or update only the caller's own photographer studio |

Use the access token as `Authorization: Bearer <access-token>`. Photographer
registration is public and always assigns the `photographer` role. Super admin
accounts are created with `python manage.py createsuperuser`. Guests do not
register or log in. Existing customer accounts stay inactive. The admin role
check is `GET /api/accounts/admin-check/`. Health remains `GET /api/v1/health/`.

## Database and tenant boundaries

- `accounts.User` uses a unique email login, a unique username, and the roles
  `super_admin` and `photographer`.
- `accounts.PhotographerStudio` is the tenant root; each studio has one owner.
- Photographer-owned database models inherit `common.TenantOwnedModel`, which
  requires a studio foreign key. Its manager provides
  `Model.objects.for_studio(studio)` for tenant-scoped queries.
- UUID primary keys and Django migrations are used to keep the schema portable
  between SQLite and PostgreSQL.
- Role permissions are enforced by DRF permission classes. The studio profile
  endpoint resolves the tenant from the authenticated user rather than a
  request-supplied studio ID.

Every future photographer-facing list, detail, update, and download endpoint
must scope its queryset to the authenticated photographer's studio; a tenant
foreign key alone does not replace that authorization check.

## Public guest galleries

Photographers share the event's random public token at `/gallery/<token>/`.
Guests do not need an account or photographer JWT. The public API validates
publication, studio and gallery status, expiry, and password access before
returning content. Password-protected galleries issue a signed, event-bound
guest grant that expires after 15 minutes by default; configure
`PUBLIC_GALLERY_ACCESS_TOKEN_MAX_AGE` in `backend\.env` to change this lifetime.
Guests never receive stored password hashes, face embeddings, hidden or
unconfirmed People groups, unpublished media, or storage paths.

Public API routes:

| Method | Path | Purpose |
| --- | --- | --- |
| GET/POST | `/api/events/public/<token>/` | Check access or verify a gallery password |
| GET | `/api/events/public/<token>/media/?type=image\|video&page=1` | Paginated published photos or videos |
| GET | `/api/events/public/<token>/media/<media-uuid>/<kind>/` | Stream a published file or thumbnail |
| GET | `/api/events/public/<token>/people/` | Paginated confirmed and visible People groups |
| GET | `/api/events/public/<token>/people/<group-token>/photos/` | Published photos assigned to that group |

Public APIs use DRF scoped throttles through Django's default cache. Production
deployments with multiple workers should configure a shared cache backend so
password-attempt limits are shared across workers.

### Event QR codes

The photographer QR Codes page creates PNGs with `qrcode[pil]` and stores them
in private media storage. Each code has an independent random resolver token:
`PUBLIC_GALLERY_BASE_URL/qr/<qr-token>/` resolves to the event's existing
`/gallery/<public-token>/` link only while that QR code and gallery are active.
Turning off one QR code does not disable the event's direct gallery link or
other QR codes. Set `PUBLIC_GALLERY_BASE_URL` to the externally reachable
frontend base URL; its default is `http://localhost:5173` for local development.

| Method | Path | Purpose |
| --- | --- | --- |
| GET/POST | `/api/events/<event-id>/qr-codes/` | List or generate event QR codes |
| GET/PATCH/DELETE | `/api/events/<event-id>/qr-codes/<qr-id>/` | Retrieve, customize, activate, or deactivate one code |
| POST | `/api/events/<event-id>/qr-codes/<qr-id>/regenerate/` | Rotate one code's token and image |
| GET | `/api/events/<event-id>/qr-codes/<qr-id>/image/` | Preview or download the private PNG (`?download=true`) |
| GET | `/api/events/public/qr/<qr-token>/resolve/` | Resolve an active QR to the existing public gallery |

The QR management API requires an active event-studio role allowed to manage
event settings. Color choices must maintain at least 4.5:1 contrast. The page's
print layout uses the browser's print dialog; no PDF dependency is required.

## Subscriptions, usage, and payments

Studio billing is managed at `/photographer/subscription`; Super Admins manage
plans and review billing at `/admin/subscriptions`. Plans are shared, but every
subscription, usage record, payment, and audit entry is scoped to its studio.
Owners and managers may change plans or cancel; active studio members may view
their studio's plan and usage. Plan CRUD and manual extensions are Super Admin
only. Plans with subscription history are deactivated instead of deleted.

The backend enforces event, stored-media, AI-photo-processing, and active
photographer limits. Storage usage reconciles actual stored original, thumbnail,
and event-cover file sizes; archived photos are excluded. Existing records are
not removed after a downgrade or expiry, but new writes that exceed the current
plan are rejected with HTTP 409. Subscription usage can be reconciled by
requesting the studio billing endpoint.

| Method | Path | Purpose |
| --- | --- | --- |
| GET/POST | `/api/subscriptions/plans/` | List active plans; Super Admin creates plans |
| GET/PUT/PATCH/DELETE | `/api/subscriptions/plans/<plan-id>/` | Read/update/deactivate a plan; deletion deactivates it |
| GET | `/api/subscriptions/studio/?studio_id=<uuid>` | Read current plan, live usage and remaining limits |
| POST | `/api/subscriptions/studio/change-plan/` | Select a free plan or create a Razorpay order for a paid plan |
| POST | `/api/subscriptions/studio/trial/` | Start an eligible one-time plan trial |
| POST | `/api/subscriptions/studio/cancel/` | Cancel, with an audit reason |
| GET | `/api/subscriptions/studio/payments/?studio_id=<uuid>` | View the authorized studio's payment history |
| POST | `/api/subscriptions/studio/verify-payment/` | Verify a Razorpay checkout result server-side |
| GET | `/api/subscriptions/admin/overview/` | Super Admin billing totals |
| GET | `/api/subscriptions/admin/subscriptions/` | Super Admin subscription list, filters and studio usage |
| GET | `/api/subscriptions/admin/payments/` | Super Admin payment history |
| POST | `/api/subscriptions/admin/subscriptions/<subscription-id>/extend/` | Audited Super Admin extension with a reason |
| POST | `/api/subscriptions/razorpay/webhook/` | Verify and process Razorpay webhooks idempotently |

### Billing policy and Razorpay setup

Local development has no gateway credentials by default. Paid checkout stays
unavailable until `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, and
`RAZORPAY_WEBHOOK_SECRET` are set in `backend\.env`. Use Razorpay **test-mode**
credentials for development only. Configure the Razorpay webhook URL as
`https://<your-api-host>/api/subscriptions/razorpay/webhook/` and subscribe to
`payment.captured`, `payment.failed`, and `order.paid`. The browser receives
only the public key ID; orders, signature checks, payment fetches and webhook
verification remain server-side. A browser success callback alone never
activates a plan.

Plan changes currently take effect immediately without proration or refunds.
Set `SUBSCRIPTION_PLAN_CHANGE_POLICY=immediate_no_proration`. Cancellation is
configured by `SUBSCRIPTION_CANCELLATION_POLICY`: `immediate` (the default) or
`end_of_term` (disables renewal and retains access through the paid term).
Auto-renewal is not charged automatically in this release. Payment/refund
policy beyond these explicit settings must be approved and configured before
production billing.

Subscription notifications use an idempotent database outbox. Configure the
existing `EMAIL_*` settings and `SUBSCRIPTION_EMAIL_ENABLED=True` to deliver
email. Run this command on a scheduler (for example, once per day) to queue
trial/renewal/usage reminders, mark expired subscriptions and deliver pending
mail:

```powershell
cd backend
python manage.py process_subscription_notifications
```

### Manual UI verification

1. Start the Django API and Vite frontend using the local setup commands above.
   Create a Super Admin using `python manage.py createsuperuser`.
2. Log in as Super Admin, open **Plans & Billing** in the left navigation
   (`/admin/subscriptions`), and create a test plan such as `Billing Test` with
   a unique slug, INR monthly price of `0`, `max_events=1`,
   `storage_limit_gb=1`, `max_photos=2`, `ai_face_processing_limit=1`, and
   `max_photographers=1`. Keep these values small for easy checks.
3. Log in as a studio owner, open **Subscription** from the photographer
   navigation (`/photographer/subscription`), and select the test plan. Confirm
   the current plan and limits update. If the account belongs to multiple
   studios, use the studio selector at the top of the page.
4. Open **Events**, create one event, then try creating a second. The first
   should succeed; the second should show a clear event-limit error and not
   create an event.
5. In that event, open **Media**, upload two photos, and try a third. The
   third upload should be rejected without affecting the first two. To test
   storage separately, temporarily edit the test plan to a very small storage
   allowance and upload a larger image; the backend should reject it.
6. To test AI quotas, open the event's **People / Face Processing** screen,
   enable face processing with the required consent, and queue one photo. After
   the plan's AI image limit is reached, attempt to queue a new photo; the
   request should be rejected with a quota message. Retrying an already-metered
   photo does not consume another quota unit.
7. As Super Admin, open Django admin (`/admin/`), select **Studio memberships**,
   and try adding an active photographer to the test studio after its limit is
   reached. The membership change should be rejected. In the photographer
   billing screen, an editor/member can inspect billing but cannot change plans
   or cancel.
8. Select another plan on **Subscription** and confirm the warning. Free-plan
   changes apply immediately. Paid checkout is unavailable until test gateway
   credentials are configured. With Razorpay test credentials, use the
   Razorpay test checkout; the subscription changes only after the backend
   verifies the signature and captured payment.
9. Try cancelling from **Subscription** and confirm. With the default
   `immediate` policy, write operations are blocked immediately. With
   `end_of_term`, access remains until the expiry date and auto-renew is
   disabled. Events and photos remain present in both cases.
10. For expiry, use a test subscription with an expiry date in the past and run
    `python manage.py process_subscription_notifications`. Refresh **Subscription**;
    the status should show expired while existing events and media remain.
11. As Super Admin, refresh **Plans & Billing**. Check status totals, plans,
    subscription filters, usage, and payments. Use **Extend** on a subscription
    and provide a day count and reason; the change should be auditable.
12. With Razorpay test credentials, also test a failed sandbox payment and
    deliver the same Razorpay webhook event twice. Payment history should retain
    the failure, duplicate deliveries should not extend/activate twice, and no
    real money should be used.

### Phase 10 validation commands

Run from `backend\`:

```powershell
python manage.py migrate
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test accounts events galleries ai_processing subscriptions
```

Run from `frontend\`:

```powershell
npm run build
```

## Validation

From `backend\` with the virtual environment active:

```powershell
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test accounts
```

From `frontend\`, validate the production bundle with:

```powershell
npm run build
```

The account tests cover photographer registration, duplicate email rejection,
JWT login/refresh/logout, inactive accounts, profile updates, password changes,
role lock, super admin access, legacy customer rejection, and studio isolation.

## Initial file map

| Path | Purpose |
| --- | --- |
| `backend\fotozin_core\settings.py` | Django apps, auth, JWT, CORS, media, and SQLite/PostgreSQL configuration |
| `backend\fotozin_core\urls.py` | Root admin, health, and versioned API routes |
| `backend\accounts\models.py` | User roles, photographer studios, and retained legacy customer profiles |
| `backend\accounts\serializers.py` | Registration, profile, password, and JWT payload validation |
| `backend\accounts\views.py` / `urls.py` | Authentication and account API endpoints |
| `backend\events\qr_views.py` / `qr_codes.py` | Authenticated QR management and public active-token resolution |
| `backend\common\models.py` | Shared UUID/timestamp and tenant-owned model foundations |
| `backend\common\permissions.py` | Role and studio-owner API permissions |
| `backend\accounts\tests.py` | Authentication and photographer-isolation regression tests |
| `frontend\src\context\AuthContext.jsx` | Frontend login, registration, profile, and logout state |
| `frontend\src\api\client.js` | API requests, bearer-token attachment, and refresh handling |
| `frontend\src\App.jsx` | Photographer/admin routes and public gallery route |

Apply database changes with `python manage.py migrate`, including
`ai_processing.0002_person_group_public_token` and `events.0005_eventqrcode`.
Install the updated backend requirements to include `qrcode[pil]`.

## Phase 11 dashboards and analytics

Phase 11 adds separate Super Admin and photographer analytics dashboards plus
event-level analytics.

### Super Admin dashboard

Open `/admin` after logging in with a Super Admin account. The overview uses
database aggregates for:

- studio, photographer, event, photo, video and storage totals
- active, trial, expired, cancelled and past-due subscriptions
- successful, failed and refunded payments
- verified successful-payment revenue
- monthly studio and photographer registrations
- monthly event creation and monthly revenue
- subscription plan/status distribution
- storage used per studio

Use the date-range selector for the last 7, 30, 90, 180 or 365 days. The studio
table supports search, active/inactive filtering and 20-row pagination. Studio
activation/deactivation requires a confirmation in the UI and is stored through
a Super Admin-only API.

### Photographer dashboard

Open `/photographer`. The dashboard includes a studio selector and displays only
the selected studio's events, media, uploads, AI jobs and People, galleries,
downloads, subscription usage and remaining allowances. Quick actions link to
event creation, events and subscription management.

### Event analytics

Open a specific event and choose **Event analytics**, or visit
`/photographer/events/<event-id>/analytics`. It shows event publication status,
photo/video totals, published media, detected faces, People groups, gallery
visits, downloads, QR codes and AI job status. Upload, visit and download charts
use actual database records and optional date filters.

Gallery visits are stored as privacy-conscious `GalleryVisit` records. Each
record stores a one-way session hash, event, optional QR code, access type and
timestamp. It does not store IP addresses or personal guest details. Direct
gallery loading and repeated refreshes within 15 minutes for the same signed
session are deduplicated. QR URLs carry the QR token through the public gallery
redirect so actual QR-attributed visits can be counted; direct public visits do
not label themselves as QR visits.

Recent activity uses `ActivityLog` records. Existing creation signals add actual
studio, event, media, QR and successful-payment activity. The API never exposes
passwords, payment secrets or face embeddings.

### Phase 11 API routes

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/analytics/admin/overview/` | Super Admin platform totals |
| GET | `/api/analytics/admin/registration-revenue/?range=30d` | Registration, revenue and storage charts |
| GET | `/api/analytics/admin/studios/?search=&status=&page=` | Paginated Super Admin studio management |
| GET/PATCH | `/api/analytics/admin/studios/<studio-id>/` | Studio detail or activation status |
| GET | `/api/analytics/studio/overview/?studio_id=<studio-id>` | Selected-studio photographer dashboard |
| GET | `/api/analytics/events/<event-id>/?range=30d` | Event-level analytics |
| GET | `/api/analytics/activity/?studio_id=<studio-id>&page=1` | Recent scoped activity |

### Manual Phase 11 UI testing

1. Log in as Super Admin and open `/admin`.
2. Confirm studio, photographer, event, media, storage, subscription and verified
   revenue totals match Django admin or recently created records.
3. Change the date selector and confirm the registration/revenue chart values
   update. Empty ranges should show an empty state rather than hardcoded numbers.
4. Search the studio table and filter it by active/inactive status.
5. Open the studio activation button and confirm/deactivate one studio. Refresh
   and confirm the status changes.
6. Log in as a photographer and open `/photographer`.
7. Select another accessible studio. Confirm event, media, AI, gallery and
   subscription values belong only to that studio.
8. Open Events, select an event, open Media/People/QR and then open
   **Event analytics**.
9. Verify photo/video totals, published counts, detected faces, processing
   status, downloads and QR information.
10. Open a direct gallery in an incognito/private browser and verify one visit
    is recorded. Refreshing within 15 minutes should not add a duplicate visit
    for the same signed session.
11. Scan or open an event QR code, then refresh Event analytics. It should add a
    QR-attributed visit only when the QR parameter resolves to an active QR for
    that event.
12. Download a public photo using a valid gallery grant and verify the event
    photo-download count increments.
13. Log in as a photographer and manually request `/admin` or a Super Admin API.
    A forbidden/unauthorized result is expected.
14. While authenticated to one studio, manually change `studio_id` to another
    studio or event IDs in analytics URLs. Foreign studio/event data should be
    hidden with 403/404 responses.

### Phase 11 validation

```powershell
cd backend
python manage.py migrate
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test accounts events galleries ai_processing subscriptions analytics
```

```powershell
cd frontend
npm run build
```
