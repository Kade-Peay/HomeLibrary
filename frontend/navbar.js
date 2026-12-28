import { getCurrentUser, getKioskStatus, logout } from './api.js';
import { el } from './dom.js';

const template = document.getElementById("topnav");

// Small bookshelf logo next to the name.
const LOGO = `
    <svg viewBox="0 0 40 40" aria-hidden="true">
        <rect x="4" y="8" width="7" height="26" rx="1" fill="#6b4423"/>
        <rect x="12" y="5" width="6" height="29" rx="1" fill="#2f4858"/>
        <rect x="19" y="10" width="7" height="24" rx="1" fill="#5b3a55"/>
        <rect x="27" y="7" width="5" height="27" rx="1" transform="rotate(8 29 20)" fill="#7a5c3e"/>
        <rect x="2" y="34" width="36" height="3" rx="1" fill="#4a2e17"/>
    </svg>`;

template.innerHTML = `
    <header class="site-header">
        <a class="wordmark" href="index.html">
            ${LOGO}
            <span>Sam &amp; Kade's Library<small>Est. 2023 · Home collection</small></span>
        </a>
        <nav class="nav">
            <a id="home" href="index.html">Books</a>
            <a id="movies" href="movies.html">Movies</a>
            <a id="add_page" href="add_page.html" hidden>Add a book</a>
            <a id="add_movie" href="add_movie.html" hidden>Add a movie</a>
            <a id="check_out_list" href="check_out.html">Check out</a>
            <a id="loans_page" href="loans.html" hidden>Loans</a>
            <span id="account" class="account"></span>
        </nav>
    </header>
    <hr class="header-rule">
`;

document.body.insertBefore(template.content, template);

// Highlight the link for the current page, matched by filename ("/" means index.html).
const currentPage = window.location.pathname.split("/").pop() || "index.html";

function highlightActive() {
    document.querySelectorAll(".nav > a").forEach(link => {
        if (link.getAttribute("href") === currentPage) {
            link.classList.add("active");
        }
    });
}

// Admins see "Add a book", "Add a movie", "Loans" and a log out link; visitors see "Log in". A kiosk device is labelled.
Promise.all([getCurrentUser(), getKioskStatus().catch(() => ({ kiosk: null }))])
    .then(([user, { kiosk }]) => {
        const account = document.getElementById("account");
        if (kiosk) {
            account.append(el("span", { class: "kiosk-label" }, `Kiosk: ${kiosk}`), " · ");
        }
        if (user) {
            document.getElementById("add_page").hidden = false;
            document.getElementById("add_movie").hidden = false;
            document.getElementById("loans_page").hidden = false;
            account.append(
                user.name,
                " · ",
                el("a", {
                    href: "#",
                    onclick: async event => {
                        event.preventDefault();
                        await logout();
                        window.location.href = "index.html";
                    },
                }, "Log out"),
            );
        } else {
            const next = encodeURIComponent(currentPage + window.location.search);
            account.append(el("a", { href: `login.html?next=${next}` }, "Log in"));
        }
    })
    .catch(error => console.error("Couldn't check login:", error))
    .finally(highlightActive);
