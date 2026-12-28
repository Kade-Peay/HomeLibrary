import Book from './Book.js';
import { createBook, getBook, getBooks, getCurrentUser, getReadStatuses, getUsers, setReadStatus, updateBook } from './api.js';
import { el, setChildren } from './dom.js';
import { lookupIsbn } from './openLibrary.js';
import { statusSelect } from './readStatus.js';

// Add mode:  add_page.html          scan/type ISBN → Open Library lookup → check details → save → next scan
// Edit mode: add_page.html?id=12    the same form, filled with an existing book

document.addEventListener('DOMContentLoaded', async function () {
    const errorElement = document.getElementById('error');
    const statusElement = document.getElementById('status');
    const isbnForm = document.getElementById('isbn-form');
    const isbnInput = document.getElementById('isbn-input');
    const bookForm = document.getElementById('book-form');
    const coverPreview = document.getElementById('cover-preview');

    const editId = new URLSearchParams(window.location.search).get('id');
    let knownBooks = []; // used to warn about duplicates before looking anything up

    function setStatus(...content) {
        setChildren(statusElement, ...content);
    }

    function showError(message) {
        errorElement.style.display = message ? 'block' : 'none';
        errorElement.textContent = message ?? '';
    }

    const user = await getCurrentUser().catch(() => null);
    if (!user) {
        const next = encodeURIComponent('add_page.html' + window.location.search);
        document.getElementById('login-link').href = `login.html?next=${next}`;
        document.getElementById('login-required').hidden = false;
        return;
    }
    document.getElementById('editor').hidden = false;

    // ---------- Read status for each person ----------
    // One dropdown per admin, so you can set both people's statuses while cataloguing, without switching logins.

    const users = await getUsers().catch(() => []);
    let savedStatuses = {}; // userId -> status as stored on the server ('' / missing = not set)

    setChildren(document.getElementById('read-status-selects'), ...users.map(person =>
        el('label', { class: 'read-status' }, `${person.name}: `,
            statusSelect({ name: `status-${person.id}`, label: `${person.name}'s read status` }))));
    document.getElementById('read-status-fields').hidden = users.length === 0;

    function fillStatuses() {
        for (const person of users) {
            bookForm.elements[`status-${person.id}`].value = savedStatuses[person.id] ?? '';
        }
    }

    // Send only the statuses that changed.
    async function saveStatuses(bookId) {
        for (const person of users) {
            const status = bookForm.elements[`status-${person.id}`].value || null;
            if (status !== (savedStatuses[person.id] ?? null)) {
                await setReadStatus(bookId, person.id, status);
            }
        }
    }

    // ---------- Filling and reading the details form ----------

    function fillForm(data) {
        const fields = bookForm.elements;
        fields.isbn.value = data.isbn ?? '';
        fields.title.value = data.title ?? '';
        fields.authors.value = (data.authors ?? []).join(', ');
        fields.genres.value = (data.genres ?? []).join(', ');
        fields.pages.value = data.pages ?? '';
        fields.edition.value = data.edition ?? '';
        fields.cover_url.value = data.cover_url ?? '';
        fields.ownership.value = data.ownership ?? 'owned';
        fillStatuses();
        updateCover();
        bookForm.hidden = false;
    }

    function readForm() {
        const fields = bookForm.elements;
        const splitList = text => text.split(',').map(s => s.trim()).filter(Boolean);
        return {
            isbn: fields.isbn.value.trim(),
            title: fields.title.value.trim(),
            authors: splitList(fields.authors.value),
            genres: splitList(fields.genres.value),
            pages: fields.pages.value ? Number(fields.pages.value) : null,
            edition: fields.edition.value.trim() || null,
            cover_url: fields.cover_url.value || null,
            ownership: fields.ownership.value,
        };
    }

    function updateCover() {
        const { isbn, cover_url } = readForm();
        coverPreview.hidden = !isbn && !cover_url;
        if (!coverPreview.hidden) {
            coverPreview.src = new Book({ isbn, cover_url }).coverUrl();
        }
    }
    bookForm.elements.isbn.addEventListener('change', updateCover);
    // No cover on Open Library: hide the preview instead of showing a broken image.
    coverPreview.addEventListener('error', () => { coverPreview.hidden = true; });

    function resetForNextBook() {
        bookForm.reset();
        bookForm.hidden = true;
        isbnForm.reset();
        isbnInput.focus();
    }

    // ---------- Edit mode ----------

    if (editId) {
        document.getElementById('heading').textContent = 'Edit book';
        document.title = "Edit book · Sam & Kade's Library";
        isbnForm.hidden = true;
        try {
            const [book, statuses] = await Promise.all([getBook(editId), getReadStatuses()]);
            savedStatuses = Object.fromEntries(
                statuses.filter(s => s.book_id === book.id).map(s => [s.user_id, s.status]));
            fillForm(book);
        } catch (error) {
            showError(`Couldn't load that book: ${error.message}`);
        }
    } else {
        knownBooks = (await getBooks().catch(() => [])).map(data => new Book(data));
        isbnInput.focus();
    }

    // ---------- Step 1: ISBN lookup ----------

    isbnForm.addEventListener('submit', async event => {
        event.preventDefault();
        showError(null);
        const isbn = isbnInput.value.replace(/[\s-]/g, '').toUpperCase();

        const existing = knownBooks.find(b => b.isbn === isbn);
        if (existing) {
            setStatus(`Already in the library: ${existing.title}. `,
                el('a', { href: `add_page.html?id=${existing.id}` }, 'Edit it'));
            isbnInput.select();
            return;
        }

        setStatus('Looking up on Open Library...');
        try {
            const found = await lookupIsbn(isbn);
            if (found) {
                fillForm({ ...found, ownership: 'owned' });
                setStatus(`Found "${found.title}". Check the details, then press Enter or Save.`);
                // Focus Save so the next Enter (or a second scan-and-Enter workflow) saves straight away.
                document.getElementById('save-button').focus();
            } else {
                fillForm({ isbn });
                setStatus("Open Library doesn't know this ISBN. Fill in the details yourself.");
                bookForm.elements.title.focus();
            }
        } catch (error) {
            fillForm({ isbn });
            setStatus('Open Library lookup failed. You can still fill in the details yourself.');
            console.error(error);
            bookForm.elements.title.focus();
        }
    });

    document.getElementById('manual-button').addEventListener('click', () => {
        showError(null);
        fillForm({ isbn: isbnInput.value.trim() });
        setStatus('Fill in the details, then Save.');
        bookForm.elements.title.focus();
    });

    // ---------- Step 2: save ----------

    bookForm.addEventListener('submit', async event => {
        event.preventDefault();
        showError(null);
        const book = readForm();

        try {
            if (editId) {
                await updateBook(editId, book);
                await saveStatuses(Number(editId));
                window.location.href = 'index.html';
                return;
            }
            const saved = new Book(await createBook(book));
            knownBooks.push(saved);
            try {
                await saveStatuses(saved.id);
                setStatus(`Added "${saved.title}". Ready for the next book.`);
            } catch (error) {
                showError(`Added "${saved.title}", but couldn't save the read status: ${error.message}`);
            }
            resetForNextBook();
        } catch (error) {
            showError(`Couldn't save: ${error.message}`);
        }
    });

    document.getElementById('cancel-button').addEventListener('click', () => {
        if (editId) {
            window.location.href = 'index.html';
        } else {
            setStatus('');
            resetForNextBook();
        }
    });
});
