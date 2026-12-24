import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import TermsPage from './TermsPage';
import PrivacyPage from './PrivacyPage';
import { TERMS_VERSION } from '../data/legal';

vi.mock('../context/AuthContext', () => ({
  useAuth: () => ({ user: null, login: vi.fn(), logout: vi.fn() }),
}));

describe.each([
  ['Terms of Service', TermsPage],
  ['Privacy Policy', PrivacyPage],
])('%s page', (title, Page) => {
  it('renders its heading with the version it was last updated', () => {
    render(<MemoryRouter><Page /></MemoryRouter>);

    expect(screen.getByRole('heading', { level: 1, name: title })).toBeInTheDocument();
    expect(screen.getByText(/last updated/i)).toHaveTextContent('Last updated 2026-12-24');
    expect(TERMS_VERSION).toBe('2026-12-24');
  });
});
