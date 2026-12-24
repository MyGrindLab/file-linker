import { useCallback, useEffect, useState } from 'react';
import { getMe } from '../services/api';
import { TERMS_STORAGE_KEY, TERMS_VERSION } from '../data/legal';

function readStoredVersion() {
  try {
    return localStorage.getItem(TERMS_STORAGE_KEY);
  } catch {
    return null; // storage disabled (private mode, blocked cookies)
  }
}

function writeStoredVersion(version) {
  try {
    if (version) localStorage.setItem(TERMS_STORAGE_KEY, version);
    else localStorage.removeItem(TERMS_STORAGE_KEY);
  } catch {
    // Not fatal: the visitor just sees the checkbox again next time.
  }
}

/**
 * Terms-of-Service acceptance state for an upload surface (uploader, replace dialog).
 *
 * - Anonymous: the checkbox shows until an upload succeeds with it ticked; the
 *   accepted version is then remembered in localStorage. `terms_version` is sent
 *   on every anonymous upload regardless (the server has no account to check).
 * - Signed in: `GET /user/me/` once per user; if the account is already on
 *   TERMS_VERSION there is no checkbox and no field is sent. Otherwise the
 *   checkbox shows and ticking it sends the field, which records it on the account.
 *   While /user/me/ is in flight (or if it fails) nothing is shown and nothing is
 *   sent — a 428 from the server then brings the checkbox up.
 * - A 428 from the server (`markRequired`) always forces the checkbox back.
 *
 * @param {{ sub?: string, email?: string } | null | undefined} user  JWT payload from AuthContext
 */
export default function useTermsAcceptance(user) {
  const userKey = user ? String(user.sub || user.email || 'user') : null;

  const [anonAccepted, setAnonAccepted] = useState(() => readStoredVersion() === TERMS_VERSION);
  // `accepted` is null while unknown (loading, or /user/me/ failed).
  const [account, setAccount] = useState(
    /** @type {{ key: string|null, accepted: boolean|null }} */ ({ key: null, accepted: null })
  );
  const [forced, setForced] = useState(false);
  const [checked, setChecked] = useState(false);

  useEffect(() => {
    if (!userKey) return undefined;
    let cancelled = false;
    (async () => {
      let accepted = null;
      try {
        const res = await getMe();
        if (res?.ok) {
          const data = await res.json();
          accepted = data?.terms_version === TERMS_VERSION;
        }
      } catch {
        accepted = null;
      }
      if (!cancelled) setAccount({ key: userKey, accepted });
    })();
    return () => { cancelled = true; };
  }, [userKey]);

  const accountAccepted = userKey && account.key === userKey ? account.accepted : null;

  const showCheckbox = forced || (userKey ? accountAccepted === false : !anonAccepted);
  const canSubmit = !showCheckbox || checked;

  /** Value for the `terms_version` form field, or undefined to omit it. */
  const termsVersion = !userKey || (showCheckbox && checked) ? TERMS_VERSION : undefined;

  /** Call after a successful upload. */
  const markAccepted = useCallback(() => {
    if (!showCheckbox || !checked) return;
    if (userKey) setAccount({ key: userKey, accepted: true });
    else {
      writeStoredVersion(TERMS_VERSION);
      setAnonAccepted(true);
    }
    setForced(false);
    setChecked(false);
  }, [checked, showCheckbox, userKey]);

  /** Call on a 428: the server says acceptance is missing or stale. */
  const markRequired = useCallback(() => {
    writeStoredVersion(null);
    setAnonAccepted(false);
    if (userKey) setAccount({ key: userKey, accepted: false });
    setForced(true);
    setChecked(false);
  }, [userKey]);

  return {
    showCheckbox,
    checked,
    setChecked,
    canSubmit,
    termsVersion,
    markAccepted,
    markRequired,
  };
}
