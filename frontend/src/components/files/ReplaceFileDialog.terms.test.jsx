import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import ReplaceFileDialog from './ReplaceFileDialog';
import { getMe, replaceFileContent } from '../../services/api';
import { TERMS_VERSION } from '../../data/legal';

vi.mock('../../services/api', () => ({ replaceFileContent: vi.fn(), getMe: vi.fn() }));
vi.mock('../../context/AuthContext', () => ({
  useAuth: () => ({ user: { sub: 'u1', is_paid: false } }),
}));

const FILE = { short_id: 'abc123', original_filename: 'notes.txt' };
const SERVER_MESSAGE = 'Please accept the Terms of Service to upload.';
const json = (body, status = 200) => new Response(JSON.stringify(body), { status });

async function open(accountVersion) {
  getMe.mockResolvedValue(json({ terms_version: accountVersion }));
  render(
    <MemoryRouter>
      <ReplaceFileDialog file={FILE} onClose={vi.fn()} onReplaced={vi.fn()} />
    </MemoryRouter>,
  );
  // Let the profile load so the state update lands inside act().
  await waitFor(() => expect(getMe).toHaveBeenCalled());
  await screen.findByRole('button', { name: /choose a replacement file/i });
  await waitFor(() => {});
  fireEvent.drop(screen.getByRole('button', { name: /choose a replacement file/i }), {
    dataTransfer: { files: [new File(['x'], 'notes.txt', { type: 'text/plain' })], types: ['Files'] },
  });
}

const replaceButton = () => screen.getByRole('button', { name: /replace file/i });

beforeEach(() => {
  replaceFileContent.mockReset();
  getMe.mockReset();
});

describe('ReplaceFileDialog terms', () => {
  it('has no checkbox and sends no field when the account is current', async () => {
    replaceFileContent.mockResolvedValue(json({ short_id: 'abc123' }));
    await open(TERMS_VERSION);

    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
    fireEvent.click(replaceButton());

    await waitFor(() => expect(replaceFileContent).toHaveBeenCalledWith('abc123', expect.any(File), undefined));
  });

  it('shows the checkbox for an account on an older version and sends the version once ticked', async () => {
    replaceFileContent.mockResolvedValue(json({ short_id: 'abc123' }));
    await open('2020-01-01');

    const box = await screen.findByRole('checkbox');
    expect(replaceButton()).toBeDisabled();
    fireEvent.click(box);
    expect(replaceButton()).toBeEnabled();
    fireEvent.click(replaceButton());

    await waitFor(() => expect(replaceFileContent).toHaveBeenCalledWith('abc123', expect.any(File), TERMS_VERSION));
  });

  it('on 428 shows the checkbox inline with the server message', async () => {
    replaceFileContent.mockResolvedValue(json({ error: SERVER_MESSAGE }, 428));
    await open(TERMS_VERSION);
    fireEvent.click(replaceButton());

    expect(await screen.findByText(SERVER_MESSAGE)).toBeInTheDocument();
    const box = screen.getByRole('checkbox');
    expect(box).not.toBeChecked();
    expect(replaceButton()).toBeDisabled();

    replaceFileContent.mockResolvedValue(json({ short_id: 'abc123' }));
    fireEvent.click(box);
    fireEvent.click(replaceButton());

    await waitFor(() => expect(replaceFileContent).toHaveBeenLastCalledWith('abc123', expect.any(File), TERMS_VERSION));
  });
});
