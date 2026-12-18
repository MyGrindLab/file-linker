import { StrictMode } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import AuthCallbackPage from './AuthCallbackPage';
import { exchangeOAuthLogin } from '../services/api';

const login = vi.hoisted(() => vi.fn());

vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ login }) }));
vi.mock('../services/api', () => ({ exchangeOAuthLogin: vi.fn() }));

function renderAt(url) {
  render(
    <StrictMode>
      <MemoryRouter initialEntries={[url]}>
        <Routes>
          <Route path="/auth/callback" element={<AuthCallbackPage />} />
          <Route path="/" element={<p>home</p>} />
          <Route path="/login" element={<p>login page</p>} />
        </Routes>
      </MemoryRouter>
    </StrictMode>,
  );
}

beforeEach(() => {
  login.mockReset();
  exchangeOAuthLogin.mockReset();
});

describe('AuthCallbackPage', () => {
  it('exchanges the login once and goes home', async () => {
    exchangeOAuthLogin.mockResolvedValue(new Response(JSON.stringify({ access_token: 'jwt' })));

    renderAt('/auth/callback');

    expect(await screen.findByText('home')).toBeInTheDocument();
    expect(exchangeOAuthLogin).toHaveBeenCalledOnce();
    expect(login).toHaveBeenCalledWith('jwt');
  });

  it('ignores a token in the URL and returns to login when the exchange fails', async () => {
    exchangeOAuthLogin.mockResolvedValue(new Response('{}', { status: 400 }));

    renderAt('/auth/callback?token=attacker');

    expect(await screen.findByText('login page')).toBeInTheDocument();
    expect(login).not.toHaveBeenCalled();
  });
});
