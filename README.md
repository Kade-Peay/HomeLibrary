## Description

A library system for my books at home. I want to be able to have a list of books, be able to mark which ones I have in my home library, mark if they are lent out to friends, and etc. 

## Technologies

- **Frontend:** vanilla HTML/JS. Runs in the browser and is packaged with Electron as a desktop app and a shelf-side kiosk.
- **Backend:** Python (FastAPI) with SQLite, running in Docker on a home Raspberry Pi behind a Cloudflare Tunnel.

See [ROADMAP.md](ROADMAP.md) for the full plan, data model, and phases.

## Running locally

**Without Docker:** the backend serves the web pages too.
```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
FRONTEND_DIR=../frontend .venv/bin/uvicorn app.main:app --reload --port 8000
```
Open http://localhost:8000 for the site, or http://localhost:8000/api/docs for the interactive API docs.

**With Docker** (the same nginx + backend setup as the Pi):
```bash
docker compose -f docker-compose.dev.yml up --build
```
Open http://localhost:8080.

**Tests:** `cd backend && .venv/bin/python -m pytest`

**Admin accounts:** there's no sign-up page. Create each admin (or reset a password) from the `backend` folder:
```bash
.venv/bin/python -m app.create_user                                # locally
docker compose exec library-backend python -m app.create_user      # on the Pi, from ~/docker-sites
```

The database is `backend/data/library.db` and starts empty. To load the 5 placeholder books for testing, run
`.venv/bin/python -m app.seed` (it only works on an empty catalog). To start fresh, delete the database file.

**Covers** are downloaded from Open Library once, when a book is added, into `backend/data/covers/`, and served from
`/api/covers/` so visitors never hit Open Library's rate limit. Anything that fails (e.g. Open Library is down) is
retried by the hourly background job. To fetch missing covers right away: `.venv/bin/python -m app.covers`.
Back up `covers/` together with the database.

**Database changes** are Alembic migrations in `backend/app/migrations/versions/`. The server applies any new ones
when it starts, so deploying with `--build` is all it takes (back up `library.db` first). A database from before
migrations existed is recognised and upgraded in place, keeping its loans. To write a new migration after
changing `models.py`: `cd backend && .venv/bin/alembic revision --autogenerate -m "what changed"`, then read and
tidy the generated file.

## Movies

Movies have their own **Movies** page, and are added on **Add a movie**: scan the barcode on the case (or type a
title), pick the right movie, tick every format you have (a combo pack can be 4K + Blu-ray + digital; the
barcode's product name pre-ticks them), and save. They're lent through the kiosk with the same rules as books,
except digital-only copies, which can't be lent.

- **TMDB** (themoviedb.org) supplies the details and posters. Make a free account, go to Settings → API, and put
  either the API key or the API read access token in `.env` as `TMDB_API_KEY`. The key stays on the server: the
  page asks our backend, which asks TMDB. Without a key, movies can still be added by hand.
- **Barcodes** are looked up on UPCitemdb's free trial service (about 100 lookups a day, no key needed), which
  gives a product name like "The Matrix (Blu-ray, 1999)". That's cleaned up and searched on TMDB. When a barcode
  isn't found, search by title instead; the barcode is still saved, so the kiosk can find the movie by scanning.
- Posters are saved in `backend/data/covers/` (as `movie-<id>-M.jpg`) like book covers.
- The movie pages show TMDB's required credit: "This product uses the TMDB API but is not endorsed or certified
  by TMDB."

## Loans and email

Settings live in `.env` (copy `.env.example`). With no Gmail settings, emails are printed to the server log
instead of being sent, which is handy for testing.

**Sending real email through Gmail** (a separate Gmail account just for the library is a good idea):
1. Turn on 2-Step Verification for the Google account.
2. Go to Google Account → Security → **App passwords**, create one called "HomeLibrary", and copy the
   16-character password.
3. In `.env`, set `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD`, `SITE_URL` (the site's public address, used for the
   extend links) and `TIMEZONE`.

The server checks for loans that need a reminder or alert every hour. To run that check right away:
`.venv/bin/python -m app.reminders` (from `backend/`).

**Setting up the kiosk:** on the device by the shelves, log in, open **Check out**, and use
"Make this device a kiosk". After you log out, anyone using that device can check books and movies out, and do
nothing else. Revoke a device from the **Loans** page.

## Deploying to the Pi

There's no git remote, so the project is copied to the Pi (`pi@watchlist.local`, into `~/HomeLibrary`) over ssh:
```bash
deploy/push.sh --dry-run   # preview what will change
deploy/push.sh             # copy (frontend changes are live right away)
deploy/push.sh --build     # copy, then rebuild and restart the backend
```
It never copies `.env`, databases, covers or `.venv`, so the Pi's secrets and data are safe.

### First-time setup (home network, before the domain)

The library runs alongside Watchlist in `~/docker-sites`, sharing its nginx, on port **8080**:
`http://watchlist.local:8080`. Watchlist on port 80 is untouched.

1. **`.env`**: `cp ~/HomeLibrary/.env.example ~/HomeLibrary/.env && chmod 600 ~/HomeLibrary/.env`, then set
   `SITE_URL=http://watchlist.local:8080`, `ALLOW_HTTP_LOGIN=true` and `TIMEZONE` (Gmail settings optional).
2. **Back up** `docker-compose.yml` and `nginx/nginx.conf` (`cp file file.bak`).
3. **`docker-compose.yml`**: add the `library-backend` service, and on `nginx` add port `"8080:8080"`, the volume
   `../HomeLibrary/frontend:/usr/share/nginx/library:ro` and `library-backend` under `depends_on`:
   ```yaml
   library-backend:
     build:
       context: ../HomeLibrary/backend
     env_file:
       - ../HomeLibrary/.env
     volumes:
       - ./library-data:/app/data
     restart: unless-stopped
   ```
4. **`nginx/nginx.conf`**: add this server block (above the catch-all):
   ```nginx
   # ---- HomeLibrary (home network, port 8080) ----
   server {
       listen 8080;
       server_name _;

       root /usr/share/nginx/library;
       index index.html;

       location /api/ {
           proxy_pass http://library-backend:3000;
           proxy_http_version 1.1;
           proxy_set_header Host $host;
           proxy_set_header X-Real-IP $remote_addr;
           proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
           proxy_set_header X-Forwarded-Proto $scheme;
       }

       location / {
           add_header Cache-Control "no-cache";
           try_files $uri $uri/ /index.html;
       }
   }
   ```
5. **Start it**, backend first: nginx won't start if it can't find `library-backend`, and that would take Watchlist
   down too.
   ```bash
   mkdir -p ~/docker-sites/library-data
   cd ~/docker-sites
   docker compose config -q                       # checks the YAML; prints nothing if it's fine
   docker compose up -d --build library-backend
   docker compose logs library-backend            # look for "Application startup complete"
   docker compose up -d nginx                     # restarts nginx with port 8080 (Watchlist blips for a second)
   curl http://localhost:8080/api/health          # {"status":"ok"}
   ```
6. **Accounts**: `docker compose exec library-backend python -m app.create_user`, once for each of you.

When the domain is ready: change the server block to `listen 80;` with `server_name <domain> www.<domain>`,
remove the `8080` port, remove `ALLOW_HTTP_LOGIN` and set `SITE_URL=https://<domain>`, then follow the
Cloudflare steps in [ROADMAP.md](ROADMAP.md#deployment-conventions-match-the-pi-guide).
