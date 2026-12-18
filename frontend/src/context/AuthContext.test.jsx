import { describe, expect, it, vi } from 'vitest';
import { act, renderHook, waitFor } from '@testing-library/react';
import { AuthProvider, useAuth } from './AuthContext';
import { refreshToken } from '../services/api';

vi.mock('../services/api', () => ({ refreshToken: vi.fn() }));

const HOUR = 3600;

function jwt(claims) {
  return `header.${btoa(JSON.stringify(claims))}.signature`;
}

function tokenExpiringIn(seconds, claims = {}) {
  return jwt({ sub: 'u1', is_paid: false, exp: Math.floor(Date.now() / 1000) + seconds, ...claims });
}

function renderAuth() {
  return renderHook(() => useAuth(), { wrapper: AuthProvider }).result;
}

describe('AuthContext', () => {
  it('restores a valid session from localStorage', () => {
    localStorage.setItem('token', tokenExpiringIn(HOUR, { is_paid: true }));

    const result = renderAuth();

    expect(result.current.user).toMatchObject({ sub: 'u1', is_paid: true });
  });

  it('drops an expired token on load', async () => {
    localStorage.setItem('token', tokenExpiringIn(-HOUR));

    const result = renderAuth();

    await waitFor(() => expect(result.current.user).toBeNull());
    expect(result.current.token).toBeNull();
    expect(localStorage.getItem('token')).toBeNull();
  });

  it('treats an unreadable token as logged out', () => {
    localStorage.setItem('token', 'garbage');

    expect(renderAuth().current.user).toBeNull();
  });

  it('login stores the token and logout clears it', () => {
    const result = renderAuth();
    const token = tokenExpiringIn(HOUR);

    act(() => result.current.login(token));
    expect(localStorage.getItem('token')).toBe(token);
    expect(result.current.user.sub).toBe('u1');

    act(() => result.current.logout());
    expect(localStorage.getItem('token')).toBeNull();
    expect(result.current.user).toBeNull();
  });

  it('refresh swaps in the new token, and keeps the old one when it fails', async () => {
    const original = tokenExpiringIn(HOUR);
    const renewed = tokenExpiringIn(2 * HOUR, { is_paid: true });
    localStorage.setItem('token', original);
    const result = renderAuth();

    refreshToken.mockResolvedValueOnce(new Response('{}', { status: 500 }));
    await act(async () => expect(await result.current.refresh()).toBe(false));
    expect(result.current.token).toBe(original);

    refreshToken.mockResolvedValueOnce(new Response(JSON.stringify({ access_token: renewed })));
    await act(async () => expect(await result.current.refresh()).toBe(true));
    expect(result.current.token).toBe(renewed);
    expect(result.current.user.is_paid).toBe(true);
  });
});
