import Book, { READ_STATUS_ICONS, READ_STATUS_LABELS } from './Book.js'
import { deleteBook, getBooks, getReadStatuses, setReadStatus } from './api.js'
import { matchesSearch } from './search.js'
import { ADDED_SORTS, byTitle, lastName, startShelf } from './shelf.js'

// The books shelf (index.html). The page itself lives in shelf.js, shared with the movies page.
const author = book => lastName(book.authors[0]);

startShelf({
    noun: 'book',
    plural: 'books',
    addUrl: 'add_page.html',
    sortStorageKey: 'homelibrary.sort',
    sorts: {
        ...ADDED_SORTS,
        // Books with no author go last.
        'author': (a, b) => (!author(a) - !author(b)) || author(a).localeCompare(author(b)) || byTitle(a, b),
    },
    load: async () => (await getBooks()).map(data => new Book(data)),
    loadStatuses: getReadStatuses,
    setStatus: setReadStatus,
    remove: deleteBook,
    statusHeading: 'Read status',
    statusLabels: READ_STATUS_LABELS,
    statusIcons: READ_STATUS_ICONS,
    matches: matchesSearch,
    subtitle: book => book.authors.join(', '),
    tileNote: book => book.edition, // tells editions of the same book apart
    byline: book => book.authors.length ? `by ${book.authors.join(', ')}` : null,
    metaRows: book => [
        ['Edition', book.edition],
        ['Genres', book.genres.join(', ')],
        ['Pages', book.pages],
        ['ISBN', book.isbn],
    ],
});
