// Shared API helper, JWT storage, and navigation utilities for DocChat AI

const TOKEN_KEY = "docchat_jwt_token";

function getToken() {
  return localStorage.getItem(TOKEN_KEY);
}

function setToken(token) {
  localStorage.setItem(TOKEN_KEY, token);
}

function clearToken() {
  localStorage.removeItem(TOKEN_KEY);
}

function logout() {
  clearToken();
  window.location.href = "/index.html";
}

function showAlert(elementId, message, type = "error") {
  const el = document.getElementById(elementId);
  if (!el) return;
  el.className = `alert alert-${type}`;
  el.textContent = message;
  el.classList.remove("hidden");
}

function hideAlert(elementId) {
  const el = document.getElementById(elementId);
  if (!el) return;
  el.classList.add("hidden");
}

function formatDate(isoString) {
  const date = new Date(isoString);
  return date.toLocaleString();
}

/**
 * Wrapper around fetch() that automatically attaches the JWT Bearer token
 * and parses JSON responses consistently.
 */
async function apiFetch(path, options = {}) {
  const headers = new Headers(options.headers || {});
  const token = getToken();

  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  // Only set JSON content-type when sending a plain string body (not FormData)
  if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(path, {
    ...options,
    headers,
  });

  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }

  if (response.status === 401) {
    clearToken();
    if (!window.location.pathname.endsWith("/index.html") && window.location.pathname !== "/") {
      window.location.href = "/index.html";
    }
  }

  if (!response.ok) {
    const error = new Error(
      (data && typeof data.detail === "string" && data.detail) ||
      (data && data.detail && data.detail.message) ||
      "Something went wrong. Please try again."
    );
    error.status = response.status;
    error.detail = data ? data.detail : null;
    throw error;
  }

  return data;
}

/**
 * Ensures the user is logged in on protected pages and updates the navbar credits badge.
 */
async function requireAuthAndLoadUser() {
  if (!getToken()) {
    window.location.href = "/index.html";
    return null;
  }

  try {
    const user = await apiFetch("/auth/me");
    const creditsBadge = document.getElementById("nav-credits");
    const userNameEl = document.getElementById("nav-user-name");
    if (creditsBadge) {
      creditsBadge.textContent = `${user.credits} credits`;
    }
    if (userNameEl) {
      userNameEl.textContent = user.name;
    }
    return user;
  } catch {
    logout();
    return null;
  }
}
