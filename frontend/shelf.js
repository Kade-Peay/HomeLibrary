import { getCurrentUser, getLoans, getOnLoan, getUsers } from './api.js'
import { longDate } from './dates.js'
import { statusSelect } from './readStatus.js'
import { el, setChildren } from './dom.js'

// The shelf page (grid of covers, details pop-up, search, sort), shared by the books page (main.js) and the
// movies page (movies.js). Each passes a config object describing its items; see main.js for the fields.

// Spine colors for items without a cover, picked from the title so each one keeps its color.
// Muted bookshop tones; no green/yellow/red, which are reserved for loan status.
const SPINE_COLORS = ['#5b3a55', '#2f4858', '#6b4423', '#44546a', '#7a5c3e', '#3f4e4f'];
function spineColor(title) {
    let hash = 0;
    for (const char of title) hash = (hash * 31 + char.codePointAt(0)) >>> 0;
    return SPINE_COLORS[hash % SPINE_COLORS.length];
}

// Each sort option compares two items. Ties fall back to title so the order is stable.
// Date ties fall back to id (insertion order): JS dates only keep milliseconds, so items added in one batch can tie.
export const byTitle = (a, b) => a.title.localeCompare(b.title, undefined, { sensitivity: 'base' });
export const ADDED_SORTS = {
    'added-desc': (a, b) => (b.addedAt ?? 0) - (a.addedAt ?? 0) || b.id - a.id,
    'added-asc': (a, b) => (a.addedAt ?? 0) - (b.addedAt ?? 0) || a.id - b.id,
    'title': byTitle,
};

// "Frank Herbert" → "herbert", for sorting by last name.
export const lastName = name => (name ?? '').trim().split(/\s+/).pop().toLowerCase();

export function startShelf(config) {
    const { noun, plural } = config;
    const idKey = `${noun}_id`; // book_id or movie_id, in statuses and on-loan rows

    document.addEventListener('DOMContentLoaded', async function () {
        const loadingElement = document.getElementById('loading');
        const errorElement = document.getElementById('error');
        const emptyElement = document.getElementById('empty');
        const sortSelect = document.getElementById('sort-select');
        const dialog = document.getElementById('item-dialog');
        const dialogBody = document.getElementById('dialog-body');

        // Page state: re-rendered whenever the sort, a status, or the list of items changes.
        let items = [];
        let statuses = [];
        let user = null;
        let users = []; // the admins, for the status dropdowns (only loaded when logged in)
        let onLoan = new Map(); // item id -> open loan ({due_at}, plus borrower_name for admins)

        function showError(message) {
            errorElement.style.display = 'block';
            errorElement.textContent = message;
        }

        function statusesFor(item) {
            return statuses.filter(s => s[idKey] === item.id).sort((a, b) => a.user_name.localeCompare(b.user_name));
        }

        const count = n => `${n} ${n === 1 ? noun : plural}`;

        // ---------- Sorting ----------

        const savedSort = localStorage.getItem(config.sortStorageKey);
        if (savedSort in config.sorts) sortSelect.value = savedSort;
        sortSelect.addEventListener('change', () => {
            localStorage.setItem(config.sortStorageKey, sortSelect.value);
            render();
        });

        // ---------- Searching ----------

        const searchInput = document.getElementById('search-input');
        searchInput.addEventListener('input', render);

        // ---------- Grid ----------

        function render() {
            const query = searchInput.value.trim();
            const sorted = items.filter(i => config.matches(i, query)).sort(config.sorts[sortSelect.value]);
            const owned = sorted.filter(i => i.ownership === 'owned');
            const wishlist = sorted.filter(i => i.ownership === 'wishlist');
            // With no matches at all, keep the Library section up so the search box stays put.
            fillShelf('owned', owned, sorted.length === 0 && items.length > 0);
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
            toolbar.hidden = items.length < 2;
            emptyElement.hidden = sorted.length > 0;
            if (items.length === 0) {
                setChildren(emptyElement,
                    `No ${plural} in the library yet.`,
                    user ? el('div', {}, el('a', { class: 'btn', href: config.addUrl }, `Add your first ${noun}`)) : null,
                );
            } else if (sorted.length === 0) {
                setChildren(emptyElement, `No ${plural} match "${query}".`);
            }
        }

        function fillShelf(name, shelfItems, keepVisible = false) {
            document.getElementById(`${name}Section`).hidden = shelfItems.length === 0 && !keepVisible;
            document.getElementById(`${name}Count`).textContent = count(shelfItems.length);
            setChildren(document.getElementById(`${name}List`), ...shelfItems.map(tile));
        }

        // A cover image, or a colored "spine" with the title when there's no cover.
        function cover(item, size) {
            const spine = el('div', { class: 'spine', style: `background-color: ${spineColor(item.title)}` },
                el('span', {}, item.title));
            const src = item.coverUrl(size);
            if (!src) return spine;
            const img = el('img', {
                class: 'cover-img',
                src,
                alt: `Cover of ${item.title}`,
                loading: 'lazy',
                onerror: () => img.replaceWith(spine),
            });
            return img;
        }

        function badges(item) {
            return el('div', { class: 'badges' },
                statusesFor(item).map(s => el('span', {
                    class: `badge badge-${s.status}`,
                    title: `${s.user_name}: ${config.statusLabels[s.status]}`,
                }, `${s.user_name[0]} ${config.statusIcons[s.status]}`)),
            );
        }

        function tile(item) {
            return el('button', {
                class: 'tile',
                type: 'button',
                'data-item-id': item.id,
                onclick: () => openDetails(item),
            },
                el('div', { class: 'tile-cover' }, cover(item, 'M'), badges(item),
                    onLoan.has(item.id) ? el('div', { class: 'loan-tag' }, 'On loan') : null),
                el('div', { class: 'tile-title' }, item.title),
                el('div', { class: 'tile-author' }, config.subtitle(item)),
                config.tileNote?.(item) ? el('div', { class: 'tile-note' }, config.tileNote(item)) : null,
            );
        }

        // ---------- Details pop-up ----------

        let openItem = null;

        function openDetails(item) {
            openItem = item;
            fillDetails(item);
            dialog.showModal();
        }

        function fillDetails(item) {
            const byline = config.byline(item);
            setChildren(dialogBody,
                el('div', { class: 'details' },
                    el('div', { class: 'details-cover' }, cover(item, 'L')),
                    el('div', { class: 'details-info' },
                        el('h2', { id: 'dialog-title', class: 'details-title' }, item.title),
                        byline ? el('p', { class: 'details-by' }, byline) : null,
                        el('dl', { class: 'meta' },
                            config.metaRows(item).flatMap(([label, value]) => metaRow(label, value) ?? []),
                            metaRow('Shelf', item.ownership === 'wishlist' ? 'Wishlist' : 'Our library'),
                            metaRow('Availability', availability(item)),
                        ),
                        statusSection(item),
                        user ? adminActions(item) : null,
                    ),
                ),
            );
        }

        function availability(item) {
            if (item.ownership === 'wishlist') return null;
            const lendable = config.lendable?.(item) ?? true;
            if (!lendable) return config.notLendableText;
            const loan = onLoan.get(item.id);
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
        function statusSection(item) {
            const itemStatuses = statusesFor(item);
            const { statusLabels: labels, statusIcons: icons } = config;
            let lines;

            if (user) {
                lines = users.map(person => {
                    const current = itemStatuses.find(s => s.user_id === person.id);
                    const select = statusSelect({
                        label: `${person.name}'s ${config.statusHeading.toLowerCase()} for ${item.title}`,
                        value: current?.status ?? '',
                        labels,
                        icons,
                        onchange: async () => {
                            const status = select.value || null;
                            try {
                                await config.setStatus(item.id, person.id, status);
                                statuses = statuses.filter(s => !(s[idKey] === item.id && s.user_id === person.id));
                                if (status) statuses.push({ [idKey]: item.id, user_id: person.id, user_name: person.name, status });
                                render(); // refresh the tile badges behind the pop-up
                            } catch (error) {
                                showError(`Couldn't save the status: ${error.message}`);
                            }
                        },
                    });
                    return el('label', { class: 'read-status' }, `${person.name}: `, select);
                });
            } else {
                lines = itemStatuses.map(s =>
                    el('span', { class: 'read-status' }, `${s.user_name}: ${icons[s.status]} ${labels[s.status]}`));
            }

            if (lines.length === 0) return null;
            return el('div', { class: 'read-statuses' },
                el('span', { class: 'label' }, config.statusHeading),
                lines,
            );
        }

        function adminActions(item) {
            return el('div', { class: 'actions' },
                el('a', { class: 'btn', href: `${config.addUrl}?id=${item.id}` }, 'Edit'),
                el('button', {
                    class: 'btn btn-danger-quiet',
                    type: 'button',
                    onclick: async () => {
                        if (!confirm(`Delete "${item.title}" from the library?`)) return;
                        try {
                            await config.remove(item.id);
                            items = items.filter(i => i.id !== item.id);
                            statuses = statuses.filter(s => s[idKey] !== item.id);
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
            if (openItem) document.querySelector(`.tile[data-item-id="${openItem.id}"]`)?.focus();
            openItem = null;
        });

        // ---------- Load ----------

        try {
            [items, statuses, user] = await Promise.all([config.load(), config.loadStatuses(), getCurrentUser()]);
            if (user) users = await getUsers();
            // Admins see who has each item; visitors only see that it's out and when it's due back.
            if (user) {
                const loans = (await getLoans()).filter(l => l.status !== 'returned' && l.item_kind === noun);
                onLoan = new Map(loans.map(l => [l.item_id, l]));
            } else {
                const loans = (await getOnLoan()).filter(l => l[idKey] !== null);
                onLoan = new Map(loans.map(l => [l[idKey], l]));
            }
            loadingElement.style.display = 'none';
            render();
        } catch (error) {
            loadingElement.style.display = 'none';
            showError(`Error loading ${plural}: ${error.message}`);
            console.error(`Error loading ${plural}:`, error);
        }
    });
}
