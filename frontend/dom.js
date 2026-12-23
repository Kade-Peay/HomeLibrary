// Small helper for building HTML elements safely.
//
//   el('p', { class: 'note' }, 'Hello ', el('strong', {}, name))
//
// Text children become text nodes, so a book title like "<b>" shows up as literal text
// instead of being treated as HTML. Use this instead of innerHTML for anything with data in it.
export function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs)) {
        if (value === null || value === undefined || value === false) continue;
        if (key === 'class') node.className = value;
        else if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
        else node.setAttribute(key, value === true ? '' : value);
    }
    for (const child of children.flat()) {
        if (child !== null && child !== undefined && child !== false) node.append(child);
    }
    return node;
}

// Replace a node's contents. Like node.replaceChildren(), but skips null/false/undefined (which
// replaceChildren would show as the text "null") and flattens arrays, the same way el() does.
export function setChildren(node, ...children) {
    node.replaceChildren(...children.flat(Infinity).filter(c => c !== null && c !== undefined && c !== false));
}
