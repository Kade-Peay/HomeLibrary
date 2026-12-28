// Matching books and movies against what someone typed (or scanned) into a search box.

// Lowercase and strip accents, so "bronte" finds "Brontë".
function fold(text) {
    return String(text ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
}

// "978-0-441-17271-9" → "9780441172719". Returns null if it doesn't look like (part of) an ISBN or barcode.
export function asIsbn(query) {
    const compact = query.replace(/[\s-]/g, '').toUpperCase();
    return /^\d{4,}X?$/.test(compact) ? compact : null;
}

// A full scanned code: ISBNs (books) start with 978 or 979; any other 12 or 13 digits is a movie's UPC/EAN.
// Returns {kind: 'book' | 'movie', code}, or null if it isn't a whole barcode.
export function scannedCode(query) {
    const code = asIsbn(query);
    if (!code) return null;
    if (/^97[89]\d{10}$/.test(code) || /^\d{9}[\dX]$/.test(code)) return { kind: 'book', code };
    if (/^\d{12,13}$/.test(code)) return { kind: 'movie', code };
    return null;
}

// Every word of the query has to appear somewhere in the text ("tolkien hobbit" finds The Hobbit).
function allWords(text, query) {
    const haystack = fold(text);
    return fold(query).split(/\s+/).filter(Boolean).every(word => haystack.includes(word));
}

// True if the book matches. ISBN-looking queries match the ISBN; anything else matches title, authors and
// edition ("dune folio").
export function matchesSearch(book, query) {
    const isbn = asIsbn(query);
    if (isbn) return (book.isbn ?? '').includes(isbn);
    return allWords([book.title, ...(book.authors ?? []), book.edition ?? ''].join(' '), query);
}

// True if the movie matches. Barcode-looking queries (5+ digits) match the barcode; anything else matches
// title, directors and year ("nolan 2010" finds Inception).
export function matchesMovie(movie, query) {
    const digits = query.replace(/[\s-]/g, '');
    if (/^\d{5,}$/.test(digits)) return (movie.upc ?? '').includes(digits);
    return allWords([movie.title, ...(movie.directors ?? []), movie.year ?? ''].join(' '), query);
}
