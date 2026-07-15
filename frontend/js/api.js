/**
 * Healthcare Appointment Manager — API Helper
 * Centralized fetch wrapper with JWT authentication and toast notifications.
 */

const API_BASE = '/api';

// --- Token Management ---
function getToken() {
    return localStorage.getItem('auth_token');
}

function setToken(token) {
    localStorage.setItem('auth_token', token);
}

function removeToken() {
    localStorage.removeItem('auth_token');
    localStorage.removeItem('user_data');
}

function getUser() {
    const data = localStorage.getItem('user_data');
    return data ? JSON.parse(data) : null;
}

function setUser(user) {
    localStorage.setItem('user_data', JSON.stringify(user));
}

// --- Auth Check ---
function requireAuth(allowedRoles = []) {
    const token = getToken();
    const user = getUser();

    if (!token || !user) {
        window.location.href = '/login.html';
        return false;
    }

    if (allowedRoles.length > 0 && !allowedRoles.includes(user.role)) {
        window.location.href = '/login.html';
        return false;
    }

    return true;
}

function redirectToDashboard(user) {
    switch (user.role) {
        case 'admin':
            window.location.href = '/admin/dashboard.html';
            break;
        case 'doctor':
            window.location.href = '/doctor/dashboard.html';
            break;
        case 'patient':
            window.location.href = '/patient/dashboard.html';
            break;
        default:
            window.location.href = '/login.html';
    }
}

// --- API Fetch Wrapper ---
async function apiRequest(endpoint, options = {}) {
    const url = `${API_BASE}${endpoint}`;
    const token = getToken();

    const headers = {
        'Content-Type': 'application/json',
        ...(token && { 'Authorization': `Bearer ${token}` }),
        ...options.headers
    };

    try {
        const response = await fetch(url, {
            ...options,
            headers
        });

        const data = await response.json();

        if (response.status === 401) {
            removeToken();
            window.location.href = '/login.html';
            return { error: 'Session expired' };
        }

        if (!response.ok) {
            return { error: data.error || 'An error occurred', status: response.status };
        }

        return data;
    } catch (err) {
        console.error('API request failed:', err);
        return { error: 'Network error. Please try again.' };
    }
}

// Shorthand methods
async function apiGet(endpoint) {
    return apiRequest(endpoint, { method: 'GET' });
}

async function apiPost(endpoint, body) {
    return apiRequest(endpoint, {
        method: 'POST',
        body: JSON.stringify(body)
    });
}

async function apiPut(endpoint, body) {
    return apiRequest(endpoint, {
        method: 'PUT',
        body: JSON.stringify(body)
    });
}

async function apiDelete(endpoint) {
    return apiRequest(endpoint, { method: 'DELETE' });
}

// --- Toast Notifications ---
function showToast(message, type = 'info') {
    let container = document.getElementById('toast-container');
    if (!container) {
        container = document.createElement('div');
        container.id = 'toast-container';
        container.className = 'toast-container';
        document.body.appendChild(container);
    }

    const icons = {
        success: '✅',
        error: '❌',
        info: 'ℹ️',
        warning: '⚠️'
    };

    const toast = document.createElement('div');
    toast.className = `toast toast-${type}`;
    toast.innerHTML = `<span>${icons[type] || ''}</span> ${message}`;
    container.appendChild(toast);

    setTimeout(() => {
        toast.remove();
    }, 5000);
}

// --- Utility Functions ---
function formatDate(dateStr) {
    if (!dateStr) return 'N/A';
    const d = new Date(dateStr + 'T00:00:00');
    return d.toLocaleDateString('en-IN', { weekday: 'short', year: 'numeric', month: 'short', day: 'numeric' });
}

function formatTime(timeStr) {
    if (!timeStr) return 'N/A';
    const [h, m] = timeStr.split(':').map(Number);
    const ampm = h >= 12 ? 'PM' : 'AM';
    const hour = h % 12 || 12;
    return `${hour}:${m.toString().padStart(2, '0')} ${ampm}`;
}

function formatDateTime(dtStr) {
    if (!dtStr) return 'N/A';
    const d = new Date(dtStr);
    return d.toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' });
}

function getStatusBadge(status) {
    const classes = {
        'booked': 'status-booked',
        'completed': 'status-completed',
        'cancelled': 'status-cancelled',
        'rescheduled': 'badge-amber'
    };
    return `<span class="badge ${classes[status] || 'badge-blue'}">${status.charAt(0).toUpperCase() + status.slice(1)}</span>`;
}

function getUrgencyBadge(level) {
    if (!level) return '<span class="badge badge-blue">Not Assessed</span>';
    const classes = {
        'Low': 'urgency-low',
        'Medium': 'urgency-medium',
        'High': 'urgency-high'
    };
    return `<span class="badge ${classes[level] || 'badge-blue'}">${level}</span>`;
}

function getInitials(name) {
    if (!name) return '?';
    return name.split(' ').map(n => n[0]).join('').toUpperCase().slice(0, 2);
}

// --- Loading State ---
function showLoading(elementId) {
    const el = document.getElementById(elementId);
    if (el) {
        el.innerHTML = `
            <div style="text-align: center; padding: 40px;">
                <div class="spinner" style="margin: 0 auto 16px;"></div>
                <p style="color: var(--text-muted);">Loading...</p>
            </div>
        `;
    }
}

function showEmpty(elementId, message = 'No data found', icon = '📭') {
    const el = document.getElementById(elementId);
    if (el) {
        el.innerHTML = `
            <div class="empty-state">
                <div class="empty-icon">${icon}</div>
                <h3>${message}</h3>
            </div>
        `;
    }
}

// --- Setup Navbar ---
function setupNavbar() {
    const user = getUser();
    if (!user) return;

    const userNameEl = document.getElementById('user-name');
    const userAvatarEl = document.getElementById('user-avatar');

    if (userNameEl) userNameEl.textContent = user.name;
    if (userAvatarEl) userAvatarEl.textContent = getInitials(user.name);

    const logoutBtn = document.getElementById('logout-btn');
    if (logoutBtn) {
        logoutBtn.addEventListener('click', (e) => {
            e.preventDefault();
            removeToken();
            window.location.href = '/login.html';
        });
    }
}
