/**
 * Version of the Terms of Service / Privacy Policy currently in force.
 *
 * MUST equal TERMS_VERSION in backend/app/src/core/legal.py — CI checks the two
 * match. Bumping it makes every user accept the terms again: anonymous visitors
 * see the checkbox (their stored acceptance no longer matches) and accounts on
 * an older version are prompted on their next upload.
 */
export const TERMS_VERSION = '2026-12-24';

/**
 * Where abuse and copyright notices go. Build-time only (Vite inlines it).
 * Empty means "not configured" — never fall back to an invented address; the
 * legal pages point to the in-app "Report this file" button instead.
 */
export const ABUSE_EMAIL = import.meta.env.VITE_ABUSE_EMAIL || '';

/** localStorage key holding the version an anonymous visitor accepted. */
export const TERMS_STORAGE_KEY = 'terms_accepted_version';
