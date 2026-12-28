import { READ_STATUS_ICONS, READ_STATUS_LABELS } from './Book.js';
import { el } from './dom.js';

// A status dropdown ("— Not set", "☆ Want to read", "📖 Reading", "✓ Read").
// Used in the pop-ups and on the Add/Edit pages. value: one of the status keys, or '' (not set).
// Movies pass their own labels and icons (want / watched).
export function statusSelect({ name, label, value = '', onchange, labels = READ_STATUS_LABELS, icons = READ_STATUS_ICONS }) {
    return el('select', { name, 'aria-label': label, onchange },
        el('option', { value: '' }, '— Not set'),
        Object.entries(labels).map(([status, text]) =>
            el('option', { value: status, selected: value === status }, `${icons[status]} ${text}`)),
    );
}
