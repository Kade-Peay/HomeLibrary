# HomeLibrary Roadmap

## Vision

A catalogue of our home library. Anyone can browse it, and only the two of us (admins) can edit it. Friends borrow books
through a kiosk next to the shelves and get automatic reminders when a book is due.

## Roles

- **Public**: read-only catalog (web and desktop).
- **Admin** (2 accounts): full edit rights. App login with hashed passwords and a session cookie.
- **Kiosk device**: a limited credential that can only create loans.

## Architecture

There are two ways to reach the backend: the **web interface** (built first) and, later, the **Electron app**
(desktop and kiosk). Both talk to the same `/api`.

The library is added as one more site on the existing Dockerized Raspberry Pi setup (the multi-site Cloudflare Tunnel
guide):

```
Internet → Cloudflare Tunnel → cloudflared container
                                      │ Docker network
                                 nginx container (:80)
                                      │ server_name <library-domain> www.<library-domain>
                         ┌────────────┴────────────┐
                    frontend/ (ro volume)     /api/ → library-backend:3000 (FastAPI)
                                                          └─ SQLite file (rw volume)

Clients: browser (public/admin) · Electron desktop app · Electron kiosk mode on Pi + touchscreen + USB scanner
```

- **Backend**: Python, FastAPI, SQLModel/SQLAlchemy, SQLite, Alembic migrations (run on startup). To back up, copy
  the data folder (database + saved covers).
- **Scheduler**: a daily job (APScheduler) that updates loan statuses and sends emails.
- **Email**: Gmail SMTP with an app password, passed in through an env var / `.env`. Never commit `.env`.
- **Barcode scanner**: a USB scanner acts like a keyboard. The ISBN field takes scans and typed input, and Enter submits.

## Deployment conventions (match the Pi guide)

Build the web interface so it drops into `~/docker-sites` the same way as the other sites.

**Repo layout.** The project lives at `~/HomeLibrary` on the Pi, and compose points at it with `../HomeLibrary` (the
guide's single-repo pattern). The dev machine has no git remote, so code reaches the Pi over ssh with
`deploy/push.sh` (rsync), not `git pull`.
```
HomeLibrary/
├── frontend/            ← everything nginx serves (html, css, js, images)
├── backend/
│   ├── app/             ← FastAPI code (main.py, models.py, db.py, seed.py)
│   ├── seed/books.json  ← starter books, loaded into an empty database
│   ├── tests/
│   ├── requirements.txt / requirements-dev.txt
│   ├── Dockerfile
│   └── .dockerignore    ← .env, __pycache__, .venv, data/
├── deploy/
│   ├── nginx.dev.conf   ← local nginx config; its server block is the one to paste on the Pi
│   └── push.sh          ← rsync the project to the Pi over ssh
├── .env.example         ← committed; the real .env is not
└── docker-compose.dev.yml  ← local copy of the Pi stack (nginx + backend) for testing on the Mac
```

**Frontend rules**
- All API calls use **relative paths** (`/api/books`) and go through one helper (`frontend/api.js`) with an
  `API_BASE` constant. It's `''` on the web, and the Electron app sets it to the full site URL later.
- No hard-coded hostnames or ports anywhere.
- Every page is a real `.html` file in `frontend/`. nginx falls back to `index.html` for unknown paths
  (`try_files ... /index.html`), so a missing page shows the home page instead of a 404.

**Backend rules**
- Listens on **`0.0.0.0:3000`** inside the container (same port as the other backends). Not published to the host.
- nginx forwards `/api/...` with the prefix intact (`proxy_pass http://library-backend:3000;`), so every
  FastAPI route lives under an `/api` router prefix.
- Login cookies are `Secure` (HTTPS-only) on every hostname except `localhost`/`127.0.0.1`. The backend can't detect
  HTTPS from the request, because nginx talks plain http to it and overwrites `X-Forwarded-Proto` with `http`, so it
  goes by hostname instead.
- Python Dockerfile instead of the guide's Node one: `python:3.12-slim` (has ARM64), with `requirements.txt` copied
  before the code so the dependency layer stays cached.
- SQLite lives at `/app/data/library.db` on a **writable** volume. The guide's only volumes are read-only frontend
  mounts, so this one is new. Without it the database is wiped on every rebuild.
- Secrets (session secret, Gmail app password, admin bootstrap passwords) come from `.env` through `env_file`.

**Pi integration (the guide's "Adding a New Site" steps)**

The library gets its **own domain**, separate from the existing site, so there's a one-time step first:

0. Register the domain and add it to Cloudflare: change the registrar's nameservers to the ones Cloudflare gives you,
   then wait for the zone to become **Active** (Step 0 of the original guide). The existing tunnel can serve it, so no
   new tunnel or credentials are needed.
1. `docker-compose.yml`:
   ```yaml
   library-backend:
     build:
       context: ../HomeLibrary/backend
     env_file:
       - path: ../HomeLibrary/.env
         required: false   # nothing in .env is needed until the login/email phases
     volumes:
       - ./library-data:/app/data
     restart: unless-stopped
   ```
   On `nginx`, add the volume `- ../HomeLibrary/frontend:/usr/share/nginx/library:ro` and add `library-backend` to
   `depends_on`.
2. `nginx/nginx.conf`: copy a server block with `server_name <library-domain> www.<library-domain>`,
   `root /usr/share/nginx/library`, and `proxy_pass http://library-backend:3000`.
3. `cloudflared/config.yml`: add ingress for both `<library-domain>` and `www.<library-domain>` above the catch-all.
4. Route DNS for both hostnames:
   `cloudflared tunnel route dns <TUNNEL_ID> <library-domain>` and
   `cloudflared tunnel route dns <TUNNEL_ID> www.<library-domain>`
5. `docker compose up -d --build`. Check with `curl -H "Host: <library-domain>" http://localhost/api/books`, then
   load `https://<library-domain>` from a phone off Wi-Fi.

**Updating:** from the dev machine, run `PI_HOST=user@pi deploy/push.sh` (add `--dry-run` first to preview).
Frontend changes are live as soon as the files land. Backend changes need `--build`, which runs
`docker compose up -d --build library-backend` on the Pi. The script never copies `.env`, local databases or `.venv`,
so the Pi's secrets and data are safe. To back up, copy `~/docker-sites/library-data/` (`library.db` and `covers/`).

## Data model sketch

| Table         | Fields |
|---------------|--------|
| `Book`        | id, isbn, title, authors[], genres[], pages, edition, cover_url, no_cover, ownership (`owned` \| `wishlist`), added_at |
| `User`        | id, name, email, password_hash |
| `ReadStatus`  | user_id, book_id, status (`want` \| `reading` \| `read`), one row per person per book |
| `Movie`       | id, tmdb_id, upc, title, year, directors[], genres[], runtime_minutes, formats[] (`dvd` \| `bluray` \| `uhd4k` \| `digital`), cover_url, no_cover, ownership, added_at |
| `WatchStatus` | user_id, movie_id, status (`want` \| `watched`), one row per person per movie |
| `Loan`        | id, book_id or movie_id (exactly one), borrower_email, borrowed_at, due_at, extensions_used (max 3), returned_at, extend_token |
| `KioskDevice` | id, name, token_hash |

Loans are never deleted, so they double as loan history.

## Loan rules

- **Checkout at the kiosk**: tap Check Out → scan the barcode → enter an email. The borrower gets a confirmation email.
- A loan is due **4 weeks** after checkout.
- **7 days before it's due**, the loan turns 🟡 **yellow** and the borrower gets an email with an
  **extend (+1 week)** link (no account needed). Overdue loans that still have extensions stay yellow.
- A loan can be extended up to **3 times**. Once a loan is out of extensions and due or overdue, it turns 🔴 **red**
  and the admins get an email.
- **An admin marks returns.**

## Phases

### 0. Cleanup
- [x] Fix the `<template id="navbar">` vs `topnav` mismatch in `add_page.html` and `check_out.html`.
- [x] Merge `addPage.html` into `add_page.html`: fix `type="modele"`, and fix the title so the navbar highlight works.
- [x] Fix the Open Library URL in `addBook.js`:
      `https://openlibrary.org/api/books?bibkeys=ISBN:${isbn}&jscmd=data&format=json`
- [x] Show all genres in `main.js` instead of only `genre[0]`.
- [x] Move the web files into `frontend/` (see Deployment conventions).
- [x] Add `frontend/api.js` with `API_BASE` and route the `bookList.json` fetch through it.

### 1. Backend on the Pi
- [x] `backend/` scaffold: FastAPI app with an `/api` router, Dockerfile, `.dockerignore`, `requirements.txt`.
- [x] SQLite on `/app/data`, plus `GET /api/books` seeded from `bookList.json` (now `backend/seed/books.json`).
- [x] Frontend fetches `/api/books` instead of the JSON file.
- [x] `docker-compose.dev.yml` that mirrors the Pi (nginx + backend) for local testing.
- [ ] Add the site to `~/docker-sites` on the Pi (the 5 steps above) and test it from outside the home network.

### 2. Cataloguing MVP
- [x] Admin login (accounts created with `python -m app.create_user`; no sign-up page).
- [x] Add page: ISBN from the scanner or keyboard → Open Library lookup → confirm/edit → save → ready for next scan.
- [x] Edit/delete books.
- [x] Owned vs. wishlist (separate sections on the home page).
- [x] Read status for each person. Everyone can see it; either logged-in admin can set anyone's (pop-up and Add/Edit form),
      so you can catalogue together without switching logins.
- [x] Starter books no longer load automatically (`python -m app.seed` loads them for testing).
- [x] Bookshelf grid of covers with read-status badges (e.g. "K ✓", "S 📖"); click a book for a details pop-up
      that also holds the admin controls.
- [x] Colored "spine" tiles for books without a cover image.
- [x] Sorting: recently added (default), oldest added, title, author by last name. The choice is remembered per browser.
- Later: Open Library "subjects" make messy genres. Consider a cleanup or a fixed genre list.
- Later: limit login attempts (rate limiting) before the site goes public.

### 2.5 Redesign
Cozy-library look, applied before Sprint 3 adds the loan screens.
- [x] Three mockups in `mockups/` (open `mockups/index.html`): A Bookshop, B Reading Room, C Card Catalog.
- [x] Picked **A · Bookshop**, plus B's lift-and-tilt hover and C's stamped "On loan" marker.
- [x] Rebuilt `style.css` around design tokens (CSS variables for colors, fonts, sizes) and dropped the old styles.
- [x] New header (wordmark, "Est. 2023"), walnut shelf planks, details pop-up, Add/Edit, login and Check Out pages.
- [x] Green/yellow/red kept out of the palette; they're reserved for loan status (Sprint 3).
- [ ] Touch-friendly sizes for the kiosk: do this with the Check Out screen in Sprint 3/4.

### 3. Loans
- [x] Kiosk devices: an admin turns a device into a kiosk from the Check out page; it can check books out (only
      that) after they log out. Revoke from the Loans page.
- [x] Check out page: scan the book → first name + email → done (auto-resets on a kiosk; large touch targets).
- [x] Statuses: 🟢 more than a week left · 🟡 due within a week, or overdue with extensions left ·
      🔴 out of extensions and due/overdue.
- [x] Hourly background job (`python -m app.reminders` runs it by hand): borrower reminder at yellow, admin alert at red,
      each sent once per due date.
- [x] Gmail SMTP emails (borrower confirmation and reminders, admin alerts); printed to the log when not configured.
- [x] Extend page from the reminder link: a button press is required (email scanners open links), only during the
      reminder week, +1 week each, max 3. Each reminder carries a fresh link.
- [x] Loans page (admins): what's out, status, borrower, Mark returned, history, kiosk devices.
- [x] "On loan" stamp on the shelf; the pop-up shows availability (admins also see who has it).
- [x] Email etiquette: yellow sends the borrower one reminder per due date and never emails admins. Red sends the
      borrower one final notice and the admins one alert, then nothing more. No repeat nudges.

### 3.5 Performance
- [x] Search by title, author or ISBN on the shelf and the check out page.
- [x] Covers saved on the Pi (`backend/data/covers/`) and served from `/api/covers/` with a one-year cache header,
      so Cloudflare and browsers keep them. This avoids Open Library's rate limit and outages. Books Open Library
      has no cover for are remembered (`no_cover`) and shown as spines without asking again. The hourly job retries failures.

### 3.6 Movies
- [x] Alembic migrations, applied on startup. Databases from before migrations are stamped at the baseline and
      upgraded; the `loan` table is rebuilt so a loan can be a book or a movie.
- [x] `Movie` and `WatchStatus` (want / watched), with a movies API like the books one. One entry per movie (unique
      TMDB id). `formats` lists every format we have (a combo pack can be Blu-ray + 4K + digital).
- [x] Lookups through the backend, so the TMDB key stays secret: barcode → UPCitemdb product name → cleaned title →
      TMDB search; title search; details (directors, runtime, genres, poster).
- [x] Posters saved on the Pi next to the book covers (`movie-<id>-M.jpg`), with the same retries.
- [x] Movies page (the shelf code is shared with the books page in `shelf.js`) and Add a movie page.
- [x] Movies on the kiosk: scans starting 978/979 are books, other 12/13-digit codes are movie barcodes; title
      search covers both. Digital-only copies can't be lent. Loans page and emails handle both.
- Later: movies added without a barcode can't be found by scanning until one is added on the Edit page.
- [x] Editions: each edition has its own ISBN, so it's its own book (own cover, read status and loans). An optional
      `edition` note ("Folio Society, 2015", prefilled from Open Library's publisher and year) shows on tiles, in the
      pop-up and in kiosk search results, and is searchable.

### 4. Electron + kiosk
- [ ] Package the frontend in Electron for desktop.
- [ ] Full-screen kiosk mode with large touch targets.
- [ ] Deploy to a Pi with a touchscreen (ARM64 build, autostart on boot).

### 5. Later ideas
- Stats
- Upload our own photo for books Open Library has no cover for
- Automated backups (the whole data folder: database and covers)
