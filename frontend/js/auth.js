/**
 * Healthcare Appointment Manager — Auth Module
 * Handles login and registration form logic.
 */

document.addEventListener('DOMContentLoaded', () => {
    // Check if already logged in
    const token = getToken();
    const user = getUser();
    if (token && user) {
        redirectToDashboard(user);
        return;
    }

    // Login form handler
    const loginForm = document.getElementById('login-form');
    if (loginForm) {
        loginForm.addEventListener('submit', handleLogin);
    }

    // Register form handler
    const registerForm = document.getElementById('register-form');
    if (registerForm) {
        registerForm.addEventListener('submit', handleRegister);
    }
});

async function handleLogin(e) {
    e.preventDefault();

    const email = document.getElementById('login-email').value.trim();
    const password = document.getElementById('login-password').value;
    const btn = document.getElementById('login-btn');

    if (!email || !password) {
        showToast('Please fill in all fields', 'error');
        return;
    }

    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span> Signing in...';

    const result = await apiPost('/auth/login', { email, password });

    if (result.error) {
        showToast(result.error, 'error');
        btn.disabled = false;
        btn.innerHTML = 'Sign In';
        return;
    }

    setToken(result.token);
    setUser(result.user);
    showToast('Login successful!', 'success');

    setTimeout(() => {
        redirectToDashboard(result.user);
    }, 500);
}

async function handleRegister(e) {
    e.preventDefault();

    const name = document.getElementById('reg-name').value.trim();
    const email = document.getElementById('reg-email').value.trim();
    const phone = document.getElementById('reg-phone').value.trim();
    const password = document.getElementById('reg-password').value;
    const confirmPassword = document.getElementById('reg-confirm-password').value;
    const btn = document.getElementById('register-btn');

    if (!name || !email || !password) {
        showToast('Please fill in all required fields', 'error');
        return;
    }

    if (password !== confirmPassword) {
        showToast('Passwords do not match', 'error');
        return;
    }

    if (password.length < 6) {
        showToast('Password must be at least 6 characters', 'error');
        return;
    }

    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span> Creating account...';

    const result = await apiPost('/auth/register', { name, email, phone, password });

    if (result.error) {
        showToast(result.error, 'error');
        btn.disabled = false;
        btn.innerHTML = 'Create Account';
        return;
    }

    setToken(result.token);
    setUser(result.user);
    showToast('Registration successful!', 'success');

    setTimeout(() => {
        redirectToDashboard(result.user);
    }, 500);
}
