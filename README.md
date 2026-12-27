# ChargeShare — Peer-to-Peer Home EV Charging Platform

A working web-app prototype of **ChargeShare**, a peer-to-peer (P2P) EV charging marketplace where
homeowners share their private home chargers with nearby EV owners. EV owners search for chargers
on a map, request a slot, pay in a simulated test mode after the host approves, and rate the
session when it finishes. Homeowners list chargers, set price and availability, manage requests
and track earnings. An administrator moderates accounts, listings, bookings and complaints.

Built from the project abstract and poster: **Python Flask + SQLite/MySQL + HTML/CSS/JS +
Bootstrap 5** with **Leaflet + OpenStreetMap** for maps.

---

## Quick start

Requires **Python 3.10+** (tested on 3.11).

```powershell
# from the project folder: C:\Users\megha\Desktop\powershare
python -m pip install -r requirements.txt
python app.py
```

Open <http://127.0.0.1:5000> in your browser.

On first run the app automatically creates `instance/chargeshare.db` (SQLite) and seeds realistic
demo data around Kochi, Kerala: 7 user accounts, 9 charger listings (1 paused), 13 bookings across
every status and 3 support complaints. Use the accounts below, or the one-click demo chips on
the **Log in** page.

> **Map tiles** are loaded by Leaflet from OpenStreetMap, so the map needs an internet connection.
> Everything else — Bootstrap and Bootstrap Icons, Leaflet, CSS and JS — is vendored locally under
> `public/static/vendor/`, so the app works on a machine with no CDN access.

### Demo accounts

| Role | Name | Email | Password |
|------|------|-------|----------|
| **EV Owner** | Arjun Nair | `arjun@example.com` | `Ev@12345` |
| **EV Owner** | Meera Krishnan | `meera@example.com` | `Ev@12345` |
| **EV Owner** (suspended) | Rohit Sharma | `rohit@example.com` | `Ev@12345` |
| **Homeowner / Host** | Ravi Menon (3 chargers) | `ravi@example.com` | `Host@12345` |
| **Homeowner / Host** | Lakshmi Pillai (3 chargers) | `lakshmi@example.com` | `Host@12345` |
| **Homeowner / Host** | Suresh Kumar (3 chargers, 1 paused) | `suresh@example.com` | `Host@12345` |
| **Administrator** | Anjali Verma | `admin@chargeshare.in` | `Admin@12345` |

The **Log in** page has one-click demo chips that fill each role's email and password.

### Suggested tour

1. Log in as **Arjun (EV owner)** → *Find chargers* → open **Ravi's EV Point – Kakkanad** →
   pick a date/time, energy (kWh) and watch the live cost estimate (energy × price per kWh).
   Request a booking. Go to **My bookings**.
2. Log in as **Ravi (host)** → *Dashboard* shows the pending request → **Approve** it.
3. Back as **Arjun** → *My bookings* → **Pay now** (simulated UPI / Card / Netbanking modal).
4. Back as **Ravi** → **Mark completed** on the paid session → it is added to *Earnings*.
5. Back as **Arjun** → **Rate this session** (stars + comment) → review appears on the charger page.
6. Log in as **Admin** → overview charts → *Manage users / Listings / Bookings / Complaints* →
   respond to the open complaint and resolve it.

---

## Feature checklist (from the abstract)

### EV Owner module
- Register / log in (role chosen at sign-up), update profile and change password.
- Search chargers by keyword, city, connector type, minimum power, maximum price, date + time
  availability, and distance radius from the browser's geolocation ("Use my location").
- Interactive Leaflet map with charger pins and detail popups alongside result cards.
- Charger detail page: specs, price, host schedule + days, instructions, location map, reviews.
- Live **estimated cost = energy required (kWh) × price per kWh**, with duration, slot max energy
  and busy-slot preview for the chosen date.
- Booking request flow with validation (host hours, host days, ≥ 30 min slot, no overlaps,
  energy ≤ power × duration), notes for the host, and clash detection.
- Booking history with status tabs; cancel pending/approved requests (paid ones are marked
  *refunded*); simulated payment modal with transaction reference; rate completed sessions once.

### Homeowner / Charger Owner module
- Host dashboard with KPIs: active listings, pending requests, upcoming sessions, total earned.
- Add / edit charger listing: title, description, address + city/state/PIN, connector type,
  power (kW), price per kWh, daily availability window, available days, instructions.
- Map location picker: click to drop a pin, drag it, search a place (OpenStreetMap Nominatim),
  or use current location.
- Pause / reactivate listings (paused listings are hidden from EV search).
- Manage booking requests: approve, reject, and mark **paid** approved sessions as completed
  (unpaid ones cannot be completed).
- Earnings summary: monthly totals, per-charger earnings, pending settlement, average per
  session and recent payouts with payment references.

### Administrator module
- Platform overview: account / listing / booking / paid-value KPIs, bookings by status,
  7-day new-request chart, community breakdown, recent bookings, latest activity feed, most
  booked chargers, latest complaints.
- Manage users: filter by role, search, suspend / reactivate accounts (suspended users cannot log
  in; admin accounts are protected).
- Manage listings: filter live vs paused, search, suspend / re-activate any charger.
- Monitor all bookings with status tabs, search and estimated values.
- Complaints / reports desk: open → in review → resolved workflow; a written response is required
  before a complaint can be resolved; responses are visible to the user who reported it.

### Support module (all logged-in users)
- Submit a report or complaint with an optional linked booking and track admin responses from
  **Help & Support** in the profile menu.

---

## Booking lifecycle

```
EV owner requests  ──►  pending  ──►  host approves  ──►  approved (unpaid)
                           │                                  │
                           │ host rejects                     │ EV owner pays (simulated)
                           ▼                                  ▼
                        rejected                       approved (paid)
                                                        │          │
                                     host marks complete │          │ EV owner cancels
                                                        ▼          ▼
                                                    completed    cancelled
                                                        │        (payment refunded)
                                                        ▼
                                                rated (1–5 stars)
```

Rules implemented in `chargeshare/services.py`:

- Booking date must be today … +60 days, must be an available day for the charger, and the slot
  must lie inside the host's `available_from`–`available_to` window.
- A slot must be at least 30 minutes long.
- Energy must be between 0.5 kWh and `power_kw × duration_hours` (rounded to 2 decimals), so a
  3.3 kW socket cannot deliver 10 kWh in one hour.
- Overlapping bookings on the same charger and date are rejected; bookings that are
  `rejected` or `cancelled` do not block a slot.
- Cost = `round(energy_kwh × price_per_kwh, 2)` and is stored on the booking at request time.
- Payments are simulated locally (no gateway). A reference like `TXN261227A1B2C3` is generated
  with the payment method (`UPI`, `Card`, `Netbanking`) and timestamp.
- Cancelling a booking with a completed payment sets `payment_status = refunded`.

---

## Tech stack & project structure

| Layer | Choice |
|-------|--------|
| Backend | Python 3.11 locally / 3.12 on Vercel, Flask 3, Flask-SQLAlchemy |
| Database | SQLite (default, zero-config) · MySQL 8 / TiDB Cloud via `DATABASE_URL` or `TIDB_*` with PyMySQL |
| Frontend | Jinja2 templates, Bootstrap 5.3.3, Bootstrap Icons 1.11.3, vanilla JS |
| Map | Leaflet 1.9.4 + OpenStreetMap tiles (dark-filtered custom pins) |
| Tests | pytest |

All vendor assets are stored locally in `public/static/vendor/` (no CDN needed for CSS/JS/fonts).

```
powershare/
├── app.py                        # entry point: python app.py (also the Vercel entrypoint)
├── vercel.json                   # Vercel Flask preset + function settings
├── .python-version               # pins Python 3.12 for Vercel
├── .env.example                  # example environment variables
├── requirements.txt
├── README.md
├── ChargeShare_Project_Abstract.pdf
├── chargeshare/
│   ├── __init__.py               # create_app factory, error handlers, CLI commands
│   ├── extensions.py             # SQLAlchemy instance
│   ├── models.py                 # User, Charger, Booking, Rating, Complaint
│   ├── services.py               # cost estimate, distance, slot validation, overlap checks
│   ├── helpers.py                # auth decorators, template filters & globals
│   ├── seed.py                   # realistic demo data (Kochi)
│   ├── auth.py                   # /register /login /logout /profile /support
│   ├── main.py                   # / /chargers /chargers/<id> /dashboard /api/chargers ...
│   ├── bookings.py               # /chargers/<id>/book /bookings /pay /cancel /rate
│   ├── owner.py                  # /owner/... host dashboard, chargers, bookings, earnings
│   └── admin.py                  # /admin/... users, listings, bookings, complaints
├── templates/
│   ├── base.html                 # navbar by role, flashes, footer
│   ├── _macros.html              # badges, star rating, charger card
│   ├── index.html                # landing page
│   ├── auth/                     # login, register, profile, support
│   ├── main/                     # chargers (search + map), charger_detail
│   ├── bookings/mine.html        # booking history + pay & rate modals
│   ├── owner/                    # dashboard, charger_form, bookings, earnings
│   ├── admin/                    # dashboard, users, listings, bookings, complaints
│   └── errors/error.html
├── public/
│   └── static/                   # served at /static/... (Vercel CDN and Flask)
│       ├── css/style.css         # dark green + lime theme
│       ├── js/app.js             # maps, cost estimator, modals, geolocation
│       ├── img/favicon.svg
│       └── vendor/               # bootstrap, bootstrap-icons, leaflet
├── tests/test_app.py             # pytest suite
└── instance/chargeshare.db       # created automatically locally (git-ignored)
```

### Routes overview

| Area | Routes |
|------|--------|
| Public | `/`, `/chargers`, `/chargers/<id>`, `/api/chargers`, `/api/chargers/<id>/booked-slots` |
| Auth | `/register`, `/login`, `/logout`, `/profile`, `/support`, `/dashboard` |
| EV bookings | `POST /chargers/<id>/book`, `/bookings`, `POST /bookings/<id>/pay`, `POST /bookings/<id>/cancel`, `POST /bookings/<id>/rate` |
| Host | `/owner/`, `/owner/chargers/new`, `/owner/chargers/<id>/edit`, `POST /owner/chargers/<id>/toggle`, `/owner/bookings`, `POST /owner/bookings/<id>/<approve\|reject\|complete>`, `/owner/earnings` |
| Admin | `/admin/`, `/admin/users`, `POST /admin/users/<id>/toggle`, `/admin/listings`, `POST /admin/chargers/<id>/toggle`, `/admin/bookings`, `/admin/complaints`, `POST /admin/complaints/<id>/respond` |

Role-protected routes return **403** (with a styled error page) when a logged-in user lacks the
role; anonymous users are redirected to the login page with a safe `next` redirect back.

---

## Configuration

| Environment variable | Default | Purpose |
|----------------------|---------|---------|
| `SECRET_KEY` | dev fallback | Flask session signing key — set your own in production |
| `DATABASE_URL` | `sqlite:///instance/chargeshare.db` | SQLAlchemy database URL (`mysql://...` is upgraded to PyMySQL) |
| `TIDB_HOST` `TIDB_PORT` `TIDB_USER` `TIDB_PASSWORD` `TIDB_DATABASE` | — | Set automatically by the TiDB Cloud Vercel integration; used if `DATABASE_URL` is absent |
| `MYSQL_SSL_CA` | — | Optional path to a CA PEM for MySQL TLS (applied as a PyMySQL `ssl` option) |
| `CHARGESHARE_INSTANCE_DIR` | `instance/` (local) / `/tmp/chargeshare-instance` (Vercel) | Where the local instance folder lives |
| `VERCEL`, `VERCEL_ENV` | set by Vercel | Enables the `/tmp` SQLite fallback and secure session cookies in production/preview |
| `FLASK_DEBUG` | — | Use `flask --app app run --debug` for the debugger |

### Using MySQL instead of SQLite

The abstract proposes MySQL. The code uses SQLAlchemy, so no code changes are needed — just set
`DATABASE_URL` and make sure the database exists:

```sql
CREATE DATABASE chargeshare CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

```powershell
$env:DATABASE_URL = "mysql+pymysql://root:yourpassword@localhost:3306/chargeshare"
python app.py
```

A legacy `mysql://...` URL is automatically upgraded to `mysql+pymysql://...`, and Prisma-style SSL
flags (`?sslaccept=strict`, `?ssl-mode=REQUIRED`) are translated for PyMySQL. Tables are created
and demo data is seeded automatically when the database is empty.

---

## Deploying to Vercel

The project is ready for Vercel's Flask runtime:

- `app.py` exports `app` at the project root — the entrypoint Vercel looks for.
- `vercel.json` selects the **Flask** framework preset, sets the function timeout to 30 s and keeps
  tests and the PDF/poster out of the function bundle.
- `templates/` and the `chargeshare/` package are bundled into the function automatically.
- `public/static/` holds CSS, JS, images and vendored libraries. Vercel serves it from its CDN at the
  same `/static/...` URLs used by the templates, and Flask serves the same folder locally.
- `.python-version` pins Python 3.12 (Vercel's Python runtime offers 3.12–3.15).

### Useful CLI commands (local)

```powershell
flask --app app seed       # seed demo data into an empty database
flask --app app reset-db   # drop everything and re-seed fresh demo data
```

To start over with SQLite locally, simply delete `instance/chargeshare.db` (or run `reset-db`).
A `.env` file and the `instance/` folder are git-ignored.

### 1. Push the project to GitHub

Push this folder to a GitHub repository. If your repository contains other folders, either put the
project in its own repository or set **Root Directory** to `powershare` in the Vercel project
settings.

### 2. Import it in Vercel

1. Open <https://vercel.com/new> and import the repository.
2. Leave the framework preset on **Flask** (auto-detected), with no build command or output
   directory, and click **Deploy**.
3. Open the deployment URL. The app is immediately usable in demo mode, **but** without a database
   configured it stores SQLite in `/tmp`, which is ephemeral and not shared between function
   instances. Use it only to try the UI — bookings and new accounts will disappear. Continue with
   the steps below for a persistent deployment.

### 3. Connect a hosted MySQL database (needed for persistence)

Vercel's filesystem is read-only/temporary, so the local `instance/chargeshare.db` file cannot
persist. The easiest MySQL-compatible option is **TiDB Cloud Starter** (free tier, MySQL-compatible,
available from the Vercel Marketplace):

1. In your Vercel project go to **Storage** (or **Marketplace**) → **TiDB Cloud** → **Add
   Integration / Connect Account**.
2. Choose your Vercel project, sign in to TiDB Cloud, and create (or pick) a free **Starter**
   cluster and a database. When asked for a framework, choose **General**.
3. Finish the integration. Vercel adds `TIDB_HOST`, `TIDB_PORT`, `TIDB_USER`, `TIDB_PASSWORD` and
   `TIDB_DATABASE` to the project; the app picks them up automatically and connects over TLS
   (`ssl_verify_cert=true`, `ssl_verify_identity=true`).

**Any other MySQL 8 provider** also works — add these environment variables in Vercel → Project →
**Settings → Environment Variables** instead:

| Variable | Example value |
|----------|---------------|
| `DATABASE_URL` | `mysql://user:password@host:port/dbname?sslaccept=strict` (or `mysql+pymysql://...`) |
| `SECRET_KEY` | output of `python -c "import secrets; print(secrets.token_hex(32))"` |
| `MYSQL_SSL_CA` | optional, path to a CA PEM inside the function (e.g. `certs/ca.pem` committed in the repo) if your provider signs with a private CA |

### 4. Add `SECRET_KEY` and redeploy

Add `SECRET_KEY` (long random string) in **Settings → Environment Variables** for Production,
Preview and Development. Environment variables are applied to **new** deployments, so trigger a
redeploy after adding the database variables (Deployments → ⋯ → **Redeploy**, or push a commit).

On the first request the app creates the tables and seeds the demo data automatically. After that
data persists in the hosted database. Seeded booking dates are relative to the day of seeding; to
refresh the demo data later, run locally with the production URL (this **drops all data**):

```powershell
$env:DATABASE_URL = "mysql://user:password@host:port/dbname?sslaccept=strict"
flask --app app reset-db
```

### Deploy from the CLI (alternative to Git)

```powershell
npm i -g vercel
vercel login
vercel            # preview deployment
vercel --prod     # production deployment
```

If you haven't linked a Vercel project yet, `vercel` asks a few questions; run it from this folder.
Set environment variables in the Vercel dashboard, then redeploy.

> **Serverless notes:** the function uses small connection pools with `pool_pre_ping` and
> `pool_recycle=280` so idle connections to hosted MySQL are recycled safely. The app is
> session-cookie based, so no sticky sessions are needed. Payments remain simulated. Map tiles still
> come from OpenStreetMap at runtime and need internet access from the user's browser.

---

## Tests

```powershell
python -m pytest tests -q
```

The pytest suite uses an in-memory SQLite database seeded with the demo data and covers:

- public pages, charger search filters, sorting, geolocation radius and availability filtering;
- `/api/chargers` and booked-slots JSON APIs;
- registration, duplicate email, weak password, login/logout and suspended-account rejection;
- role-based access control (EV owner vs host vs admin, ownership checks on bookings/chargers);
- booking validation rules (past date, outside host hours, too short, reversed, excess energy,
  zero energy, bad date) and overlap/adjacent-slot behaviour;
- the complete workflow: request → approve → blocked completion before payment → simulated pay
  → complete → rate (and duplicate-rating prevention);
- cancellation with simulated refund;
- owner charger create/edit/validate/pause and earnings pages;
- admin dashboards, user suspension/reactivation, listing suspension, complaint response rules;
- support reports and admin responses visible to the user;
- profile update and password change.

---

## Notes & limitations (academic prototype)

- **Simulated payments only.** There is no real payment gateway; the modal generates a test
  transaction reference and stores it. No card/UPI details are collected.
- **No CSRF tokens.** Forms rely on session cookies with `SameSite=Lax`; this is acceptable for a
  local academic demo but should be hardened (Flask-WTF) before any real deployment.
- **Exact charger address** is shown on the listing for demo clarity; a real deployment would
  reveal it only after approval.
- **Earnings** are computed from requested energy × listed price of completed sessions, not from
  metered readings.
- **Geolocation & map tiles** require browser permission / internet. Without them, searching by
  city still works and all map pins still render their markers (grey tiles).
- **OTP/email verification** and password reset are out of scope for this prototype.
- **Vercel storage:** SQLite files do not persist on Vercel. Configure TiDB Cloud (or another hosted
  MySQL) as described above for persistent data; the `/tmp` SQLite fallback is demo-only. The
  prototype's simple auto-seed (`db.create_all` + demo data on an empty database) is enough for a
  class demo, but a production app would use migrations (Alembic/Flask-Migrate) instead.
