import Book from './Book.js';
import {
    checkOut, getBooks, getCurrentUser, getKioskStatus, getMovies, getOnLoan, makeThisDeviceAKiosk, stopBeingAKiosk,
} from './api.js';
import { longDate } from './dates.js';
import { el, setChildren } from './dom.js';
import Movie, { FORMAT_LABELS } from './Movie.js';
import { matchesMovie, matchesSearch, scannedCode } from './search.js';

// Check out: scan the book or movie (or search by title) → enter name + email → done (and reset for the next person).
// Works for admins and for kiosk devices. On a kiosk the page uses big, touch-friendly sizes.

const RESET_AFTER_MS = 20000; // kiosk: go back to the start this long after a checkout

document.addEventListener('DOMContentLoaded', async function () {
    const errorElement = document.getElementById('error');
    const scanStep = document.getElementById('scan-step');
    const borrowerStep = document.getElementById('borrower-step');
    const doneStep = document.getElementById('done-step');
    const isbnInput = document.getElementById('isbn-input');

    let chosen = null; // the Book or Movie being borrowed
    let resetTimer = null;

    function showError(message) {
        errorElement.style.display = message ? 'block' : 'none';
        errorElement.textContent = message ?? '';
    }

    const [user, { kiosk }] = await Promise.all([
        getCurrentUser().catch(() => null),
        getKioskStatus().catch(() => ({ kiosk: null })),
    ]);

    if (!user && !kiosk) {
        document.getElementById('not-allowed').hidden = false;
        return;
    }
    document.getElementById('checkout').hidden = false;
    if (kiosk) document.body.classList.add('kiosk');
    if (user) setUpKioskPanel();

    // ---------- Step 1: which book ----------

    function showStep(step) {
        for (const s of [scanStep, borrowerStep, doneStep]) s.hidden = s !== step;
    }

    function startOver() {
        clearTimeout(resetTimer);
        chosen = null;
        scanStep.reset();
        borrowerStep.reset();
        showMatches();
        showError(null);
        showStep(scanStep);
        isbnInput.focus();
    }

    const matchesElement = document.getElementById('matches');

    function showMatches(...children) {
        matchesElement.hidden = children.length === 0;
        setChildren(matchesElement, ...children);
    }

    // Everything on our shelves that can be borrowed, books and movies together.
    async function loadShelves() {
        const [books, movies, onLoan] = await Promise.all([getBooks(), getMovies(), getOnLoan()]);
        return {
            items: [...books.map(b => new Book(b)), ...movies.map(m => new Movie(m))],
            onLoan,
        };
    }

    const isMovie = item => item instanceof Movie;
    const subtitle = item => isMovie(item)
        ? [item.year, FORMAT_LABELS[item.format]].filter(Boolean).join(' · ')
        : [item.authors.join(', '), item.edition].filter(Boolean).join(' · ');
    const isOut = (item, onLoan) => onLoan.some(l => isMovie(item) ? l.movie_id === item.id : l.book_id === item.id);

    // Why this item can't be borrowed right now, or null if it can.
    function unavailableReason(item, onLoan) {
        if (item.ownership === 'wishlist') return `"${item.title}" is on our wishlist, not on our shelves.`;
        if (isMovie(item) && item.format === 'digital') return `"${item.title}" is a digital copy, so it can't be lent.`;
        if (isOut(item, onLoan)) return `"${item.title}" is already checked out.`;
        return null;
    }

    function choose(item) {
        chosen = item;
        showMatches();
        setChildren(document.getElementById('chosen-book'),
            item.coverUrl('M') && el('img', { class: 'chosen-cover', src: item.coverUrl('M'), alt: '',
                onerror: e => { e.target.hidden = true; } }),
            el('div', {},
                el('div', { class: 'chosen-title' }, item.title),
                el('div', { class: 'chosen-author' }, subtitle(item)),
            ),
        );
        showStep(borrowerStep);
        borrowerStep.elements.borrower_name.focus();
    }

    // A small cover, or an empty space the same size so the rows stay lined up.
    function coverOrGap(src, className) {
        if (!src) return el('span', { class: className });
        return el('img', { class: className, src, alt: '', onerror: e => { e.target.style.visibility = 'hidden'; } });
    }

    // A tappable row for one search result (greyed out if it can't be borrowed right now).
    function matchRow(item, onLoan) {
        const reason = unavailableReason(item, onLoan);
        const note = isOut(item, onLoan) ? 'Checked out' : reason ? 'Not for lending' : null;
        return el('button', { type: 'button', class: 'match', disabled: Boolean(reason), onclick: () => choose(item) },
            coverOrGap(item.coverUrl('S'), 'match-cover'),
            el('span', { class: 'match-text' },
                el('span', { class: 'match-title' }, item.title),
                el('span', { class: 'match-author' }, subtitle(item)),
            ),
            note ? el('span', { class: 'match-note' }, note) : null,
        );
    }

    scanStep.addEventListener('submit', async event => {
        event.preventDefault();
        showError(null);
        showMatches();
        const query = isbnInput.value.trim();
        try {
            // Check the item up front, so nobody types their details for something they can't take.
            const { items, onLoan } = await loadShelves();

            // A scanned (or typed) barcode: go straight to that book or movie.
            const scan = scannedCode(query);
            const exact = scan && items.find(i => scan.kind === 'movie' ? i.upc === scan.code : i.isbn === scan.code);
            if (exact) {
                const reason = unavailableReason(exact, onLoan);
                if (!reason) return choose(exact);
                showError(reason);
            } else {
                // Otherwise, search titles, authors and directors among what's on our shelves.
                const matches = items
                    .filter(i => i.ownership === 'owned' && (isMovie(i) ? matchesMovie(i, query) : matchesSearch(i, query)))
                    .sort((a, b) => a.title.localeCompare(b.title));
                const available = matches.filter(i => !unavailableReason(i, onLoan));
                if (matches.length === 1 && available.length === 1) return choose(matches[0]);
                if (matches.length === 0) {
                    showError(scan
                        ? "That isn't in our library. Check the barcode, or ask Sam or Kade."
                        : `We couldn't find "${query}" on our shelves. Try fewer words, or scan the barcode.`);
                } else if (available.length === 0 && matches.length === 1) {
                    showError(unavailableReason(matches[0], onLoan));
                } else {
                    showMatches(
                        el('p', { class: 'hint' }, 'Which one?'),
                        ...matches.slice(0, 8).map(i => matchRow(i, onLoan)),
                        matches.length > 8 ? el('p', { class: 'hint' }, 'More match. Try adding a word.') : null,
                    );
                    return;
                }
            }
        } catch (error) {
            showError(`Something went wrong: ${error.message}`);
        }
        isbnInput.select();
    });

    document.getElementById('back-button').addEventListener('click', startOver);

    // ---------- Step 2: who's borrowing ----------

    borrowerStep.addEventListener('submit', async event => {
        event.preventDefault();
        showError(null);
        try {
            const receipt = await checkOut({
                [isMovie(chosen) ? 'movie_id' : 'book_id']: chosen.id,
                borrower_name: borrowerStep.elements.borrower_name.value,
                borrower_email: borrowerStep.elements.borrower_email.value,
            });
            setChildren(document.getElementById('done-message'), 
                el('h2', { class: 'form-title' }, `Enjoy ${receipt.item_title}, ${receipt.borrower_name}!`),
                el('p', { class: 'due-line' }, 'Please bring it back by ', el('strong', {}, longDate(receipt.due_at)), '.'),
                el('p', { class: 'hint' }, "We've emailed you a confirmation, and we'll send a reminder a week before it's due."),
            );
            showStep(doneStep);
            document.getElementById('done-button').focus();
            if (kiosk) resetTimer = setTimeout(startOver, RESET_AFTER_MS);
        } catch (error) {
            showError(error.message);
        }
    });

    // ---------- Step 3: done ----------

    document.getElementById('done-button').addEventListener('click', startOver);

    startOver();

    // ---------- Admins: kiosk mode for this device ----------

    function setUpKioskPanel() {
        document.getElementById('kiosk-setup').hidden = false;
        if (kiosk) {
            document.getElementById('kiosk-on').hidden = false;
            document.getElementById('kiosk-on-text').textContent =
                `This device is the "${kiosk}" kiosk. Anyone using it can check books and movies out, even after you log out.`;
        } else {
            document.getElementById('kiosk-off').hidden = false;
        }

        document.getElementById('kiosk-form').addEventListener('submit', async event => {
            event.preventDefault();
            try {
                await makeThisDeviceAKiosk(event.target.elements.name.value);
                window.location.reload();
            } catch (error) {
                showError(`Couldn't set up the kiosk: ${error.message}`);
            }
        });

        document.getElementById('kiosk-stop').addEventListener('click', async () => {
            if (!confirm('Turn off kiosk mode on this device? It will no longer be able to check books out.')) return;
            try {
                await stopBeingAKiosk();
                window.location.reload();
            } catch (error) {
                showError(`Couldn't turn off kiosk mode: ${error.message}`);
            }
        });
    }
});
