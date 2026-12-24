import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import RegisterPage from './RegisterPage';
import LoginPage from './LoginPage';
import { registerUser } from '../services/api';
import { TERMS_VERSION } from '../data/legal';

vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ login: vi.fn() }) }));
vi.mock('../services/api', () => ({
  loginUser: vi.fn(),
  registerUser: vi.fn(),
  resendCode: vi.fn(),
  verifyEmail: vi.fn(),
  googleOAuthUrl: () => '#',
  githubOAuthUrl: () => '#',
}));

async function fillForm(container) {
  await userEvent.type(container.querySelector('input[type=email]'), 'a@example.com');
  const [password, confirm] = container.querySelectorAll('input[type=password]');
  await userEvent.type(password, 'passw0rd');
  await userEvent.type(confirm, 'passw0rd');
}

beforeEach(() => { registerUser.mockReset(); });

describe('RegisterPage terms', () => {
  it('blocks submit until the checkbox is ticked', async () => {
    const { container } = render(<MemoryRouter><RegisterPage /></MemoryRouter>);
    await fillForm(container);

    expect(screen.getByRole('button', { name: 'Create account' })).toBeDisabled();
    await userEvent.click(screen.getByRole('checkbox'));
    expect(screen.getByRole('button', { name: 'Create account' })).toBeEnabled();
    expect(registerUser).not.toHaveBeenCalled();
  });

  it('sends the terms version with the registration', async () => {
    registerUser.mockResolvedValue(new Response('{}', { status: 202 }));
    const { container } = render(<MemoryRouter><RegisterPage /></MemoryRouter>);
    await fillForm(container);
    await userEvent.click(screen.getByRole('checkbox'));
    await userEvent.click(screen.getByRole('button', { name: 'Create account' }));

    expect(registerUser).toHaveBeenCalledWith('a@example.com', 'passw0rd', TERMS_VERSION);
    expect(await screen.findByText('Check your email')).toBeInTheDocument();
  });

  it('shows the server message when registration is refused with 428', async () => {
    registerUser.mockResolvedValue(new Response(
      JSON.stringify({ error: 'Please accept the Terms of Service to create an account.' }), { status: 428 },
    ));
    const { container } = render(<MemoryRouter><RegisterPage /></MemoryRouter>);
    await fillForm(container);
    await userEvent.click(screen.getByRole('checkbox'));
    await userEvent.click(screen.getByRole('button', { name: 'Create account' }));

    expect(await screen.findByText(/please accept the terms of service to create an account/i)).toBeInTheDocument();
  });

  it('login and register pages remind OAuth users that continuing means agreeing', () => {
    const { unmount } = render(<MemoryRouter><LoginPage /></MemoryRouter>);
    expect(screen.getByText(/by continuing with google or github you agree/i)).toBeInTheDocument();
    unmount();
    render(<MemoryRouter><RegisterPage /></MemoryRouter>);
    expect(screen.getByText(/by continuing with google or github you agree/i)).toBeInTheDocument();
  });
});
