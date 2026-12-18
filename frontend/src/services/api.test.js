import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { getMe, uploadFile } from './api';
import { subscribeToToasts } from '../utils/toast';

let reload;

function respondWith(body, status) {
  const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status }));
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

beforeEach(() => {
  reload = vi.fn();
  vi.stubGlobal('location', { reload });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('apiFetch', () => {
  it('sends the stored token as a bearer header', async () => {
    localStorage.setItem('token', 'abc');
    const fetchMock = respondWith({}, 200);

    await getMe();

    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBe('Bearer abc');
  });

  it('sends no Authorization header when logged out', async () => {
    const fetchMock = respondWith({}, 200);

    await getMe();

    expect(fetchMock.mock.calls[0][1].headers).not.toHaveProperty('Authorization');
  });

  it('clears the session and reloads on 401', async () => {
    localStorage.setItem('token', 'expired');
    respondWith({ error: 'Unauthorized' }, 401);

    await expect(getMe()).resolves.toBeUndefined();

    expect(localStorage.getItem('token')).toBeNull();
    expect(reload).toHaveBeenCalledOnce();
  });

  it.each([400, 403, 429, 500])('keeps the session and toasts the error on %i', async (status) => {
    localStorage.setItem('token', 'abc');
    respondWith({ error: 'Nope' }, status);
    const seen = [];
    const unsubscribe = subscribeToToasts((t) => seen.push(t.message));

    const res = await getMe();
    await vi.waitFor(() => expect(seen).toEqual(['Nope']));
    unsubscribe();

    expect(res.status).toBe(status);
    expect(localStorage.getItem('token')).toBe('abc');
    expect(reload).not.toHaveBeenCalled();
  });

  it('only sends a password with an upload when one was given', async () => {
    const fetchMock = respondWith({ value: 'link' }, 200);
    const file = new File(['x'], 'a.txt');

    await uploadFile(file);
    await uploadFile(file, 'hunter2');

    expect(fetchMock.mock.calls[0][1].body.has('password')).toBe(false);
    expect(fetchMock.mock.calls[1][1].body.get('password')).toBe('hunter2');
  });
});
