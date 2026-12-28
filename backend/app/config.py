"""Settings, read from environment variables (the .env file in Docker). Defaults suit local development."""
import os
from datetime import timedelta
from zoneinfo import ZoneInfo

LIBRARY_NAME = "Sam & Kade's Library"

# Used to build links in emails, e.g. https://<library-domain>. No trailing slash.
SITE_URL = os.environ.get("SITE_URL", "http://localhost:8000").rstrip("/")

# Dates in emails are shown in this timezone (e.g. "America/Chicago"). Stored times are always UTC.
TIMEZONE = ZoneInfo(os.environ.get("TIMEZONE", "UTC"))

# Login and kiosk cookies are HTTPS-only, except on localhost. Set ALLOW_HTTP_LOGIN=true to allow logging in
# over plain http, e.g. http://watchlist.local:8080 on the home network before the domain and HTTPS are set up.
# Turn it back off once the site is on its HTTPS domain.
ALLOW_HTTP_LOGIN = os.environ.get("ALLOW_HTTP_LOGIN", "false").lower() == "true"

# Gmail sending. If either is missing, emails are printed to the server log instead of sent.
GMAIL_ADDRESS = os.environ.get("GMAIL_ADDRESS", "")
GMAIL_APP_PASSWORD = os.environ.get("GMAIL_APP_PASSWORD", "")

# Movie lookups (Add a movie page). A free TMDB key: themoviedb.org → Settings → API. Either the "API Key" or the
# longer "API Read Access Token" works. Without it, movies can still be added by hand.
TMDB_API_KEY = os.environ.get("TMDB_API_KEY", "")

# Loan rules
LOAN_LENGTH = timedelta(weeks=4)
EXTENSION_LENGTH = timedelta(weeks=1)
REMINDER_BEFORE_DUE = timedelta(weeks=1)   # loans turn yellow, and the borrower is emailed, this long before due
MAX_EXTENSIONS = 3

# How often the background job checks for loans that need an email. Set RUN_SCHEDULER=false to turn it off.
REMINDER_CHECK_MINUTES = int(os.environ.get("REMINDER_CHECK_MINUTES", "60"))
RUN_SCHEDULER = os.environ.get("RUN_SCHEDULER", "true").lower() == "true"
