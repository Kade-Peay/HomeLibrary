import Book, { READ_STATUS_ICONS, READ_STATUS_LABELS } from './Book.js'
import { deleteBook, getBooks, getCurrentUser, getLoans, getOnLoan, getReadStatuses, getUsers, setReadStatus } from './api.js'
import { longDate } from './dates.js'
import { statusSelect } from './readStatus.js'
import { el, setChildren } from './dom.js'
import { matchesSearch } from './search.js'

const SORT_STORAGE_KEY = 'homelibrary.sort';

// Each sort option compares two books. Ties fall back to title so the order is stable.
// Date ties fall back to id (insertion order): JS dates only keep milliseconds, so books added in one batch can tie.
const byTitle = (a, b) => a.title.localeCompare(b.title, undefined, { sensitivity: 'base' });
const lastName = book => (book.authors[0] ?? '').trim().split(/\s+/).pop().toLowerCase();
const SORTS = {
    'added-desc': (a, b) => (b.addedAt ?? 0) - (a.addedAt ?? 0) || b.id - a.id,
    'added-asc': (a, b) => (a.addedAt ?? 0) - (b.addedAt ?? 0) || a.id - b.id,
    'title': byTitle,
    // Books with no author go last.
    'author': (a, b) => (!lastName(a) - !lastName(b)) || lastName(a).localeCompare(lastName(b)) || byTitle(a, b),
};

// Spine colors for books without a cover, picked from the title so each book keeps its color.
// Muted bookshop tones; no green/yellow/red, which are reserved for loan status.
const SPINE_COLORS = ['#5b3a55', '#2f4858', '#6b4423', '#44546a', '#7a5c3e', '#3f4e4f'];
function spineColor(title) {
    let hash = 0;
    for (const char of title) hash = (hash * 31 + char.codePointAt(0)) >>> 0;
    return SPINE_COLORS[hash % SPINE_COLORS.length];
}

// Main application
document.addEventListener('DOMContentLoaded', async function () {
    const loadingElement = document.getElementById('loading');
    const errorElement = document.getElementById('error');
    const emptyElement = document.getElementById('empty');
    const sortSelect = document.getElementById('sort-select');
    const dialog = document.getElementById('book-dialog');
    const dialogBody = document.getElementById('dialog-body');

    // Page state: re-rendered whenever the sort, a status, or the list of books changes.
    let books = [];
    let statuses = [];
    let user = null;
    let users = []; // the admins, for the status dropdowns (only loaded when logged in)
    let onLoan = new Map(); // book id -> open loan ({due_at}, plus borrower_name for admins)

    function showError(message) {
        errorElement.style.display = 'block';
        errorElement.textContent = message;
    }

    function statusesFor(book) {
        return statuses.filter(s => s.book_id === book.id).sort((a, b) => a.user_name.localeCompare(b.user_name));
    }

    // ---------- Sorting ----------

    const savedSort = localStorage.getItem(SORT_STORAGE_KEY);
    if (savedSort in SORTS) sortSelect.value = savedSort;
    sortSelect.addEventListener('change', () => {
        localStorage.setItem(SORT_STORAGE_KEY, sortSelect.value);
        render();
    });

    // ---------- Searching ----------

    const searchInput = document.getElementById('search-input');
    searchInput.addEventListener('input', render);

    // ---------- Grid ----------

    function render() {
        const query = searchInput.value.trim();
        const sorted = books.filter(b => matchesSearch(b, query)).sort(SORTS[sortSelect.value]);
        const owned = sorted.filter(b => b.ownership === 'owned');
        const wishlist = sorted.filter(b => b.ownership === 'wishlist');
        // With no matches at all, keep the Library section up so the search box stays put.
        fillShelf('owned', owned, sorted.length === 0 && books.length > 0);
        fillShelf('wishlist', wishlist);

        // The search and sort controls sit in the first visible section's heading row.
        const toolbar = document.getElementById('toolbar');
        // Only move it when it has to: moving the element takes keyboard focus out of the search box.
        const header = document.getElementById(owned.length || !wishlist.length ? 'ownedHeader' : 'wishlistHeader');
        if (toolbar.parentElement !== header) {
            const hadFocus = toolbar.contains(document.activeElement);
            header.append(toolbar);
            if (hadFocus) searchInput.focus();
        }
        toolbar.hidden = books.length < 2;
        emptyElement.hidden = sorted.length > 0;
        if (books.length === 0) {
            setChildren(emptyElement, 
                'No books in the library yet.',
                user ? el('div', {}, el('a', { class: 'btn', href: 'add_page.html' }, 'Add your first book')) : null,
            );
        } else if (sorted.length === 0) {
            setChildren(emptyElement, `No books match "${query}".`);
        }
    }

    function fillShelf(name, shelfBooks, keepVisible = false) {
        document.getElementById(`${name}Section`).hidden = shelfBooks.length === 0 && !keepVisible;
        document.getElementById(`${name}Count`).textContent =
            `${shelfBooks.length} ${shelfBooks.length === 1 ? 'book' : 'books'}`;
        setChildren(document.getElementById(`${name}List`), ...shelfBooks.map(bookTile));
    }

    // A cover image, or a colored "spine" with the title when there's no cover.
    function cover(book, size) {
        const spine = el('div', { class: 'spine', style: `background-color: ${spineColor(book.title)}` },
            el('span', {}, book.title));
        const src = book.coverUrl(size);
        if (!src) return spine;
        const img = el('img', {
            class: 'cover-img',
            src,
            alt: `Cover of ${book.title}`,
            loading: 'lazy',
            onerror: () => img.replaceWith(spine),
        });
        return img;
    }

    function badges(book) {
        return el('div', { class: 'badges' },
            statusesFor(book).map(s => el('span', {
                class: `badge badge-${s.status}`,
                title: `${s.user_name}: ${READ_STATUS_LABELS[s.status]}`,
            }, `${s.user_name[0]} ${READ_STATUS_ICONS[s.status]}`)),
        );
    }

    function bookTile(book) {
        return el('button', {
            class: 'tile',
            type: 'button',
            'data-book-id': book.id,
            onclick: () => openDetails(book),
        },
            el('div', { class: 'tile-cover' }, cover(book, 'M'), badges(book),
                onLoan.has(book.id) ? el('div', { class: 'loan-tag' }, 'On loan') : null),
            el('div', { class: 'tile-title' }, book.title),
            el('div', { class: 'tile-author' }, book.authors.join(', ')),
        );
    }

    // ---------- Details pop-up ----------

    let openBook = null;

    function openDetails(book) {
        openBook = book;
        fillDetails(book);
        dialog.showModal();
    }

    function fillDetails(book) {
        setChildren(dialogBody, 
            el('div', { class: 'details' },
                el('div', { class: 'details-cover' }, cover(book, 'L')),
                el('div', { class: 'details-info' },
                    el('h2', { id: 'dialog-title', class: 'details-title' }, book.title),
                    book.authors.length ? el('p', { class: 'details-by' }, `by ${book.authors.join(', ')}`) : null,
                    el('dl', { class: 'meta' },
                        metaRow('Genres', book.genres.join(', ')),
                        metaRow('Pages', book.pages),
                        metaRow('ISBN', book.isbn),
                        metaRow('Shelf', book.ownership === 'wishlist' ? 'Wishlist' : 'Our library'),
                        metaRow('Availability', availability(book)),
                    ),
                    readStatusSection(book),
                    user ? adminActions(book) : null,
                ),
            ),
        );
    }

    function availability(book) {
        if (book.ownership === 'wishlist') return null;
        const loan = onLoan.get(book.id);
        if (!loan) return 'On the shelf';
        const who = loan.borrower_name ? ` to ${loan.borrower_name}` : '';
        return `On loan${who}, due back ${longDate(loan.due_at)}`;
    }

    function metaRow(label, value) {
        if (value === null || value === undefined || value === '') return null;
        return [el('dt', {}, label), el('dd', {}, String(value))];
    }

    // Visitors see each person's status as text. Logged-in admins get a dropdown for every person,
    // so either of you can set both statuses without switching logins.
    function readStatusSection(book) {
        const bookStatuses = statusesFor(book);
        let lines;

        if (user) {
            lines = users.map(person => {
                const current = bookStatuses.find(s => s.user_id === person.id);
                const select = statusSelect({
                    label: `${person.name}'s read status for ${book.title}`,
                    value: current?.status ?? '',
                    onchange: async () => {
                        const status = select.value || null;
                        try {
                            await setReadStatus(book.id, person.id, status);
                            statuses = statuses.filter(s => !(s.book_id === book.id && s.user_id === person.id));
                            if (status) statuses.push({ book_id: book.id, user_id: person.id, user_name: person.name, status });
                            render(); // refresh the tile badges behind the pop-up
                        } catch (error) {
                            showError(`Couldn't save read status: ${error.message}`);
                        }
                    },
                });
                return el('label', { class: 'read-status' }, `${person.name}: `, select);
            });
        } else {
            lines = bookStatuses.map(s =>
                el('span', { class: 'read-status' }, `${s.user_name}: ${READ_STATUS_ICONS[s.status]} ${READ_STATUS_LABELS[s.status]}`));
        }

        if (lines.length === 0) return null;
        return el('div', { class: 'read-statuses' },
            el('span', { class: 'label' }, 'Read status'),
            lines,
        );
    }

    function adminActions(book) {
        return el('div', { class: 'actions' },
            el('a', { class: 'btn', href: `add_page.html?id=${book.id}` }, 'Edit'),
            el('button', {
                class: 'btn btn-danger-quiet',
                type: 'button',
                onclick: async () => {
                    if (!confirm(`Delete "${book.title}" from the library?`)) return;
                    try {
                        await deleteBook(book.id);
                        books = books.filter(b => b.id !== book.id);
                        statuses = statuses.filter(s => s.book_id !== book.id);
                        dialog.close();
                        render();
                    } catch (error) {
                        showError(`Couldn't delete: ${error.message}`);
                    }
                },
            }, 'Delete'),
        );
    }

    document.getElementById('dialog-close').addEventListener('click', () => dialog.close());
    // Clicking the dimmed area outside the panel closes it too.
    dialog.addEventListener('click', event => {
        if (event.target === dialog) dialog.close();
    });
    // Put keyboard focus back on the tile that was opened.
    dialog.addEventListener('close', () => {
        if (openBook) document.querySelector(`.tile[data-book-id="${openBook.id}"]`)?.focus();
        openBook = null;
    });

    // ---------- Load ----------

    try {
        let bookData;
        [bookData, statuses, user] = await Promise.all([getBooks(), getReadStatuses(), getCurrentUser()]);
        books = bookData.map(data => new Book(data));
        if (user) users = await getUsers();
        // Admins see who has each book; visitors only see that it's out and when it's due back.
        const loans = user ? (await getLoans()).filter(l => l.status !== 'returned') : await getOnLoan();
        onLoan = new Map(loans.map(l => [l.book_id, l]));
        loadingElement.style.display = 'none';
        render();
    } catch (error) {
        loadingElement.style.display = 'none';
        showError(`Error loading books: ${error.message}`);
        console.error('Error loading books:', error);
    }
});
