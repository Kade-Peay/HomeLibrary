export const READ_STATUS_LABELS = {
    want: 'Want to read',
    reading: 'Reading',
    read: 'Read',
};

// Short icons for the badges on grid tiles.
export const READ_STATUS_ICONS = {
    want: '☆',
    reading: '📖',
    read: '✓',
};

export default class Book {
    // Built from the backend's book JSON. authors and genres are arrays.
    constructor({
        id, isbn, title, authors = [], genres = [], pages = null, edition = null, cover_url = null, no_cover = false, ownership = 'owned', added_at = null,
    }) {
        this.id = id;
        this.isbn = isbn;
        this.title = title;
        this.authors = authors;
        this.genres = genres;
        this.pages = pages;
        this.edition = edition;
        this.cover_url = cover_url;
        this.noCover = no_cover;
        this.ownership = ownership;
        this.addedAt = added_at ? new Date(added_at) : null;
    }

    // The cover image URL in the given size (S, M or L), or null when the book has no cover (show a placeholder).
    // Usually our server's saved copy (/api/covers/12-M.jpg?v=...). Until it's saved, Open Library's cover
    // for the ISBN; default=false makes Open Library return an error instead of a blank image when there's none.
    coverUrl(size = 'M') {
        if (this.noCover) return null;
        if (this.cover_url) {
            return this.cover_url.replace(/-[SML]\.jpg(\?.*)?$/, `-${size}.jpg$1`);
        }
        return `https://covers.openlibrary.org/b/isbn/${this.isbn}-${size}.jpg?default=false`;
    }

    getInfo() {
        return `isbn: ${this.isbn} ${this.title} by ${this.authors.join(', ')}, ${this.genres.join(', ')}, ${this.pages} pages`;
    }
}
