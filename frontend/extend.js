import { extendLoan, getExtendInfo } from './api.js';
import { longDate } from './dates.js';
import { el, setChildren } from './dom.js';

// Opened from the link in a borrower's reminder email: extend.html?token=...

document.addEventListener('DOMContentLoaded', async function () {
    const errorElement = document.getElementById('error');
    const info = document.getElementById('loan-info');
    const button = document.getElementById('extend-button');
    const token = new URLSearchParams(window.location.search).get('token');

    function showError(message) {
        errorElement.style.display = message ? 'block' : 'none';
        errorElement.textContent = message ?? '';
    }

    function show(loan, justExtended = false) {
        const left = `${loan.extensions_left} extension${loan.extensions_left === 1 ? '' : 's'} left`;
        setChildren(info, 
            justExtended
                ? el('p', { class: 'due-line' }, 'Done! ', el('strong', {}, loan.book_title), ' is now due on ',
                    el('strong', {}, longDate(loan.due_at)), '.')
                : el('p', { class: 'due-line' }, `Hi ${loan.borrower_name}, `, el('strong', {}, loan.book_title),
                    loan.status === 'returned' ? ' has been returned.' : [' is due on ', el('strong', {}, longDate(loan.due_at)), '.']),
            loan.status !== 'returned' ? el('p', { class: 'hint' }, left) : null,
            !justExtended && loan.message ? el('p', { class: 'hint' }, loan.message) : null,
        );
        button.hidden = justExtended || !loan.can_extend;
    }

    if (!token) {
        setChildren(info, el('p', { class: 'hint' }, 'Open this page from the link in your reminder email.'));
        return;
    }

    try {
        show(await getExtendInfo(token));
    } catch (error) {
        setChildren(info);
        showError(error.message);
    }

    button.addEventListener('click', async () => {
        button.disabled = true;
        try {
            show(await extendLoan(token), true);
        } catch (error) {
            showError(error.message);
        } finally {
            button.disabled = false;
        }
    });
});
