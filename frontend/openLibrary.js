// Look up a book's details on Open Library by ISBN (runs in the browser; Open Library allows this).

const MAX_GENRES = 5; // Open Library lists many "subjects"; keep the first few and let us edit them.

// Returns {isbn, title, authors, genres, pages, cover_url}, or null if Open Library doesn't know the ISBN.
export async function lookupIsbn(isbn) {
    const url = `https://openlibrary.org/api/books?bibkeys=ISBN:${encodeURIComponent(isbn)}&jscmd=data&format=json`;

    const response = await fetch(url);
    if (!response.ok) {
        throw new Error(`Open Library error! Status: ${response.status}`);
    }

    const data = (await response.json())[`ISBN:${isbn}`];
    if (!data) {
        return null;
    }

    return {
        isbn,
        title: data.title ?? '',
        authors: (data.authors ?? []).map(a => a.name),
        genres: (data.subjects ?? []).slice(0, MAX_GENRES).map(s => s.name),
        pages: data.number_of_pages ?? null,
        cover_url: data.cover?.medium ?? null,
    };
}
