// Every request to the backend goes through this file.
//
// API_BASE is '' on the web: requests use relative paths and nginx routes /api/... to the backend.
// The Electron app will set this to the full site URL (e.g. 'https://<library-domain>').
export const API_BASE = '';

export class ApiError extends Error {
    constructor(status, message) {
        super(message);
        this.status = status;
    }
}

// Turn FastAPI's error body into one readable sentence.
function describeError(detail) {
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) {
        // Validation errors: [{loc: [...], msg: "Value error, ISBN must be 10 or 13 digits"}, ...]
        return detail.map(d => String(d.msg).replace(/^Value error, /, '')).join('; ');
    }
    return null;
}

async function request(method, path, body) {
    const options = { method, headers: {}, credentials: 'same-origin' };
    if (body !== undefined) {
        options.headers['Content-Type'] = 'application/json';
        options.body = JSON.stringify(body);
    }

    const response = await fetch(`${API_BASE}${path}`, options);
    if (!response.ok) {
        let message = null;
        try {
            message = describeError((await response.json()).detail);
        } catch {
            // Body wasn't JSON; fall back to the status code.
        }
        throw new ApiError(response.status, message || `HTTP error! Status: ${response.status}`);
    }
    return response.status === 204 ? null : response.json();
}

// ---------- Books (reading is public; changes need an admin login) ----------

export const getBooks = () => request('GET', '/api/books');
export const getBook = id => request('GET', `/api/books/${id}`);
export const createBook = book => request('POST', '/api/books', book);
export const updateBook = (id, changes) => request('PATCH', `/api/books/${id}`, changes);
export const deleteBook = id => request('DELETE', `/api/books/${id}`);

// ---------- Read status (public to view, admins can change) ----------

export const getReadStatuses = () => request('GET', '/api/read-statuses');
// Any admin can set anyone's status. status: 'want' | 'reading' | 'read' | null (null clears it)
export const setReadStatus = (bookId, userId, status) =>
    request('PUT', `/api/books/${bookId}/read-status/${userId}`, { status });
// The admins ({id, name}), for the read-status dropdowns. Admin only.
export const getUsers = () => request('GET', '/api/users');

// ---------- Loans ----------

// Admins and kiosk devices: {isbn, borrower_name, borrower_email} -> {book_title, borrower_name, due_at, ...}
export const checkOut = loan => request('POST', '/api/loans', loan);
// Public: [{book_id, due_at}] for every book that's out (no borrower details).
export const getOnLoan = () => request('GET', '/api/on-loan');
// Admin: every loan, open ones first.
export const getLoans = () => request('GET', '/api/loans');
export const returnLoan = id => request('POST', `/api/loans/${id}/return`);
// Borrowers, from the link in their reminder email.
export const getExtendInfo = token => request('GET', `/api/loans/extend?token=${encodeURIComponent(token)}`);
export const extendLoan = token => request('POST', '/api/loans/extend', { token });

// ---------- Kiosk devices ----------

// {kiosk: name} if this browser is a kiosk, else {kiosk: null}.
export const getKioskStatus = () => request('GET', '/api/kiosk');
export const makeThisDeviceAKiosk = name => request('POST', '/api/kiosk', { name });
export const stopBeingAKiosk = () => request('DELETE', '/api/kiosk');
export const getKiosks = () => request('GET', '/api/kiosks');
export const revokeKiosk = id => request('DELETE', `/api/kiosks/${id}`);

// ---------- Login ----------

export const login = (email, password) => request('POST', '/api/auth/login', { email, password });
export const logout = () => request('POST', '/api/auth/logout');

let currentUserPromise = null;

// The logged-in admin ({id, name, email}), or null for visitors.
// Cached, so the navbar and the page share a single request.
export function getCurrentUser() {
    if (!currentUserPromise) {
        currentUserPromise = request('GET', '/api/auth/me').catch(error => {
            if (error instanceof ApiError && error.status === 401) return null;
            throw error;
        });
    }
    return currentUserPromise;
}
