import Book from './Book.js';
import Movie from './Movie.js';
import { getCurrentUser, getKiosks, getLoans, returnLoan, revokeKiosk } from './api.js';
import { dueText, shortDate } from './dates.js';
import { el, setChildren } from './dom.js';

// Status pills always say what they mean in words, not just by color.
function statusLabel(loan) {
    if (loan.status === 'green') return 'On time';
    if (loan.status === 'red') return 'Overdue · no extensions left';
    return new Date(loan.due_at) < new Date() ? 'Overdue' : 'Due soon';
}

document.addEventListener('DOMContentLoaded', async function () {
    const errorElement = document.getElementById('error');

    function showError(message) {
        errorElement.style.display = message ? 'block' : 'none';
        errorElement.textContent = message ?? '';
    }

    const user = await getCurrentUser().catch(() => null);
    if (!user) {
        document.getElementById('login-required').hidden = false;
        return;
    }
    document.getElementById('loans-page').hidden = false;

    async function load() {
        try {
            const [loans, kiosks] = await Promise.all([getLoans(), getKiosks()]);
            render(loans, kiosks);
        } catch (error) {
            showError(`Couldn't load loans: ${error.message}`);
        }
    }

    function render(loans, kiosks) {
        const open = loans.filter(l => l.status !== 'returned');
        const history = loans.filter(l => l.status === 'returned');

        document.getElementById('open-count').textContent = `${open.length} ${open.length === 1 ? 'item' : 'items'}`;
        document.getElementById('history-count').textContent = `${history.length} returned`;

        setChildren(document.getElementById('open-loans'), 
            ...(open.length ? open.map(openLoanRow) : [el('p', { class: 'empty-line' }, 'Nothing is checked out right now.')]));
        setChildren(document.getElementById('history'), 
            ...(history.length ? history.map(historyRow) : [el('p', { class: 'empty-line' }, 'No returned loans yet.')]));
        setChildren(document.getElementById('kiosks'), 
            ...(kiosks.length ? kiosks.map(kioskRow) : [el('p', { class: 'empty-line' }, 'No kiosk devices set up.')]));
    }

    function thumb(loan) {
        const fields = { cover_url: loan.item_cover_url, no_cover: loan.item_no_cover, title: loan.item_title };
        const item = loan.item_kind === 'movie' ? new Movie(fields) : new Book({ ...fields, isbn: loan.item_code });
        const src = item.coverUrl('S');
        if (!src) return el('div', { class: 'loan-thumb' }); // keeps the row lined up
        return el('img', { class: 'loan-thumb', src, alt: '', onerror: e => { e.target.style.visibility = 'hidden'; } });
    }

    function openLoanRow(loan) {
        return el('div', { class: `loan-row loan-${loan.status}` },
            thumb(loan),
            el('div', { class: 'loan-main' },
                el('div', { class: 'loan-title' }, loan.item_title),
                el('div', { class: 'loan-borrower' },
                    `${loan.borrower_name} · `, el('a', { href: `mailto:${loan.borrower_email}` }, loan.borrower_email)),
                el('div', { class: 'loan-meta' },
                    `Borrowed ${shortDate(loan.borrowed_at)} · ${loan.extensions_used} of 3 extensions used · via ${loan.checked_out_by}`),
            ),
            el('div', { class: 'loan-due' },
                el('span', { class: `status-pill status-${loan.status}` }, statusLabel(loan)),
                el('div', {}, `Due ${shortDate(loan.due_at)}`),
                el('div', { class: 'loan-meta' }, dueText(loan.due_at)),
            ),
            el('button', {
                class: 'btn btn-quiet',
                type: 'button',
                onclick: async () => {
                    if (!confirm(`Mark "${loan.item_title}" as returned by ${loan.borrower_name}?`)) return;
                    try {
                        await returnLoan(loan.id);
                        await load();
                    } catch (error) {
                        showError(`Couldn't mark it returned: ${error.message}`);
                    }
                },
            }, 'Mark returned'),
        );
    }

    function historyRow(loan) {
        return el('div', { class: 'loan-row loan-returned' },
            thumb(loan),
            el('div', { class: 'loan-main' },
                el('div', { class: 'loan-title' }, loan.item_title),
                el('div', { class: 'loan-borrower' }, `${loan.borrower_name} · ${loan.borrower_email}`),
            ),
            el('div', { class: 'loan-due loan-meta' }, `${shortDate(loan.borrowed_at)} → ${shortDate(loan.returned_at)}`),
        );
    }

    function kioskRow(kiosk) {
        return el('div', { class: 'loan-row' },
            el('div', { class: 'loan-main' },
                el('div', { class: 'loan-title' }, kiosk.name),
                el('div', { class: 'loan-meta' },
                    `Set up by ${kiosk.created_by} on ${shortDate(kiosk.created_at)} · `,
                    kiosk.last_used_at ? `last checkout ${shortDate(kiosk.last_used_at)}` : 'not used yet'),
            ),
            el('button', {
                class: 'btn btn-danger-quiet',
                type: 'button',
                onclick: async () => {
                    if (!confirm(`Revoke "${kiosk.name}"? It will no longer be able to check books out.`)) return;
                    try {
                        await revokeKiosk(kiosk.id);
                        await load();
                    } catch (error) {
                        showError(`Couldn't revoke it: ${error.message}`);
                    }
                },
            }, 'Revoke'),
        );
    }

    await load();
});
