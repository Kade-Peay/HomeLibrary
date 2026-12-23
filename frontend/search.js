// Matching books against what someone typed (or scanned) into a search box.

// Lowercase and strip accents, so "bronte" finds "Brontë".
function fold(text) {
    return String(text ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
}

// "978-0-441-17271-9" → "9780441172719". Returns null if it doesn't look like (part of) an ISBN.
export function asIsbn(query) {
    const compact = query.replace(/[\s-]/g, '').toUpperCase();
    return /^\d{4,}X?$/.test(compact) ? compact : null;
}

// True if the book matches. ISBN-looking queries match the ISBN; anything else matches title and authors,
// with every word required somewhere ("tolkien hobbit" finds The Hobbit).
export function matchesSearch(book, query) {
    const isbn = asIsbn(query);
    if (isbn) return (book.isbn ?? '').includes(isbn);
    const haystack = fold([book.title, ...(book.authors ?? [])].join(' '));
    return fold(query).split(/\s+/).filter(Boolean).every(word => haystack.includes(word));
}
