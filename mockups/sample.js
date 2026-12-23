// Fills a mockup's shelf with the same sample books, so the three options compare like for like.
// Static design preview only; not used by the real site.
const BOOKS = [
    ['9780441172719', 'Dune', 'Frank Herbert', { K: 'read', S: 'reading' }],
    ['9780756404741', 'The Name of the Wind', 'Patrick Rothfuss', { K: 'read' }],
    ['9780593135204', 'Project Hail Mary', 'Andy Weir', { S: 'want' }, 'loan'],
    ['9780316556347', 'Circe', 'Madeline Miller', { S: 'read', K: 'want' }],
    ['9781649374042', 'Fourth Wing', 'Rebecca Yarros', { S: 'reading' }],
    ['9780007458424', 'The Hobbit', 'J.R.R. Tolkien', { K: 'read', S: 'read' }],
    ['9799999999990', 'Our Handmade Zine', 'Kade, Sam', {}],
    ['9780553418026', 'The Martian', 'Andy Weir', { K: 'read' }],
    ['9780765311788', 'Mistborn: The Final Empire', 'Brandon Sanderson', {}],
    ['9780399590504', 'Educated', 'Tara Westover', { S: 'read' }],
    ['9781451673319', 'Fahrenheit 451', 'Ray Bradbury', { K: 'reading' }],
    ['9780141439518', 'Pride and Prejudice', 'Jane Austen', { S: 'read' }],
    ['9780525559474', 'The Midnight Library', 'Matt Haig', { K: 'want' }],
];
const ICONS = { want: '☆', reading: '📖', read: '✓' };
const LABELS = { want: 'Want to read', reading: 'Reading', read: 'Read' };
const NAMES = { K: 'Kade', S: 'Sam' };
const SPINES = getComputedStyle(document.documentElement).getPropertyValue('--spine-colors').split(',').map(s => s.trim());

function el(tag, cls, ...children) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    node.append(...children.filter(Boolean));
    return node;
}

document.querySelectorAll('[data-shelf]').forEach(shelf => {
    BOOKS.forEach(([isbn, title, author, statuses, loan], i) => {
        const img = document.createElement('img');
        img.className = 'cover-img';
        img.alt = `Cover of ${title}`;
        img.src = `https://covers.openlibrary.org/b/isbn/${isbn}-M.jpg?default=false`;
        img.onerror = () => img.replaceWith(el('div', 'spine', el('span', '', title)));

        const badges = el('div', 'badges', ...Object.entries(statuses).map(([who, s]) => {
            const b = el('span', `badge badge-${s}`, `${who} ${ICONS[s]}`);
            b.title = `${NAMES[who]}: ${LABELS[s]}`;
            return b;
        }));

        const cover = el('div', 'tile-cover', img, badges, loan ? el('div', 'loan-tag', 'On loan') : null);
        shelf.append(el('button', 'tile', cover, el('div', 'tile-title', title), el('div', 'tile-author', author)));
        if (!SPINES[0]) return;
        cover.style.setProperty('--spine', SPINES[i % SPINES.length]);
    });
});
