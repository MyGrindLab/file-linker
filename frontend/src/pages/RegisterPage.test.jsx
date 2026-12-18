import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import LoginPage from './LoginPage';
import RegisterPage from './RegisterPage';
import { loginUser, resendCode } from '../services/api';

vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ login: vi.fn() }) }));
vi.mock('../services/api', () => ({
  loginUser: vi.fn(),
  registerUser: vi.fn(),
  resendCode: vi.fn(),
  verifyEmail: vi.fn(),
  googleOAuthUrl: () => '#',
  githubOAuthUrl: () => '#',
}));

function renderAt(entry) {
  const { container } = render(
    <MemoryRouter initialEntries={[entry]}>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/register" element={<RegisterPage />} />
      </Routes>
    </MemoryRouter>,
  );
  return container;
}

beforeEach(() => {
  loginUser.mockReset();
  resendCode.mockReset();
});

describe('verifying an email later', () => {
  it('takes an unverified user from login to the code step and resends the code', async () => {
    loginUser.mockResolvedValue(new Response(
      JSON.stringify({ error: 'Email not verified. Please check your inbox.' }), { status: 401 },
    ));
    resendCode.mockResolvedValue(new Response('{}', { status: 202 }));
    const container = renderAt('/login');

    await userEvent.type(container.querySelector('input[type=email]'), 'a@example.com');
    await userEvent.type(container.querySelector('input[type=password]'), 'passw0rd');
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }));
    await userEvent.click(await screen.findByRole('link', { name: /resend the code/i }));
    await userEvent.click(screen.getByRole('button', { name: 'Send a new code' }));

    expect(resendCode).toHaveBeenCalledWith('a@example.com');
    expect(await screen.findByRole('status')).toHaveTextContent('We sent a new code');
  });

  it('shows why a new code could not be sent', async () => {
    resendCode.mockResolvedValue(new Response(JSON.stringify({ error: 'Slow down' }), { status: 429 }));
    renderAt({ pathname: '/register', state: { verifyEmail: 'a@example.com' } });

    await userEvent.click(screen.getByRole('button', { name: 'Send a new code' }));

    expect(await screen.findByText('Slow down')).toBeInTheDocument();
  });
});
