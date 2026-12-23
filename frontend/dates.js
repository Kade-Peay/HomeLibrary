// Date formatting shared by the pages.

const DAY = 24 * 60 * 60 * 1000;

// "Monday, January 19"
export function longDate(value) {
    return new Date(value).toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric' });
}

// "Jan 19"
export function shortDate(value) {
    return new Date(value).toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
}

// "due in 5 days", "due today", "3 days overdue"
export function dueText(value) {
    const days = Math.ceil((new Date(value) - Date.now()) / DAY);
    if (days > 1) return `due in ${days} days`;
    if (days === 1) return 'due tomorrow';
    if (days === 0) return 'due today';
    return `${-days} day${days === -1 ? '' : 's'} overdue`;
}
