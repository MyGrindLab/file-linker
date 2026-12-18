const KEY = 'stale_chunk_reload';
const RETRY_AFTER_MS = 60 * 1000;

/**
 * After a deploy, a tab that is still open asks for page chunks that no longer
 * exist. Reload once to pick up the new version; if that didn't help, let the
 * error through rather than reload forever.
 */
export function reloadOnStaleChunks() {
  window.addEventListener('vite:preloadError', (event) => {
    const last = Number(sessionStorage.getItem(KEY)) || 0;
    if (Date.now() - last < RETRY_AFTER_MS) return;
    sessionStorage.setItem(KEY, String(Date.now()));
    event.preventDefault();
    window.location.reload();
  });
}
