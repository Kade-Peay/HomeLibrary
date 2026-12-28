export const WATCH_STATUS_LABELS = {
    want: 'Want to watch',
    watched: 'Watched',
};

// Short icons for the badges on grid tiles.
export const WATCH_STATUS_ICONS = {
    want: '☆',
    watched: '✓',
};

export const FORMAT_LABELS = {
    dvd: 'DVD',
    bluray: 'Blu-ray',
    uhd4k: '4K Ultra HD',
    digital: 'Digital',
};

// TMDB poster widths for our small, medium and large sizes.
const TMDB_WIDTHS = { S: 'w154', M: 'w342', L: 'w780' };

export default class Movie {
    // Built from the backend's movie JSON. directors and genres are arrays.
    constructor({
        id, tmdb_id = null, upc = null, title, year = null, directors = [], genres = [], runtime_minutes = null,
        format = 'dvd', cover_url = null, no_cover = false, ownership = 'owned', added_at = null,
    }) {
        this.id = id;
        this.tmdbId = tmdb_id;
        this.upc = upc;
        this.title = title;
        this.year = year;
        this.directors = directors;
        this.genres = genres;
        this.runtime = runtime_minutes;
        this.format = format;
        this.cover_url = cover_url;
        this.noCover = no_cover;
        this.ownership = ownership;
        this.addedAt = added_at ? new Date(added_at) : null;
    }

    // The poster URL in the given size (S, M or L), or null when there's none (show a spine instead).
    // Usually our server's saved copy (/api/covers/movie-12-M.jpg?v=...); until it's saved, TMDB's.
    coverUrl(size = 'M') {
        if (this.noCover || !this.cover_url) return null;
        if (this.cover_url.startsWith('/api/covers/')) {
            return this.cover_url.replace(/-[SML]\.jpg(\?.*)?$/, `-${size}.jpg$1`);
        }
        return this.cover_url.replace(/\/t\/p\/[^/]+\//, `/t/p/${TMDB_WIDTHS[size]}/`);
    }

    // "2h 16m"
    runtimeText() {
        if (!this.runtime) return null;
        const hours = Math.floor(this.runtime / 60);
        const minutes = this.runtime % 60;
        return hours ? `${hours}h ${minutes}m` : `${minutes}m`;
    }
}
