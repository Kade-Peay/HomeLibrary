import { login } from './api.js';

const form = document.getElementById('login-form');
const errorElement = document.getElementById('error');

// Only follow ?next= to one of our own pages (e.g. "add_page.html?id=3"), never to another site.
function nextPage() {
    const next = new URLSearchParams(window.location.search).get('next');
    return next && /^[\w-]+\.html(\?[\w=&%-]*)?$/.test(next) ? next : 'index.html';
}

form.addEventListener('submit', async event => {
    event.preventDefault();
    errorElement.style.display = 'none';
    try {
        await login(form.elements.email.value, form.elements.password.value);
        window.location.href = nextPage();
    } catch (error) {
        errorElement.style.display = 'block';
        errorElement.textContent = error.message;
        form.elements.password.select();
    }
});
