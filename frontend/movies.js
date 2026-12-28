import { getMovies, getWatchStatuses, deleteMovie, setWatchStatus } from './api.js'
import Movie, { FORMAT_LABELS, WATCH_STATUS_ICONS, WATCH_STATUS_LABELS } from './Movie.js'
import { matchesMovie } from './search.js'
import { ADDED_SORTS, byTitle, lastName, startShelf } from './shelf.js'

// The movies shelf (movies.html). The page itself lives in shelf.js, shared with the books page.
const director = movie => lastName(movie.directors[0]);

startShelf({
    noun: 'movie',
    plural: 'movies',
    addUrl: 'add_movie.html',
    sortStorageKey: 'homelibrary.movieSort',
    sorts: {
        ...ADDED_SORTS,
        // Newest first; movies with no year go last.
        'year': (a, b) => (!a.year - !b.year) || (b.year ?? 0) - (a.year ?? 0) || byTitle(a, b),
        'director': (a, b) => (!director(a) - !director(b)) || director(a).localeCompare(director(b)) || byTitle(a, b),
    },
    load: async () => (await getMovies()).map(data => new Movie(data)),
    loadStatuses: getWatchStatuses,
    setStatus: setWatchStatus,
    remove: deleteMovie,
    statusHeading: 'Watch status',
    statusLabels: WATCH_STATUS_LABELS,
    statusIcons: WATCH_STATUS_ICONS,
    matches: matchesMovie,
    subtitle: movie => [movie.year, FORMAT_LABELS[movie.format]].filter(Boolean).join(' · '),
    byline: movie => movie.directors.length ? `Directed by ${movie.directors.join(', ')}` : null,
    lendable: movie => movie.format !== 'digital',
    notLendableText: 'Digital copy (can\'t be lent)',
    metaRows: movie => [
        ['Year', movie.year],
        ['Runtime', movie.runtimeText()],
        ['Genres', movie.genres.join(', ')],
        ['Format', FORMAT_LABELS[movie.format]],
        ['Barcode', movie.upc],
    ],
});
