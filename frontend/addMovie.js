import {
    createMovie, getCurrentUser, getMovie, getMovieDetails, getMovies, getUsers, getWatchStatuses,
    lookupMovieBarcode, searchMovies, setWatchStatus, updateMovie,
} from './api.js';
import { el, setChildren } from './dom.js';
import Movie, { WATCH_STATUS_ICONS, WATCH_STATUS_LABELS } from './Movie.js';
import { statusSelect } from './readStatus.js';

// Add mode:  add_movie.html         scan the barcode (or type a title) → pick the movie → check details → save
// Edit mode: add_movie.html?id=12   the same form, filled with an existing movie
//
// A scanned barcode is looked up through our server (UPCitemdb, then TMDB). If that misses, search by title.

const isBarcode = text => /^\d{12,13}$/.test(text.replace(/[\s-]/g, ''));

document.addEventListener('DOMContentLoaded', async function () {
    const errorElement = document.getElementById('error');
    const statusElement = document.getElementById('status');
    const lookupForm = document.getElementById('lookup-form');
    const lookupInput = document.getElementById('lookup-input');
    const candidatesElement = document.getElementById('candidates');
    const movieForm = document.getElementById('movie-form');
    const coverPreview = document.getElementById('cover-preview');

    const editId = new URLSearchParams(window.location.search).get('id');
    let knownMovies = []; // used to warn about duplicates before saving
    let scanned = null;   // {upc, formats} from the last barcode lookup, carried into the form

    function setStatus(...content) {
        setChildren(statusElement, ...content);
    }

    function showError(message) {
        errorElement.style.display = message ? 'block' : 'none';
        errorElement.textContent = message ?? '';
    }

    function showCandidates(...children) {
        candidatesElement.hidden = children.length === 0;
        setChildren(candidatesElement, ...children);
    }

    const user = await getCurrentUser().catch(() => null);
    if (!user) {
        const next = encodeURIComponent('add_movie.html' + window.location.search);
        document.getElementById('login-link').href = `login.html?next=${next}`;
        document.getElementById('login-required').hidden = false;
        return;
    }
    document.getElementById('editor').hidden = false;

    // ---------- Watch status for each person ----------

    const users = await getUsers().catch(() => []);
    let savedStatuses = {}; // userId -> status as stored on the server

    setChildren(document.getElementById('watch-status-selects'), ...users.map(person =>
        el('label', { class: 'read-status' }, `${person.name}: `,
            statusSelect({
                name: `status-${person.id}`, label: `${person.name}'s watch status`,
                labels: WATCH_STATUS_LABELS, icons: WATCH_STATUS_ICONS,
            }))));
    document.getElementById('watch-status-fields').hidden = users.length === 0;

    function fillStatuses() {
        for (const person of users) {
            movieForm.elements[`status-${person.id}`].value = savedStatuses[person.id] ?? '';
        }
    }

    // Send only the statuses that changed.
    async function saveStatuses(movieId) {
        for (const person of users) {
            const status = movieForm.elements[`status-${person.id}`].value || null;
            if (status !== (savedStatuses[person.id] ?? null)) {
                await setWatchStatus(movieId, person.id, status);
            }
        }
    }

    // ---------- Filling and reading the details form ----------

    function fillForm(data) {
        const fields = movieForm.elements;
        fields.title.value = data.title ?? '';
        fields.directors.value = (data.directors ?? []).join(', ');
        fields.year.value = data.year ?? '';
        fields.runtime_minutes.value = data.runtime_minutes ?? '';
        fields.genres.value = (data.genres ?? []).join(', ');
        const formats = new Set(data.formats ?? []);
        for (const box of movieForm.querySelectorAll('input[name=formats]')) box.checked = formats.has(box.value);
        fields.upc.value = data.upc ?? '';
        fields.ownership.value = data.ownership ?? 'owned';
        fields.tmdb_id.value = data.tmdb_id ?? '';
        fields.cover_url.value = data.cover_url ?? '';
        fillStatuses();
        updateCover();
        movieForm.hidden = false;
    }

    function readForm() {
        const fields = movieForm.elements;
        const splitList = text => text.split(',').map(s => s.trim()).filter(Boolean);
        const number = field => field.value ? Number(field.value) : null;
        return {
            title: fields.title.value.trim(),
            directors: splitList(fields.directors.value),
            year: number(fields.year),
            runtime_minutes: number(fields.runtime_minutes),
            genres: splitList(fields.genres.value),
            formats: [...movieForm.querySelectorAll('input[name=formats]:checked')].map(box => box.value),
            upc: fields.upc.value.replace(/[\s-]/g, '') || null,
            ownership: fields.ownership.value,
            tmdb_id: number(fields.tmdb_id),
            cover_url: fields.cover_url.value || null,
        };
    }

    function updateCover() {
        const src = new Movie(readForm()).coverUrl('M');
        coverPreview.hidden = !src;
        if (src) coverPreview.src = src;
    }
    coverPreview.addEventListener('error', () => { coverPreview.hidden = true; });

    function resetForNextMovie() {
        movieForm.reset();
        movieForm.hidden = true;
        lookupForm.reset();
        showCandidates();
        scanned = null;
        lookupInput.focus();
    }

    // ---------- Edit mode ----------

    if (editId) {
        document.getElementById('heading').textContent = 'Edit movie';
        document.title = "Edit movie · Sam & Kade's Library";
        lookupForm.hidden = true;
        try {
            const [movie, statuses] = await Promise.all([getMovie(editId), getWatchStatuses()]);
            savedStatuses = Object.fromEntries(
                statuses.filter(s => s.movie_id === movie.id).map(s => [s.user_id, s.status]));
            fillForm(movie);
        } catch (error) {
            showError(`Couldn't load that movie: ${error.message}`);
        }
    } else {
        knownMovies = (await getMovies().catch(() => [])).map(data => new Movie(data));
        lookupInput.focus();
    }

    function alreadyHave(movie) {
        setStatus(`Already in the library: ${movie.title}. `,
            el('a', { href: `add_movie.html?id=${movie.id}` }, 'Edit it'));
    }

    // ---------- Step 1: barcode or title → candidates ----------

    function candidateRow(candidate) {
        const have = knownMovies.find(m => m.tmdbId === candidate.tmdb_id);
        return el('button', { type: 'button', class: 'match', onclick: () => choose(candidate) },
            candidate.poster_thumb
                ? el('img', { class: 'match-cover', src: candidate.poster_thumb, alt: '' })
                : el('span', { class: 'match-cover' }),
            el('span', { class: 'match-text' },
                el('span', { class: 'match-title' }, candidate.title),
                el('span', { class: 'match-author' }, candidate.year ?? 'Year unknown'),
            ),
            have ? el('span', { class: 'match-note' }, 'Already in the library') : null,
        );
    }

    function listCandidates(candidates, intro) {
        showCandidates(
            el('p', { class: 'hint' }, intro),
            ...candidates.map(candidateRow),
            el('p', { class: 'hint' }, 'Not here? Try a different title, or enter the details manually.'),
        );
        candidatesElement.querySelector('.match')?.focus();
    }

    async function titleSearch(query) {
        setStatus(`Searching TMDB for "${query}"...`);
        const candidates = await searchMovies(query);
        if (candidates.length === 0) {
            setStatus(`TMDB has nothing called "${query}". Try fewer words, or enter the details manually.`);
            return;
        }
        setStatus('');
        listCandidates(candidates, 'Which one?');
    }

    lookupForm.addEventListener('submit', async event => {
        event.preventDefault();
        showError(null);
        showCandidates();
        const query = lookupInput.value.trim();

        try {
            if (!isBarcode(query)) {
                scanned = null;
                await titleSearch(query);
                return;
            }

            const upc = query.replace(/[\s-]/g, '');
            const existing = knownMovies.find(m => m.upc === upc);
            if (existing) {
                alreadyHave(existing);
                lookupInput.select();
                return;
            }

            setStatus('Looking up the barcode...');
            const result = await lookupMovieBarcode(upc);
            scanned = { upc: result.upc, formats: result.guessed_formats };
            if (result.candidates.length) {
                setStatus(`The barcode says "${result.product_title}".`);
                listCandidates(result.candidates, 'Which movie is it?');
            } else {
                setStatus(result.message);
                // Swap the barcode for whatever title we got, so a quick edit + Enter searches by title.
                lookupInput.value = result.search_title ?? '';
                lookupInput.focus();
            }
        } catch (error) {
            setStatus('');
            showError(error.message);
        }
    });

    async function choose(candidate) {
        showError(null);
        const have = knownMovies.find(m => m.tmdbId === candidate.tmdb_id);
        if (have) {
            alreadyHave(have);
            return;
        }
        setStatus(`Getting the details for "${candidate.title}"...`);
        try {
            const details = await getMovieDetails(candidate.tmdb_id);
            showCandidates();
            fillForm({ ...details, upc: scanned?.upc, formats: scanned?.formats ?? [], ownership: 'owned' });
            setStatus(`Found "${details.title}". Tick the formats we have, check the details, then press Enter or Save.`);
            document.getElementById('save-button').focus();
        } catch (error) {
            setStatus('');
            showError(error.message);
        }
    }

    document.getElementById('manual-button').addEventListener('click', () => {
        showError(null);
        showCandidates();
        const query = lookupInput.value.trim();
        fillForm(isBarcode(query) ? { upc: query, formats: scanned?.formats } : { title: query });
        setStatus('Fill in the details, then Save.');
        movieForm.elements.title.focus();
    });

    // ---------- Step 2: save ----------

    movieForm.addEventListener('submit', async event => {
        event.preventDefault();
        showError(null);
        const movie = readForm();

        try {
            if (editId) {
                await updateMovie(editId, movie);
                await saveStatuses(Number(editId));
                window.location.href = 'movies.html';
                return;
            }
            const saved = new Movie(await createMovie(movie));
            knownMovies.push(saved);
            try {
                await saveStatuses(saved.id);
                setStatus(`Added "${saved.title}". Ready for the next movie.`);
            } catch (error) {
                showError(`Added "${saved.title}", but couldn't save the watch status: ${error.message}`);
            }
            resetForNextMovie();
        } catch (error) {
            showError(`Couldn't save: ${error.message}`);
        }
    });

    document.getElementById('cancel-button').addEventListener('click', () => {
        if (editId) {
            window.location.href = 'movies.html';
        } else {
            setStatus('');
            resetForNextMovie();
        }
    });
});
