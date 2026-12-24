import { emitToast } from '../utils/toast';

const BASE = import.meta.env.VITE_API_BASE_URL;

function getToken() {
  return localStorage.getItem('token');
}

async function apiFetch(path, options = {}) {
  const token = getToken();
  const headers = { ...(options.headers || {}) };
  if (token) headers['Authorization'] = `Bearer ${token}`;

  const res = await fetch(`${BASE}${path}`, { ...options, headers });

  if (res.status === 401) {
    localStorage.removeItem('token');
    window.location.reload();
    return;
  }

  if (!res.ok) {
    res.clone().json().then(data => {
      if (data?.error) emitToast(data.error);
    }).catch(() => {});
  }

  return res;
}

/**
 * POST /file/upload/
 * 200 -> { value: link } · 428 -> terms not accepted (missing or stale `terms_version`)
 *
 * @param {File|Blob} file
 * @param {string} [password]
 * @param {string} [termsVersion]  accepted TERMS_VERSION; omitted when the account already has it
 * @returns {Promise<Response|undefined>}
 */
export async function uploadFile(file, password = '', termsVersion = undefined) {
  const formData = new FormData();
  formData.append('file', file);
  if (password) formData.append('password', password);
  if (termsVersion) formData.append('terms_version', termsVersion);
  return apiFetch('/file/upload/', { method: 'POST', body: formData });
}

export async function createCheckoutSession() {
  return apiFetch('/payment/checkout/', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
  });
}

export async function loginUser(email, password) {
  return fetch(`${BASE}/auth/login/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  });
}

/**
 * POST /auth/register/ — 428 when `terms_version` is not the current TERMS_VERSION.
 *
 * @param {string} email
 * @param {string} password
 * @param {string} [termsVersion]
 */
export async function registerUser(email, password, termsVersion = undefined) {
  const body = { email, password };
  if (termsVersion) body.terms_version = termsVersion;
  return fetch(`${BASE}/auth/register/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
}

export async function verifyEmail(email, code) {
  return fetch(`${BASE}/auth/verify-email/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, code: parseInt(code, 10) }),
  });
}

export async function resendCode(email) {
  return fetch(`${BASE}/auth/resend-code/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email }),
  });
}

/**
 * POST /auth/oauth/exchange/ — trade the short-lived HttpOnly cookie set by the
 * OAuth callback for the JWT. Works once.
 * 200 -> { access_token }
 */
export async function exchangeOAuthLogin() {
  return fetch(`${BASE}/auth/oauth/exchange/`, { method: 'POST', credentials: 'include' });
}

export function googleOAuthUrl() {
  return `${BASE}/auth/google/`;
}

export function githubOAuthUrl() {
  return `${BASE}/auth/github/`;
}

export async function refreshToken() {
  return apiFetch('/auth/refresh/', { method: 'POST' });
}

/**
 * @typedef {Object} UserProfile
 * @property {string} email
 * @property {boolean} is_paid
 * @property {string|null} terms_version     version the account accepted, null if never
 * @property {string|null} terms_accepted_at ISO 8601
 */

/**
 * GET /user/me/ -> UserProfile
 * @returns {Promise<Response|undefined>}
 */
export async function getMe() {
  return apiFetch('/user/me/');
}

export async function changePassword(old_password, new_password) {
  return apiFetch('/user/password/', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ old_password, new_password }),
  });
}

export async function cancelSubscription() {
  return apiFetch('/payment/cancel/', { method: 'POST' });
}

/**
 * @typedef {Object} FileInfo
 * @property {string} short_id
 * @property {string} original_filename
 * @property {number} size_bytes
 * @property {string} uploaded_at        ISO 8601
 * @property {string|null} expires_at    ISO 8601, null when permanent
 * @property {boolean} has_password
 * @property {boolean} is_active
 * @property {string} link
 */

/**
 * @typedef {Object} FileListPage
 * @property {FileInfo[]} items
 * @property {number} total
 */

/**
 * GET /file/my/ — one page of the current user's files.
 * 200 -> { items: FileInfo[], total: number }
 *
 * @param {number} [limit=20]
 * @param {number} [offset=0]
 * @param {{ signal?: AbortSignal }} [options] pass an AbortSignal to cancel in-flight requests
 * @returns {Promise<Response|undefined>} undefined when apiFetch handled a 401
 */
export async function listMyFiles(limit = 20, offset = 0, { signal } = {}) {
  const query = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  return apiFetch(`/file/my/?${query.toString()}`, { signal });
}

/**
 * PUT /file/{short_id}/content/ — swap the stored bytes, keep the short id/link.
 * 200 -> FileInfo · 428 -> terms not accepted (same rule as uploadFile)
 *
 * Content-Type is intentionally omitted so the browser sets the multipart boundary.
 *
 * @param {string} shortId
 * @param {File|Blob} file
 * @param {string} [termsVersion]  accepted TERMS_VERSION; omitted when the account already has it
 * @returns {Promise<Response|undefined>}
 */
export async function replaceFileContent(shortId, file, termsVersion = undefined) {
  const formData = new FormData();
  formData.append('file', file);
  if (termsVersion) formData.append('terms_version', termsVersion);
  return apiFetch(`/file/${encodeURIComponent(shortId)}/content/`, {
    method: 'PUT',
    body: formData,
  });
}

/**
 * PUT /file/{short_id}/password/ — set or change the download password.
 * 204 -> no body
 *
 * @param {string} shortId
 * @param {string} password
 * @returns {Promise<Response|undefined>}
 */
export async function setFilePassword(shortId, password) {
  return apiFetch(`/file/${encodeURIComponent(shortId)}/password/`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ password }),
  });
}

/**
 * DELETE /file/{short_id}/password/ — drop the password protection.
 * 204 -> no body
 *
 * @param {string} shortId
 * @returns {Promise<Response|undefined>}
 */
export async function removeFilePassword(shortId) {
  return apiFetch(`/file/${encodeURIComponent(shortId)}/password/`, { method: 'DELETE' });
}

/**
 * DELETE /file/{short_id}/ — delete the file.
 * 204 -> no body
 *
 * @param {string} shortId
 * @returns {Promise<Response|undefined>}
 */
export async function deleteFile(shortId) {
  return apiFetch(`/file/${encodeURIComponent(shortId)}/`, { method: 'DELETE' });
}

/**
 * @typedef {'illegal'|'sexual'|'csam'|'malware'|'copyright'|'other'} ReportReason
 *
 * @typedef {Object} FileReport
 * @property {ReportReason} reason
 * @property {string} [details]         max 2000 chars
 * @property {string} [reporter_email]
 */

/**
 * POST /file/{short_id}/report/ — report abuse. No auth, never needs the file password.
 * 202 -> { detail: "Report received" } · 404 unknown link · 422 invalid body · 429 rate limited
 *
 * Empty optional fields are dropped: the backend validates `reporter_email` as an
 * email, so an empty string would be a 422.
 *
 * @param {string} shortId
 * @param {FileReport} report
 * @returns {Promise<Response|undefined>}
 */
export async function reportFile(shortId, { reason, details, reporter_email } = {}) {
  const body = { reason };
  const trimmedDetails = details?.trim();
  const trimmedEmail = reporter_email?.trim();
  if (trimmedDetails) body.details = trimmedDetails;
  if (trimmedEmail) body.reporter_email = trimmedEmail;
  return apiFetch(`/file/${encodeURIComponent(shortId)}/report/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
}
