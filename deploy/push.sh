#!/usr/bin/env bash
# Copy the project to the Pi over ssh (there's no git remote, so this replaces `git pull`).
#
#   deploy/push.sh            # sync files only
#   deploy/push.sh --dry-run  # show what would change, copy nothing
#   deploy/push.sh --build    # sync, then rebuild and restart the backend
#
# Goes to pi@watchlist.local unless you set PI_HOST=user@address.
#
# Frontend changes are live as soon as the files land (nginx serves them from a volume).
# Backend changes need --build.
#
# Never copied: the Pi's .env (secrets live only there), local databases, virtualenvs, caches, macOS ._* files.
# --delete removes files on the Pi that you deleted locally, but excluded paths are always left alone.

set -euo pipefail

: "${PI_HOST:=pi@watchlist.local}"
REMOTE_DIR="${REMOTE_DIR:-HomeLibrary}"   # relative to the Pi user's home, so ~/HomeLibrary
SITES_DIR="${SITES_DIR:-docker-sites}"    # ~/docker-sites, where the Pi's docker-compose.yml lives

DRY_RUN=""
BUILD=""
for arg in "$@"; do
    case "$arg" in
        --dry-run|-n) DRY_RUN="--dry-run" ;;
        --build)      BUILD=1 ;;
        *) echo "Unknown option: $arg" >&2; exit 1 ;;
    esac
done

# Always run from the project root, wherever the script is called from.
cd "$(dirname "$0")/.."

rsync -avz --delete $DRY_RUN \
    --exclude '.git/' \
    --exclude '.env' \
    --exclude '.venv/' \
    --exclude 'backend/data/' \
    --exclude '__pycache__/' \
    --exclude '.pytest_cache/' \
    --exclude '._*' \
    --exclude '.DS_Store' \
    ./ "$PI_HOST:$REMOTE_DIR/"

# Make everything readable, so nginx (a non-root user in its container) can serve the frontend.
# (macOS's rsync ignores --chmod, so fix permissions on the Pi instead.)
if [[ -z "$DRY_RUN" ]]; then
    ssh "$PI_HOST" "chmod -R go+rX ~/$REMOTE_DIR"
fi

if [[ -n "$BUILD" && -z "$DRY_RUN" ]]; then
    ssh "$PI_HOST" "cd ~/$SITES_DIR && docker compose up -d --build library-backend"
fi
