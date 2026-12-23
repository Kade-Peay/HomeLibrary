import { READ_STATUS_ICONS, READ_STATUS_LABELS } from './Book.js';
import { el } from './dom.js';

// A read-status dropdown ("— Not set", "☆ Want to read", "📖 Reading", "✓ Read").
// Used in the book pop-up and on the Add/Edit page. value: 'want' | 'reading' | 'read' | '' (not set).
export function statusSelect({ name, label, value = '', onchange }) {
    return el('select', { name, 'aria-label': label, onchange },
        el('option', { value: '' }, '— Not set'),
        Object.entries(READ_STATUS_LABELS).map(([status, text]) =>
            el('option', { value: status, selected: value === status }, `${READ_STATUS_ICONS[status]} ${text}`)),
    );
}
