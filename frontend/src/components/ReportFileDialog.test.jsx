import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import ReportFileDialog from './ReportFileDialog';
import { reportFile } from '../services/api';

vi.mock('../services/api', () => ({ reportFile: vi.fn() }));

const json = (body, status = 200) => new Response(JSON.stringify(body), { status });
const send = () => screen.getByRole('button', { name: 'Send report' });

function renderDialog(onClose = vi.fn()) {
  render(<MemoryRouter><ReportFileDialog shortId="abc123" onClose={onClose} /></MemoryRouter>);
  return onClose;
}

beforeEach(() => { reportFile.mockReset(); });

describe('ReportFileDialog', () => {
  it('keeps Send disabled until a reason is chosen', async () => {
    renderDialog();
    expect(send()).toBeDisabled();

    await userEvent.click(screen.getByRole('radio', { name: 'Malware or phishing' }));

    expect(send()).toBeEnabled();
  });

  it('posts the chosen reason, details and email, and shows the success view', async () => {
    reportFile.mockResolvedValue(json({ detail: 'Report received' }, 202));
    const onClose = renderDialog();

    await userEvent.click(screen.getByRole('radio', { name: 'Copyright infringement' }));
    await userEvent.type(screen.getByLabelText(/details/i), 'my photo');
    await userEvent.type(screen.getByLabelText(/your email/i), 'me@example.com');
    await userEvent.click(send());

    expect(reportFile).toHaveBeenCalledWith('abc123', {
      reason: 'copyright', details: 'my photo', reporter_email: 'me@example.com',
    });
    expect(await screen.findByRole('status')).toHaveTextContent('Thank you');
    await userEvent.click(screen.getByRole('button', { name: 'Close' }));
    expect(onClose).toHaveBeenCalled();
  });

  it('passes empty optional fields through empty (the api layer drops them)', async () => {
    reportFile.mockResolvedValue(json({ detail: 'Report received' }, 202));
    renderDialog();

    await userEvent.click(screen.getByRole('radio', { name: 'Illegal content' }));
    await userEvent.click(send());

    expect(reportFile).toHaveBeenCalledWith('abc123', { reason: 'illegal', details: '', reporter_email: '' });
  });

  it('caps details at 2000 characters', () => {
    renderDialog();
    expect(screen.getByLabelText(/details/i)).toHaveAttribute('maxLength', '2000');
  });

  it('shows the server message on 429 and stays open for a retry', async () => {
    reportFile.mockResolvedValue(json({ error: 'Too many requests. Try again later.' }, 429));
    renderDialog();

    await userEvent.click(screen.getByRole('radio', { name: 'Something else' }));
    await userEvent.click(send());

    expect(await screen.findByRole('alert')).toHaveTextContent('Too many requests. Try again later.');
    expect(send()).toBeEnabled();
  });

  it('shows a generic message when the request fails outright', async () => {
    reportFile.mockImplementation(async () => { throw new Error('offline'); });
    renderDialog();

    await userEvent.click(screen.getByRole('radio', { name: 'Something else' }));
    await userEvent.click(send());

    expect(await screen.findByRole('alert')).toHaveTextContent('Could not send the report');
  });
});
