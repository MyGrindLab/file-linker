import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import SiteFooter from './SiteFooter';

const legal = vi.hoisted(() => ({ email: '' }));

vi.mock('../data/legal', async (importOriginal) => ({
  ...(await importOriginal()),
  get ABUSE_EMAIL() { return legal.email; },
}));

const renderFooter = () => render(<MemoryRouter><SiteFooter /></MemoryRouter>);

describe('SiteFooter', () => {
  it('links to the Terms and the Privacy Policy', () => {
    legal.email = '';
    renderFooter();

    expect(screen.getByRole('link', { name: 'Terms of Service' })).toHaveAttribute('href', '/terms');
    expect(screen.getByRole('link', { name: 'Privacy Policy' })).toHaveAttribute('href', '/privacy');
  });

  it('hides the abuse contact when no address is configured', () => {
    legal.email = '';
    renderFooter();

    expect(screen.queryByText(/report abuse/i)).not.toBeInTheDocument();
    expect(document.querySelector('a[href^="mailto:"]')).toBeNull();
  });

  it('shows the abuse contact when an address is configured', () => {
    legal.email = 'abuse@example.test';
    renderFooter();

    expect(screen.getByRole('link', { name: /abuse@example\.test/ }))
      .toHaveAttribute('href', 'mailto:abuse@example.test');
  });
});
